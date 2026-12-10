"""Compatibility adapter for a local Podman machine with a shared directory."""

from .engine import run_pytest as _run_pytest
from .podman_cli import machine_ssh


def run_pytest(machine, *, shared, remote_share, runs, files, data_env, pytest_args):
    fallback = shared.as_posix()
    if shared.drive.endswith(":"):
        fallback = f"/mnt/{shared.drive[0].lower()}/{shared.relative_to(shared.anchor).as_posix()}"
    return _run_pytest(
        machine_ssh(machine),
        shared=shared,
        remote_share=remote_share,
        fallback_share=fallback,
        runs=runs,
        files=files,
        data_env=data_env,
        pytest_args=pytest_args,
    )
