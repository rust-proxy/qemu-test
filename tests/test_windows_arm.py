import json
import subprocess
from pathlib import Path

import pytest

from guest.windows_arm import smoke_arm
from qemu_test import windows_arm
from qemu_test.windows_arm import check_arm_exe


@pytest.mark.parametrize("machine", [0xAA64, 0x8664])
def test_require_native_arm64_probe(tmp_path: Path, machine):
    # Both machine types can execute on Windows ARM. Only one tests the native ABI.
    image = bytearray(128)
    image[:2] = b"MZ"
    image[0x3C:0x40] = (64).to_bytes(4, "little")
    image[64:70] = b"PE\0\0" + machine.to_bytes(2, "little")
    path = tmp_path / "probe.exe"
    path.write_bytes(image)
    if machine == 0xAA64:
        check_arm_exe(path)
    else:
        with pytest.raises(ValueError, match="ARM64"):
            check_arm_exe(path)


@pytest.fixture
def arm_engine(monkeypatch):
    commands = []
    run_ids = []

    def run(command, **kwargs):
        assert command[0] == "podman"
        args = command[1:]
        commands.append(args)
        output = b""
        if args[:2] == ["volume", "exists"]:
            return subprocess.CompletedProcess(command, 1)
        if args[0] == "info":
            output = b"arm64"
        elif args[0] == "wait":
            output = b"0"
        elif args[0] == "exec" and "mformat" in " ".join(args):
            run_ids.append(args[-2])
        elif args[0] == "exec" and "mtype" in " ".join(args):
            output = json.dumps({"run": run_ids[-1], "arch": "ARM64"}).encode()
        return subprocess.CompletedProcess(command, 0, output)

    monkeypatch.setattr(windows_arm, "podman_command", lambda _: ["podman"])
    monkeypatch.setattr(windows_arm, "press_installer_key", lambda *args: None)
    monkeypatch.setattr(subprocess, "run", run)
    return commands, run_ids


def test_install_attaches_report_disk_only_after_setup(tmp_path, arm_engine):
    commands, run_ids = arm_engine
    iso = tmp_path / "test.iso"
    iso.write_bytes(b"fixture")
    smoke_arm(connection=None, volume="baseline", iso=iso, results=tmp_path)
    install, verify = [args for args in commands if "VERSION=11e" in args]
    usb = f"ARGUMENTS={windows_arm.USB}"
    assert usb not in install and usb in verify
    assert ["volume", "rm", "baseline"] not in commands
    evidence = json.loads(next(tmp_path.glob("*/result.json")).read_text())
    assert evidence["passed"] and evidence["verify"]["run"] == run_ids[0]


def test_reboot_uses_private_storage_and_a_fresh_report(tmp_path, arm_engine):
    commands, run_ids = arm_engine
    probe = tmp_path / "probe.exe"
    probe.write_bytes(b"probe")
    reports = {}

    windows_arm.run_arm(
        connection=None,
        volume="baseline",
        iso=None,
        oem={},
        files={"probe.exe": probe, "optional.dll": None},
        reboots={"second": ["probe.exe"]},
        label="QATEST",
        timeout=1,
        evidence={"run": "example"},
        on_report=reports.__setitem__,
    )

    assert reports["second"]["run"] == "example-second"
    assert run_ids == ["example", "example-second"]
    assert any("baseline:/base:ro" in command for command in commands)
    assert ["volume", "rm", "qemu-test-example-disk"] in commands
    assert ["volume", "rm", "baseline"] not in commands


@pytest.mark.parametrize(
    "report",
    [
        {"run": "previous", "arch": "ARM64"},
        {"run": "current", "arch": "AMD64"},
        {"run": "current", "arch": "ARM64", "error": "guest failed"},
    ],
)
def test_reject_invalid_report(report):
    with pytest.raises(ValueError, match="invalid Windows ARM guest result"):
        windows_arm._read_report(lambda _: json.dumps(report), "current")
