"""Public entry point for disposable Windows and attached POSIX guest sessions."""

import json
import shlex
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from uuid import uuid4

from . import ssh
from .evidence import digest
from .profiles import Profile, profile
from .qga import powershell


class WindowsSession:
    def __init__(self, process, control, work, target):
        self.process = process
        self.control = control
        self.work = work
        self.backend = target.backend
        self.base = target.settings["base"]

    def response(self):
        line = self.process.stdout.readline()
        if not line:
            raise RuntimeError(f"guest worker exited; see {self.work / 'worker.log'}")
        return json.loads(line)

    def request(self, op, **fields):
        self.process.stdin.write(json.dumps(dict(op=op, **fields)) + "\n")
        self.process.stdin.flush()
        response = self.response()
        if "error" in response:
            raise RuntimeError(response["error"])
        return response["value"]

    def upload(self, path, dest):
        shutil.copyfile(path, self.control / "payload")
        self.request("upload", dest=dest)

    def execute(self, path, *args, timeout=90):
        return self.request("execute", path=path, args=args, timeout=timeout)

    def info(self):
        return self.request("info")

    def run_binary(self, path, arguments=(), timeout=90, *, sudo=False):
        if sudo:
            raise ValueError("QGA runs as its Windows service account")
        dest = rf"C:\Windows\Temp\qa-{uuid4().hex}.exe"
        self.upload(path, dest)
        sha = digest(path)
        if (
            powershell(self, f"(Get-FileHash -LiteralPath '{dest}').Hash").lower()
            != sha
        ):
            raise ValueError("guest executable hash mismatch")
        result = self.execute(dest, *arguments, timeout=timeout)
        return {
            "sha256": sha,
            "exitcode": result.get("exitcode", 1),
            "output": result["out"] + result["err"],
        }


class SSHSession:
    backend = "ssh"

    def __init__(self, target, work):
        self.target = target
        self.work = work

    def run_binary(
        self,
        path,
        arguments=(),
        timeout=90,
        *,
        sudo=False,
        system=None,
        architecture=None,
    ):
        settings = self.target.settings
        return ssh.run_binary(
            settings["host"],
            path,
            arguments,
            timeout,
            system=system or settings.get("system"),
            architecture=architecture or settings.get("architecture"),
            ssh_options=settings.get("ssh_options", ()),
            sudo=sudo,
        )


@contextmanager
def _overlay(target, work, state):
    shared = target.controller_path("share")
    # The controller and engine see this unique directory on the same share.
    with tempfile.TemporaryDirectory(prefix=".qemu-test-", dir=shared) as directory:
        control = Path(directory)
        spec = {
            "base": target.settings["base"],
            "cache": target.settings["cache"],
            "work": work.relative_to(shared).as_posix(),
        }
        (control / "request.json").write_text(json.dumps(spec), encoding="utf-8")
        ssh_command = target.engine_ssh()
        if ssh_command:
            shutil.copytree(
                Path(__file__).parent,
                control / "qemu_test",
                ignore=shutil.ignore_patterns("__pycache__"),
            )
            remote = PurePosixPath(target.settings["engine_share"]) / control.name
            command = [
                *ssh_command,
                f"cd {shlex.quote(str(remote))} && exec python3 -B -m qemu_test._worker .",
            ]
        else:
            command = [sys.executable, "-m", "qemu_test._worker", str(control)]
        with (control / "worker.log").open("wb") as log:
            proc = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=log,
                text=True,
                encoding="utf-8",
            )
            guest = WindowsSession(proc, control, work, target)
            try:
                if not guest.response().get("ready"):
                    raise RuntimeError("guest did not report ready")
                yield guest
            finally:
                try:
                    proc.stdin.close()
                finally:
                    proc.stdout.close()
                    code = proc.wait()
                    log.flush()
                    work.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(control / "worker.log", work / "worker.log")
                if code:
                    raise RuntimeError(
                        f"guest worker exited {code}; see {work / 'worker.log'}"
                    )
                state["shutdown"] = "stopped"


@contextmanager
def open_guest(target, *, config=None, results=None, shutdown=False):
    """Create a private overlay or attach to SSH. Only stop attached guests on request."""
    if not isinstance(target, Profile):
        target = profile(target, config)
    overlay = target.backend == "windows-overlay"
    default_root = target.controller_path("share") if overlay else Path.cwd()
    root = Path(results).resolve() if results else default_root / "runs"
    if overlay:
        root.relative_to(target.controller_path("share"))
    elif shutdown:
        target.container_command()
    work = root / uuid4().hex
    state = {
        "profile": target.name,
        "backend": target.backend,
        "shutdown": "unverified",
    }
    try:
        if overlay:
            with _overlay(target, work, state) as session:
                yield session
        else:
            work.mkdir(parents=True)
            try:
                yield SSHSession(target, work)
            finally:
                if shutdown:
                    observed = target.power("stop")
                    state["shutdown"] = observed["status"]
                    state["container_exitcode"] = observed["exitcode"]
                else:
                    state["shutdown"] = "not-requested"
    finally:
        work.mkdir(parents=True, exist_ok=True)
        (work / "session.json").write_text(
            json.dumps(state, indent=2), encoding="utf-8"
        )
