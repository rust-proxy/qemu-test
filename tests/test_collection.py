"""Check the CLI boundary without opening an inventory or starting a guest."""

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def collect(*args):
    return subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", *args],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )


def test_default_is_host_only():
    result = collect()
    assert result.returncode == 0, result.stderr
    assert "test_default_is_host_only" in result.stdout
    assert "test_smoke.py" not in result.stdout


@pytest.mark.parametrize(
    "args,case",
    [
        (["windows-x64"], "test_windows_version"),
        (["macos-x64", "--shutdown"], "test_macos_binary"),
        (["windows-arm", "--volume", "example"], "test_windows_arm_copy"),
    ],
)
def test_explicit_target_selects_one_platform(args, case):
    result = collect("guest", "--target", *args)
    assert result.returncode == 0, result.stderr
    assert result.stdout.count("test_smoke.py::") == 1
    assert case in result.stdout


@pytest.mark.parametrize(
    "args,expected",
    [
        (["guest"], "--target"),
        (["--target", "windows-x64"], "guest/"),
        (["guest", "--target", "windows-arm"], "--volume"),
        (["guest", "--target", "windows-x64", "--shutdown"], "--shutdown"),
        (["guest", "--target", "macos-x64", "--volume", "vm"], "--volume"),
    ],
)
def test_reject_ambiguous_selection(args, expected):
    result = collect(*args)
    assert result.returncode == pytest.ExitCode.USAGE_ERROR
    assert expected in result.stderr
