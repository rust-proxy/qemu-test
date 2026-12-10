"""Run pytest on an SSH engine with a directory shared with the controller."""

import shlex
import shutil
import subprocess
import tempfile
from importlib.metadata import version
from pathlib import Path

import qemu_test

REMOTE_RUN = """set -eu
marker=$1
fallback=$2
share=$3
data_env=$4
shift 4
if [ -d "$share/$marker" ]; then
    cd "$share"
elif [ -d "$fallback/$marker" ]; then
    cd "$fallback"
else
    echo "Share the data directory with the machine at $share." >&2
    exit 1
fi
export "$data_env=$PWD"
cd "$marker"
export PATH="$HOME/.local/bin:$PATH" PYTHONDONTWRITEBYTECODE=1
pytest_requirement=$1
shift
exec uv run --no-project --with "$pytest_requirement" python -m pytest "$@"
"""


def run_pytest(
    ssh_command,
    *,
    shared,
    remote_share,
    runs,
    files,
    data_env,
    pytest_args,
    fallback_share=None,
):
    # The marker prevents using a similarly named checkout on a different share.
    runs.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".qemu-test-share-", dir=runs) as marker:
        for path in files:
            shutil.copyfile(path, Path(marker) / path.name)
        shutil.copytree(
            Path(qemu_test.__file__).parent,
            Path(marker) / "qemu_test",
            ignore=shutil.ignore_patterns("__pycache__", "target"),
        )
        relative = Path(marker).relative_to(shared).as_posix()
        remote = shlex.join(
            [
                "bash",
                "-c",
                REMOTE_RUN,
                "qemu-test",
                relative,
                fallback_share or remote_share,
                remote_share,
                data_env,
                f"pytest=={version('pytest')}",
                *pytest_args,
            ]
        )
        return subprocess.run(
            [*ssh_command, remote],
            check=False,
        ).returncode
