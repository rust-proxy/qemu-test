"""Upload and run a program in a POSIX guest using the controller's OpenSSH client."""

import shlex
import subprocess
from pathlib import Path

from .evidence import digest

_RUN = (Path(__file__).parent / "scripts" / "run-binary.sh").read_text(encoding="utf-8")


def run_binary(
    guest,
    path,
    arguments,
    timeout,
    *,
    system=None,
    architecture=None,
    sudo=False,
    ssh_options=(),
):
    """Return the checksum, exit code and combined output of the guest process."""
    sha = digest(path)
    script = shlex.join(
        [
            "sh",
            "-c",
            _RUN,
            "qemu-test",
            system or "",
            architecture or "",
            sha,
            "yes" if sudo else "no",
            *arguments,
        ]
    )
    with path.open("rb") as source:
        result = subprocess.run(
            ["ssh", "-T", "-o", "BatchMode=yes", *ssh_options, "--", guest, script],
            stdin=source,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            check=False,
        )
    return {
        "sha256": sha,
        "exitcode": result.returncode,
        "output": result.stdout.decode(errors="replace"),
    }
