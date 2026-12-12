import json
import subprocess

import pytest

from qemu_test.podman_cli import podman_command, preferred_machine


@pytest.mark.parametrize(
    "providers,expected",
    [
        (["wsl", "hyperv"], "vm-1"),
        (["wsl"], "vm-0"),
        ([], None),
    ],
)
def test_preferred_machine(monkeypatch, providers, expected):
    machines = [
        {"Name": f"vm-{i}", "VMType": t, "Default": i == 0}
        for i, t in enumerate(providers)
    ]
    monkeypatch.setattr("qemu_test.podman_cli.podman", lambda: "podman")
    monkeypatch.setattr(subprocess, "check_output", lambda *a: json.dumps(machines))
    assert preferred_machine() == expected


def test_explicit_connection_skips_discovery(monkeypatch):
    monkeypatch.setattr("qemu_test.podman_cli.podman", lambda: "podman")
    assert podman_command("chosen") == ["podman", "--connection", "chosen"]
