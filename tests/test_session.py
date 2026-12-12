import json

import pytest

from qemu_test import open_guest, profile
from qemu_test.cli import main


def test_inventory_and_session_shutdown_on_failure(tmp_path, monkeypatch):
    config = tmp_path / "guests.toml"
    config.write_text(
        '[guests.example]\nbackend="ssh"\nhost="sample"\ncontainer="sample"\n'
    )
    target = profile("example", config)
    calls = []
    monkeypatch.setattr(type(target), "container_command", lambda self: ["podman"])
    monkeypatch.setattr(
        type(target),
        "power",
        lambda self, cmd: calls.append(cmd) or {"status": "exited", "exitcode": 143},
    )
    with (
        pytest.raises(LookupError),
        open_guest(target, results=tmp_path, shutdown=True) as guest,
    ):
        folder = guest.work
        raise LookupError()
    assert json.loads((folder / "session.json").read_text())["shutdown"] == "exited"
    assert calls == ["stop"]
    with open_guest(target, results=tmp_path) as guest:
        folder = guest.work
    assert (
        json.loads((folder / "session.json").read_text())["shutdown"] == "not-requested"
    )
    assert calls == ["stop"]


def test_run_returns_child_exit_code(tmp_path, monkeypatch):
    config = tmp_path / "guests.toml"
    config.write_text('[guests.example]\nbackend="ssh"\nhost="sample"\n')

    def run(host, path, arguments, timeout, **kwargs):
        assert host == "sample" and arguments == ["two words"]
        return {"exitcode": 7, "output": "failed"}

    monkeypatch.setattr("qemu_test.ssh.run_binary", run)
    assert (
        main(
            [
                "--config",
                str(config),
                "run",
                "--results",
                str(tmp_path),
                "example",
                "prog",
                "two words",
            ]
        )
        == 7
    )
    assert json.loads(next(tmp_path.glob("*/result.json")).read_text())["exitcode"] == 7


def test_reject_baseline_outside_share(tmp_path):
    config = tmp_path / "guests.toml"
    config.write_text('[guests.foo]\nbackend="windows-overlay"\nbase="../disk"\n')
    with pytest.raises(ValueError, match="relative"):
        profile("foo", config)
