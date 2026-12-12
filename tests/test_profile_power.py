import subprocess
from pathlib import Path

import pytest

from qemu_test import Profile


def test_stop_requires_observed_exit(monkeypatch):
    target = Profile(
        "guest",
        "ssh",
        {"host": "qa", "container": "vm", "connection": "lab"},
        Path("."),
    )
    monkeypatch.setattr("qemu_test.podman_cli.podman", lambda: "podman")
    calls = []
    monkeypatch.setattr(subprocess, "run", lambda command, **kw: calls.append(command))
    monkeypatch.setattr(subprocess, "check_output", lambda command, **kw: "running 0\n")
    with pytest.raises(RuntimeError, match="still reports running"):
        target.power("stop")
    assert calls == [
        ["podman", "--connection", "lab", "stop", "--time", "150", "--", "vm"]
    ]


@pytest.mark.parametrize(
    ("ssh_code", "exitcode"), [(0, 0), (255, 0), (0xFFFFFFFF, 0), (255, 143)]
)
def test_native_shutdown_waits_for_clean_exit(monkeypatch, ssh_code, exitcode):
    target = Profile(
        "guest",
        "ssh",
        {
            "host": "qa",
            "container": "vm",
            "connection": "lab",
            "shutdown_command": ["sudo", "-n", "/sbin/shutdown", "-h", "now"],
        },
        Path("."),
    )
    monkeypatch.setattr("qemu_test.podman_cli.podman", lambda: "podman")
    states = iter(["running 0", f"exited {exitcode}"])
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **kw: next(states))
    calls = []

    def run(command, **kw):
        calls.append(command)
        return subprocess.CompletedProcess(
            command, ssh_code if command[0] == "ssh" else 0
        )

    monkeypatch.setattr(subprocess, "run", run)
    if exitcode:
        with pytest.raises(RuntimeError, match="code 143"):
            target.power("stop")
    else:
        assert target.power("stop") == {"status": "exited", "exitcode": 0}
    ssh, wait = calls
    assert ssh[-2:] == ["qa", "sudo -n /sbin/shutdown -h now"]
    assert wait == ["podman", "--connection", "lab", "wait", "--", "vm"]
