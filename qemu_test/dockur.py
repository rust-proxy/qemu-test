"""Run a Windows x64 QGA guest with dockur/windows on a Linux Podman engine."""

import hashlib
import json
import os
import shutil
import socket
import subprocess
import tempfile
from contextlib import contextmanager
from functools import cache
from pathlib import Path

from .podman_cli import podman
from .qga import GuestAgent

IMAGE = "docker.io/dockurr/windows:6.06"


@cache
def cache_images(base, shared, root):
    """Mirror the read-only backing chain onto a filesystem with QEMU byte locks."""
    try:
        import fcntl
    except ImportError as exc:
        raise RuntimeError(
            "Run the disk cache on the Podman engine with POSIX file locks"
        ) from exc

    chain = json.loads(
        subprocess.check_output(
            [
                podman(),
                "run",
                "--rm",
                "--network",
                "none",
                "-v",
                f"{shared}:/images:ro",
                "--entrypoint",
                "qemu-img",
                IMAGE,
                "info",
                "-U",
                "--backing-chain",
                "--output=json",
                str(Path("/images") / base.relative_to(shared)),
            ]
        )
    )
    paths = [
        Path(os.path.normpath(layer["filename"])).relative_to("/images")
        for layer in chain
    ]

    def signature():
        stamps = []
        for path in paths:
            st = (shared / path).stat()
            stamps.append((str(path), st.st_size, st.st_mtime_ns))
        return hashlib.sha256(json.dumps(stamps).encode()).hexdigest()

    root.mkdir(parents=True, exist_ok=True)
    with (root / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        key = signature()
        images = root / key
        if not images.is_dir():
            print(
                "Copying the Windows backing chain to the engine cache...",
                flush=True,
            )
            with tempfile.TemporaryDirectory(dir=root) as temp:
                staging = Path(temp) / "images"
                for path in paths:
                    dest = staging / path
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(shared / path, dest)
                if signature() != key:
                    raise RuntimeError(
                        "Windows backing chain changed during the copy; retry after shutdown"
                    )
                staging.rename(images)
        return images


hyperv_images = cache_images  # Previous public name.


class DockurGuest(GuestAgent):
    backend = "podman"

    def __init__(self, disk, work, images, base):
        if not os.access("/dev/kvm", os.R_OK | os.W_OK):
            raise RuntimeError("dockur requires a readable and writable /dev/kvm")
        self.work = work
        self.sock = self.stream = None
        self.name = f"qemu-test-{work.name}"
        storage = Path("/images") / disk.parent.relative_to(images)
        mounts = [
            "-v",
            f"{images}:/images:ro,z",
            "-v",
            f"{disk.parent}:{storage}:rw,z",
        ]
        # Keep the backing path usable both inside the container and on the host.
        prepared = subprocess.run(
            [
                podman(),
                "run",
                "--rm",
                "--network",
                "none",
                *mounts,
                "--entrypoint",
                "sh",
                IMAGE,
                "-ec",
                (
                    'qemu-img create -q -f qcow2 -F qcow2 -b "$1" "$2"\n'
                    'exec qemu-img info -f qcow2 --output=json "$2"'
                ),
                "prepare-overlay",
                os.path.relpath(base, work),
                str(storage / disk.name),
            ],
            check=True,
            stdout=subprocess.PIPE,
        )
        # dockur grows existing disks to DISK_SIZE; keep the baseline geometry.
        size_kib = json.loads(prepared.stdout)["virtual-size"] / 1024
        # dockur uses this marker to boot an installed disk without fetching an ISO.
        (disk.parent / "windows.boot").touch()
        self.control = tempfile.TemporaryDirectory(prefix="qemu-test-")
        self.cid = Path(self.control.name) / "cid"
        try:
            with (work / "qemu.err").open("wb") as log:
                self.proc = subprocess.Popen(
                    [
                        podman(),
                        "run",
                        "--name",
                        self.name,
                        "--cidfile",
                        self.cid,
                        "--network",
                        "none",
                        "--device",
                        "/dev/kvm",
                        *mounts,
                        "-v",
                        f"{self.control.name}:/control:rw,z",
                        f"--env=STORAGE={storage}",
                        f"--env=DISK_NAME={disk.stem}",
                        f"--env=DISK_SIZE={size_kib:.1f}K",
                        "--env=DISK_FMT=qcow2",
                        "--env=DISK_TYPE=auto",
                        "--env=BOOT_MODE=legacy",
                        "--env=MACHINE=pc",
                        "--env=CPU_CORES=1",
                        "--env=RAM_SIZE=3328M",
                        "--env=RAM_MINIMUM=3328M",
                        "--env=NETWORK=N",
                        "--env=WEB=N",
                        # pytest waits for QGA and performs the graceful shutdown itself.
                        "--env=SHUTDOWN=N",
                        "--env=QGA=/control/qga.sock,server=on,wait=off",
                        "--env=QMP=/control/qmp.sock,server=on,wait=off",
                        IMAGE,
                    ],
                    stdin=subprocess.DEVNULL,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                )
        except BaseException:
            self.control.cleanup()
            raise

    def connect_control(self, channel, timeout):
        path = Path(self.control.name) / f"{channel}.sock"
        # Rootful engines create root-owned sockets. The enclosing host directory
        # is private (0700) and belongs to the user running pytest.
        if path.is_socket() and not os.access(path, os.W_OK):
            subprocess.run(
                [
                    podman(),
                    "exec",
                    self.name,
                    "chown",
                    "--reference=/control",
                    f"/control/{channel}.sock",
                ],
                check=True,
            )
        sock = socket.socket(socket.AF_UNIX)
        try:
            sock.settimeout(timeout)
            sock.connect(str(path))
        except BaseException:
            sock.close()
            raise
        return sock

    def stop(self):
        try:
            return super().stop()
        finally:
            try:
                if self.cid.is_file():
                    subprocess.run(
                        [podman(), "rm", "-f", "-v", self.cid.read_text().strip()],
                        check=True,
                        stdout=subprocess.DEVNULL,
                    )
            finally:
                self.control.cleanup()


@contextmanager
def windows_guest(base, shared, cache, work):
    work.mkdir(parents=True)
    images = cache_images(base, shared, cache)
    disk = images / work.relative_to(shared) / "test.qcow2"
    disk.parent.mkdir(parents=True)
    try:
        guest = DockurGuest(disk, work, images, base)
    except BaseException:
        shutil.rmtree(disk.parent)
        raise
    try:
        guest.wait_agent()
        yield guest
    finally:
        stopped = guest.stop()
        if not stopped and disk.is_file():
            shutil.copyfile(disk, work / disk.name)
        shutil.rmtree(disk.parent)
        if not stopped:
            raise RuntimeError(
                f"Guest did not shut down cleanly; retained {work / disk.name}"
            )
