import json
import subprocess
import time
from contextlib import ExitStack

from .podman_cli import podman_command

IMAGE = "ghcr.io/dockur/windows-arm:6.06"
USB = (
    "-device qemu-xhci,id=qa_usb -drive if=none,id=qa_report,file=/qa/report.img,"
    "format=raw -device usb-storage,bus=qa_usb.0,drive=qa_report,removable=on"
)


def run_arm(
    *, connection, volume, iso, oem, files, reboots, label, timeout, evidence, on_report
):
    cli = podman_command(connection)

    def run(*parts, **kwargs):
        return subprocess.run([*cli, *parts], check=True, **kwargs)

    def output(*parts):
        return (
            run(*parts, stdout=subprocess.PIPE).stdout.decode(errors="replace").strip()
        )

    install = iso is not None
    token = evidence["run"]
    vm, helper = f"qemu-test-{token}", f"qemu-test-io-{token}"
    storage = volume if install else f"{vm}-disk"
    qa = f"{vm}-files"
    evidence.update(image=IMAGE, base_volume=volume)
    # Installing always creates a new volume. A test only reads the installed base.
    if (
        install
        and subprocess.run([*cli, "volume", "exists", storage], check=False).returncode
        == 0
    ):
        raise ValueError(f"install volume already exists: {storage}")
    if install:
        if not iso.is_file():
            raise FileNotFoundError(iso)
    else:
        run("volume", "inspect", volume, stdout=subprocess.DEVNULL)
    with ExitStack() as rollback, ExitStack() as cleanup:

        def remove(*parts):
            subprocess.run([*cli, *parts], stdout=subprocess.DEVNULL, check=False)

        run("volume", "create", storage, stdout=subprocess.DEVNULL)
        (rollback if install else cleanup).callback(remove, "volume", "rm", storage)
        run("volume", "create", qa, stdout=subprocess.DEVNULL)
        cleanup.callback(remove, "volume", "rm", qa)
        mounts = ["-v", f"{storage}:/storage", "-v", f"{qa}:/qa"]
        source = [] if install else ["-v", f"{volume}:/base:ro"]
        run(
            "run",
            "-d",
            "--network",
            "none",
            "--name",
            helper,
            *mounts,
            *source,
            "--entrypoint",
            "sleep",
            IMAGE,
            "infinity",
            stdout=subprocess.DEVNULL,
        )
        cleanup.callback(remove, "rm", "-f", "-v", helper)

        def shell(script, *params):
            return output("exec", helper, "sh", "-ec", script, "qa", *params)

        def upload(path, dest):
            with path.open("rb") as f:
                run(
                    "exec", "-i", helper, "sh", "-ec", 'cat > "$1"', "qa", dest, stdin=f
                )

        shell(
            'truncate -s 192M /qa/report.img; mformat -F -v "$2" -i /qa/report.img ::;'
            ' echo "$1" >/qa/run.id; mcopy -i /qa/report.img /qa/run.id ::run.id',
            token,
            label,
        )
        if install:
            shell("mkdir /storage/oem")
            for name, path in oem.items():
                upload(path, f"/storage/oem/{name}")
            shell("unix2dos /storage/oem/install.bat")
            upload(iso, "/storage/custom.iso")
        else:
            shell("cp -a --reflink=auto --sparse=always /base/. /storage/")
            for name, path in files.items():
                if path:
                    upload(path, f"/qa/{name}")
                    shell('mcopy -i /qa/report.img "/qa/$1" "::$1"', name)

        arch = output("info", "--format", "{{.Host.Arch}}")
        evidence["engine_arch"] = arch
        evidence["image_id"] = output("image", "inspect", "--format", "{{.Id}}", IMAGE)
        kvm = (
            ["--device", "/dev/kvm"]
            if arch in {"arm64", "aarch64"}
            else ["-e", "KVM=N"]
        )
        boot = [
            "run",
            "-d",
            "--name",
            vm,
            "--network",
            "none",
            *mounts,
            *kvm,
            "-e",
            "VERSION=11e",
            "-e",
            "NETWORK=N",
            "-e",
            "WEB=N",
            "-e",
            "SHUTDOWN=N",
            "-e",
            "RAM_SIZE=3456M",
            "-e",
            "RAM_MINIMUM=3456M",
            "-e",
            "CPU_CORES=3",
            "-e",
            "DISK_SIZE=64G",
            "-e",
            "DISK_FMT=qcow2",
            "-e",
            "ALLOCATE=N",
        ]
        phases = ("install", "verify") if install else ("test", *reboots)
        for phase in phases:
            run_id = token
            if phase in reboots:
                run_id += "-" + phase
                # Keep the guest disk and its installed driver for this boot.
                # Reformat the transport so a stale guest result cannot pass.
                shell(
                    'mformat -F -v "$2" -i /qa/report.img ::;'
                    ' echo "$1" >/qa/run.id; mcopy -i /qa/report.img /qa/run.id ::',
                    run_id,
                    label,
                )
                for name in reboots[phase]:
                    shell('mcopy -i /qa/report.img "/qa/$1" "::$1"', name)
            # The unattended answer file selects Disk 1. Attach the report disk
            # only after Setup has partitioned the system disk and powered off.
            devices = [] if phase == "install" else ["-e", f"ARGUMENTS={USB}"]
            print(f"Windows ARM64 {phase}: {vm}", flush=True)
            run(*boot, *devices, IMAGE, stdout=subprocess.DEVNULL)
            try:
                if phase == "install":
                    press_installer_key(cli, vm, timeout)
                status = run(
                    "wait", vm, stdout=subprocess.PIPE, timeout=timeout
                ).stdout.strip()
                if status != b"0":
                    raise RuntimeError(f"dockur exited with {status!r}")
            finally:
                logs = subprocess.run(
                    [*cli, "logs", vm],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    check=False,
                )
                evidence[f"{phase}_log"] = logs.stdout.decode(errors="replace")
                remove("rm", "-f", "-v", vm)
            if phase == "install":
                # With NETWORK=N and a guest-initiated shutdown, dockur may
                # omit its boot marker. Otherwise removal of the ISO makes it
                # back up the completed disk and try a fresh network install.
                shell(
                    "test -s /storage/data.qcow2; touch /storage/windows.boot; rm -f /storage/custom.iso"
                )
                # A failed verification can be retried from this installed disk.
                rollback.pop_all()
                continue
            report = json.loads(shell("mtype -i /qa/report.img ::result.json"))
            if (
                report.get("run") != run_id
                or report.get("arch") != "ARM64"
                or "error" in report
            ):
                raise ValueError("invalid Windows ARM guest result")
            on_report(phase, report)


def press_installer_key(cli, vm, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        log = subprocess.check_output([*cli, "logs", vm], stderr=subprocess.STDOUT)
        if b"BdsDxe: starting Boot" in log:
            # The evaluation ISO briefly asks for a key before starting Windows PE.
            code = """import socket
import time
with socket.socket(socket.AF_UNIX) as monitor:
    monitor.connect("/run/shm/monitor.sock")
    for _ in range(12):
        monitor.sendall(b"sendkey spc\\n")
        time.sleep(0.4)
"""
            subprocess.run([*cli, "exec", vm, "python3", "-c", code], check=True)
            return
        if (
            subprocess.check_output(
                [*cli, "inspect", "-f", "{{.State.Running}}", vm]
            ).strip()
            != b"true"
        ):
            raise RuntimeError("installer exited before boot")
        time.sleep(1)
    raise TimeoutError("timed out waiting for Windows installer firmware")


def check_arm_exe(path):
    with path.open("rb") as f:
        if f.read(2) == b"MZ":
            f.seek(0x3C)
            f.seek(int.from_bytes(f.read(4), "little"))
            if f.read(6) == b"PE\0\0\x64\xaa":
                return
    raise ValueError(f"{path} is not an ARM64 Windows executable")
