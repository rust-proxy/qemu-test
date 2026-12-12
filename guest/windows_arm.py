"""Install a dedicated QATEST baseline or smoke-test a private copy."""

import argparse
from pathlib import Path

from qemu_test.evidence import result_report
from qemu_test.windows_arm import run_arm

OEM = Path(__file__).with_name("windows-arm")


def smoke_arm(*, connection, volume, results, iso=None):
    phase = "verify" if iso else "test"
    with result_report(f"windows-arm-{phase}", results) as evidence:
        run_arm(
            connection=connection,
            volume=volume,
            iso=iso,
            oem={name: OEM / name for name in ("install.bat", "boot-task.ps1")},
            files={},
            reboots={},
            label="QATEST",
            timeout=7200,
            evidence=evidence,
            on_report=lambda name, report: evidence.update({name: report}),
        )
        if phase not in evidence:
            raise RuntimeError(f"Missing ARM64 {phase} report")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Install and verify a new QATEST volume."
    )
    parser.add_argument("--iso", required=True, type=Path)
    parser.add_argument("--volume", required=True)
    parser.add_argument("--connection")
    parser.add_argument("--results", type=Path, default=Path("runs"))
    smoke_arm(**vars(parser.parse_args()))
