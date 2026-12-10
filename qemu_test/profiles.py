"""Local guest inventory. Paths on the engine are independent of controller paths."""

import os
import shlex
import subprocess
import time
import tomllib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from .podman_cli import machine_ssh, podman_command, preferred_machine


@dataclass(frozen=True)
class Profile:
    name: str
    backend: str
    settings: dict
    directory: Path

    def controller_path(self, key):
        return (self.directory / Path(self.settings[key]).expanduser()).resolve()

    def engine_ssh(self):
        if machine := self.settings.get("machine"):
            return machine_ssh(machine)
        if engine := self.settings.get("engine"):
            return ["ssh", "-T", "-o", "BatchMode=yes", "--", engine]
        if os.name == "nt":
            machine = os.getenv("CONTAINER_CONNECTION") or preferred_machine()
            if not machine:
                raise ValueError(
                    f"{self.name}: configure a Linux engine or a local Podman machine"
                )
            return machine_ssh(machine)
        return []

    def container_command(self):
        if self.backend != "ssh" or not self.settings.get("container"):
            raise ValueError(
                f"{self.name}: configure a container to manage guest power"
            )
        return podman_command(self.settings.get("connection"))

    def _ssh(self, *argv):
        return [
            "ssh",
            "-T",
            "-o",
            "BatchMode=yes",
            "-o",
            "ConnectTimeout=5",
            *self.settings.get("ssh_options", ()),
            "--",
            self.settings["host"],
            shlex.join(argv),
        ]

    def _container_status(self, command, name):
        state, code = subprocess.check_output(
            [
                *command,
                "inspect",
                "--format",
                "{{.State.Status}} {{.State.ExitCode}}",
                "--",
                name,
            ],
            text=True,
        ).split()
        return state, int(code)

    def power(self, action):
        command = self.container_command()
        name = self.settings["container"]
        native = self.settings.get("shutdown_command")
        if action == "start":
            subprocess.run([*command, "start", "--", name], check=True)
        elif action == "stop" and native is not None:
            state, _ = self._container_status(command, name)
            if state not in {"exited", "stopped"}:
                # Shutdown can disconnect SSH before it returns the command's status.
                result = subprocess.run(self._ssh(*native), timeout=30, check=False)
                # Windows OpenSSH can report DWORD(-1) when the guest closes SSH.
                if result.returncode not in (0, 255, 0xFFFFFFFF):
                    result.check_returncode()
                try:
                    subprocess.run(
                        [*command, "wait", "--", name],
                        check=True,
                        stdout=subprocess.DEVNULL,
                        timeout=150,
                    )
                except subprocess.TimeoutExpired as exc:
                    raise TimeoutError(
                        f"{self.name}: no container exit after guest shutdown (SSH {result.returncode})"
                    ) from exc
        elif action == "stop":
            subprocess.run([*command, "stop", "--time", "150", "--", name], check=True)
        elif action != "status":
            raise ValueError(f"unknown power action: {action}")
        state, code = self._container_status(command, name)
        if action == "stop" and state not in {"exited", "stopped"}:
            raise RuntimeError(f"{self.name} still reports {state}")
        if action == "stop" and native is not None and code != 0:
            raise RuntimeError(
                f"{self.name}: container exited with code {code} after guest shutdown"
            )
        if action == "start" and state != "running":
            raise RuntimeError(f"{self.name} reports {state} after start")
        if action == "start" and self.backend == "ssh":
            deadline = time.monotonic() + 240
            while time.monotonic() < deadline:
                try:
                    ready = subprocess.run(
                        self._ssh("true"), capture_output=True, timeout=10, check=False
                    )
                except subprocess.TimeoutExpired:
                    continue
                if ready.returncode == 0:
                    break
                time.sleep(2)
            else:
                raise TimeoutError(
                    f"{self.name} is running but SSH did not become ready"
                )
        return {
            "status": state,
            "exitcode": code if state in {"exited", "stopped"} else None,
        }


def profiles(config=None):
    path = (
        Path(
            config
            or os.getenv("QEMU_TEST_CONFIG")
            or Path.home() / ".config/qemu-test/guests.toml"
        )
        .expanduser()
        .resolve()
    )
    with path.open("rb") as stream:
        inventory = tomllib.load(stream)["guests"]
    result = {}
    for name, settings in inventory.items():
        backend = settings.get("backend")
        if backend == "windows-overlay":
            required = {"share", "base", "cache"}
            if settings.get("engine") or settings.get("machine") or os.name == "nt":
                required.add("engine_share")
            if settings.get("machine") and settings.get("engine"):
                raise ValueError(f"{name}: choose one engine or machine")
            base = PurePosixPath(settings.get("base", ""))
            if base.is_absolute() or ".." in base.parts:
                raise ValueError(f"{name}: base must be relative to share")
        elif backend == "ssh":
            required = {"host"}
            if "shutdown_command" in settings:
                args = settings["shutdown_command"]
                if (
                    not isinstance(args, list)
                    or not args
                    or not all(isinstance(arg, str) for arg in args)
                    or not args[0]
                ):
                    raise ValueError(
                        f"{name}: shutdown_command must be a nonempty command argument list"
                    )
                required.add("container")
        else:
            raise ValueError(f"{name}: unknown backend {backend!r}")
        missing = sorted(key for key in required if not settings.get(key))
        if missing:
            raise ValueError(f"{name}: missing {', '.join(missing)}")
        result[name] = Profile(name, backend, settings, path.parent)
    return result


def profile(name, config=None):
    inventory = profiles(config)
    if name not in inventory:
        raise ValueError(f"unknown guest {name!r}; configured: {', '.join(inventory)}")
    return inventory[name]
