import shlex
import subprocess

from qemu_test.ssh import run_binary


def test_unprivileged_guest_with_no_platform_filter(tmp_path, monkeypatch):
    binary = tmp_path / "hello"
    binary.write_bytes(b"payload")
    arguments = ["two words", "literal'$()"]

    def capture(command, *, stdin, timeout, **kwargs):
        assert command[:-1] == [
            "ssh",
            "-T",
            "-o",
            "BatchMode=yes",
            "-F",
            "test config",
            "--",
            "guest",
        ]
        shell, flag, _script, name, system, arch, _sha, sudo, *argv = shlex.split(
            command[-1]
        )
        assert (shell, flag, name) == ("sh", "-c", "qemu-test")
        assert (system, arch, sudo) == ("", "", "no")
        assert argv == arguments
        assert stdin.read() == b"payload"
        assert timeout == 10
        return subprocess.CompletedProcess(command, 7, b"hello")

    monkeypatch.setattr(subprocess, "run", capture)
    result = run_binary(
        "guest", binary, arguments, 10, ssh_options=["-F", "test config"]
    )
    assert (result["exitcode"], result["output"]) == (7, "hello")
