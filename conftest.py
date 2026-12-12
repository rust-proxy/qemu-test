from pathlib import Path

import pytest

TARGETS = ("windows-x64", "macos-x64", "windows-arm")


def pytest_addoption(parser):
    group = parser.getgroup("QEMU guest smoke tests")
    group.addoption("--target", choices=TARGETS, help="guest platform to verify")
    group.addoption("--profile", help="x64 inventory profile (defaults to the target)")
    group.addoption(
        "--shutdown", action="store_true", help="stop the macOS container after testing"
    )
    group.addoption("--volume", help="installed QATEST Windows ARM64 base volume")
    group.addoption("--connection", help="Podman connection for Windows ARM64")
    group.addoption(
        "--results", type=Path, help="report directory (inside share for Windows x64)"
    )


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config, items):
    options = config.option
    guests = {
        item: marker.args[0]
        for item in items
        if (marker := item.get_closest_marker("guest"))
    }
    if not guests:
        if options.target:
            raise pytest.UsageError("Select guest/ when using --target.")
        return
    if not options.target:
        raise pytest.UsageError("Select a guest with --target: " + ", ".join(TARGETS))
    if options.shutdown and options.target != "macos-x64":
        raise pytest.UsageError("--shutdown requires a container-backed macOS profile")
    if options.target == "windows-arm":
        if options.profile or not options.volume:
            raise pytest.UsageError(
                "Windows ARM64 requires --volume and does not use --profile"
            )
    elif options.volume or options.connection:
        raise pytest.UsageError(
            "--volume and --connection require --target windows-arm"
        )
    deselected = [item for item, target in guests.items() if target != options.target]
    if deselected:
        items[:] = [item for item in items if item not in deselected]
        config.hook.pytest_deselected(items=deselected)
