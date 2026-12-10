"""Upload and run a program in a POSIX guest using the controller's OpenSSH client."""

import shlex
import subprocess

from .evidence import digest

_RUN = """set -eu
expected_system=$1
expected_arch=$2
sha=$3
sudo=$4
shift 4
system=$(uname -s)
arch=$(uname -m)
echo "$system $arch"
if [ -n "$expected_system" ] && [ "$expected_system" != "$system" ]; then
    echo "expected guest OS $expected_system, got $system" >&2
    exit 1
fi
if [ -n "$expected_arch" ] && [ "$expected_arch" != "$arch" ]; then
    echo "expected guest architecture $expected_arch, got $arch" >&2
    exit 1
fi
if [ "$system" = Darwin ]; then sw_vers -productVersion; fi
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cat > "$tmp/qa"
chmod 700 "$tmp/qa"
(
    cd "$tmp"
    if command -v sha256sum >/dev/null; then
        echo "$sha  qa" | sha256sum -c -
    else
        echo "$sha  qa" | shasum -a 256 -c -
    fi
)
if [ "$sudo" = yes ]; then sudo -n "$tmp/qa" "$@"; else "$tmp/qa" "$@"; fi
"""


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
