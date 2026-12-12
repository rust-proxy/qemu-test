"""Exercise the same public guest interfaces that downstream projects use."""

import json
from pathlib import Path

import pytest

from qemu_test import open_guest, profile

from .windows_arm import smoke_arm


@pytest.fixture
def guest(pytestconfig):
    options = pytestconfig.option
    selected = profile(options.profile or options.target)
    backend = "windows-overlay" if options.target == "windows-x64" else "ssh"
    if selected.backend != backend:
        raise ValueError(f"{options.target} requires a {backend} profile")
    with open_guest(
        selected, results=options.results, shutdown=options.shutdown
    ) as session:
        print(session.work, flush=True)
        yield session

    state = json.loads((session.work / "session.json").read_text(encoding="utf-8"))
    if backend == "windows-overlay":
        assert state["shutdown"] == "stopped"
    elif options.shutdown:
        assert state["shutdown"] in {"exited", "stopped"}
        assert state["container_exitcode"] == 0
    else:
        assert state["shutdown"] == "not-requested"


def check_result(guest, result):
    (guest.work / "result.json").write_text(
        json.dumps(result, indent=2), encoding="utf-8"
    )
    assert result["exitcode"] == 0, result


@pytest.mark.guest("windows-x64")
def test_windows_version(guest):
    version = guest.info()["version"]
    result = guest.execute(r"C:\Windows\System32\cmd.exe", "/d", "/c", "ver")
    check_result(guest, {**result, "qga": version})
    assert version and "Windows" in result["out"], result


@pytest.mark.guest("macos-x64")
def test_macos_binary(guest):
    result = guest.run_binary(
        Path(__file__).with_name("smoke.sh"),
        system="Darwin",
        architecture="x86_64",
    )
    check_result(guest, result)
    assert "guest: Darwin x86_64" in result["output"].splitlines(), result


@pytest.mark.guest("windows-arm")
def test_windows_arm_copy(pytestconfig):
    options = pytestconfig.option
    smoke_arm(
        connection=options.connection,
        volume=options.volume,
        results=options.results or Path("runs"),
    )
