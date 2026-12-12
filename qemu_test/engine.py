"""Run pytest on an SSH engine with a directory shared with the controller."""

import shlex
import shutil
import subprocess
import tempfile
from importlib.metadata import version
from pathlib import Path

import qemu_test

REMOTE_RUN = (Path(__file__).parent / "scripts" / "run-pytest.sh").read_text(
    encoding="utf-8"
)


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
