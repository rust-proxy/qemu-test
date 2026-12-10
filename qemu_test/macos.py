"""Compatibility entry point for privileged x86_64 macOS guest programs."""

from .evidence import digest
from .ssh import run_binary as _run_binary

__all__ = ["digest", "run_binary"]


def run_binary(guest, path, arguments, timeout):
    return _run_binary(
        guest,
        path,
        arguments,
        timeout,
        system="Darwin",
        architecture="x86_64",
        sudo=True,
    )
