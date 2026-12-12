"""Guest agent commands and orderly shutdown for the Windows test guest."""

import base64
import json
import secrets
import subprocess
import time


class GuestAgent:
    # Nested KVM can take several minutes to reach the Windows service manager.
    def wait_agent(self, timeout=360):
        deadline = time.monotonic() + timeout
        last_error = None
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError((self.work / "qemu.err").read_text(errors="replace"))
            try:
                # Each attempt must discard responses queued for earlier connections.
                token = secrets.randbelow(2**52)
                self.sock = self.connect_control("qga", 3)
                self.sock.settimeout(4)
                self.stream = self.sock.makefile("rb")
                sync = {"execute": "guest-sync-delimited", "arguments": {"id": token}}
                self.sock.sendall(b"\xff" + json.dumps(sync).encode() + b"\n")
                while True:
                    line = self.stream.readline()
                    if not line:
                        raise EOFError("guest agent disconnected")
                    if (
                        b"\xff" in line
                        and json.loads(line.split(b"\xff")[-1]).get("return") == token
                    ):
                        break
                self.sock.settimeout(30)
                self.call("guest-ping")
                return
            except (OSError, EOFError, ValueError, RuntimeError) as err:
                last_error = err
                self.disconnect()
                time.sleep(1)
        raise TimeoutError(f"guest-ping timed out: {last_error}")

    def disconnect(self):
        if self.stream:
            self.stream.close()
        if self.sock:
            self.sock.close()
        self.sock = self.stream = None

    def call(self, command, **args):
        self.sock.sendall(
            json.dumps({"execute": command, "arguments": args}).encode() + b"\n"
        )
        line = self.stream.readline()
        if not line:
            raise EOFError(f"QGA disconnected on {command}")
        reply = json.loads(line)
        if "error" in reply:
            raise RuntimeError(f"{command}: {reply['error']}")
        return reply["return"]

    def execute(self, path, *args, timeout=90):
        start = self.call(
            "guest-exec", path=path, arg=list(args), **{"capture-output": True}
        )
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            result = self.call("guest-exec-status", pid=start["pid"])
            if result["exited"]:
                for key in ("out", "err"):
                    result[key] = base64.b64decode(
                        result.pop(key + "-data", "")
                    ).decode("utf-8", "replace")
                return result
            time.sleep(0.25)
        raise TimeoutError(f"guest process {start['pid']} did not exit")

    def upload(self, path, dest):
        handle = self.call("guest-file-open", path=dest, mode="wb")
        try:
            with path.open("rb") as source:
                while chunk := source.read(48 * 1024):
                    result = self.call(
                        "guest-file-write",
                        handle=handle,
                        **{"buf-b64": base64.b64encode(chunk).decode()},
                    )
                    if result["count"] != len(chunk):
                        raise OSError(f"short write to {dest}")
        finally:
            self.call("guest-file-close", handle=handle)

    def stop(self):
        if self.stream and self.proc.poll() is None:
            try:
                # This is an isolated QA guest; close its GUI apps and let Windows flush the disk.
                self.call(
                    "guest-exec",
                    path=r"C:\Windows\System32\shutdown.exe",
                    arg=["/s", "/f", "/t", "0"],
                )
                self.disconnect()
                return self.proc.wait(timeout=90) == 0
            except (
                OSError,
                EOFError,
                ValueError,
                RuntimeError,
                subprocess.TimeoutExpired,
            ):
                pass
        self.disconnect()
        if self.proc.poll() is not None:
            return False
        try:
            with (
                self.connect_control("qmp", 5) as sock,
                sock.makefile("rb") as stream,
            ):
                json.loads(stream.readline())["QMP"]
                for command in ("qmp_capabilities", "system_powerdown"):
                    sock.sendall(json.dumps({"execute": command}).encode() + b"\n")
                    while True:
                        reply = json.loads(stream.readline())
                        if "error" in reply:
                            raise RuntimeError(reply["error"])
                        if "return" in reply:
                            break
            return self.proc.wait(timeout=55) == 0
        except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired):
            if self.proc.poll() is None:
                self.proc.kill()
            self.proc.wait()
            return False


def powershell(guest, script):
    result = guest.execute(
        r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe",
        "-NoProfile",
        "-NonInteractive",
        "-Command",
        script,
    )
    assert result.get("exitcode") == 0, result
    return result["out"].strip()
