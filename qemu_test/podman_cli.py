"""Locate the controller's Podman executable without assuming a host OS."""

import json
import os
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlsplit


def podman():
    name = os.getenv("PODMAN", "podman")
    found = shutil.which(name)
    if found:
        return found
    if name == "podman" and os.name == "nt" and os.getenv("LOCALAPPDATA"):
        installed = Path(os.environ["LOCALAPPDATA"]) / "Programs/Podman/podman.exe"
        if installed.is_file():
            return str(installed)
    raise SystemExit(
        f"Podman executable {name!r} not found. Set PODMAN or add it to PATH."
    )


def preferred_machine():
    machines = json.loads(
        subprocess.check_output([podman(), "machine", "list", "--format", "json"])
    )
    for provider in ("hyperv", "wsl"):
        candidates = [item for item in machines if item["VMType"].lower() == provider]
        if candidates:
            return min(candidates, key=lambda m: (not m.get("Default"), m["Name"]))[
                "Name"
            ]
    return None


def podman_command(connection=None):
    if (
        not connection
        and os.name == "nt"
        and not os.getenv("CONTAINER_CONNECTION")
        and not os.getenv("CONTAINER_HOST")
    ):
        connection = preferred_machine()
    return [podman(), "--connection", connection] if connection else [podman()]


def machine_ssh(machine):
    connections = json.loads(
        subprocess.check_output(
            [podman(), "system", "connection", "list", "--format", "json"]
        )
    )
    connection = next(
        (entry for entry in connections if entry["Name"] == machine), None
    )
    if not connection or not connection["IsMachine"]:
        raise SystemExit(f"No local Podman machine connection named {machine!r}")
    uri = urlsplit(connection["URI"])
    if uri.scheme != "ssh" or uri.hostname not in {"127.0.0.1", "::1", "localhost"}:
        raise SystemExit(f"The connection for {machine!r} must use SSH on loopback")

    return [
        "ssh",
        "-T",
        "-o",
        "BatchMode=yes",
        "-o",
        "IdentitiesOnly=yes",
        "-o",
        "StrictHostKeyChecking=accept-new",
        "-o",
        f"HostKeyAlias=podman-{machine}",
        "-o",
        "ConnectTimeout=10",
        "-p",
        str(uri.port),
        "-i",
        connection["Identity"],
        f"{uri.username}@{uri.hostname}",
    ]
