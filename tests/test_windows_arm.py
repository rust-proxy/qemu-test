from pathlib import Path

import pytest
from qemu_test.windows_arm import check_arm_exe


@pytest.mark.parametrize("machine", [0xAA64, 0x8664])
def test_require_native_arm64_probe(tmp_path: Path, machine):
    # Both machine types can execute on Windows ARM. Only one tests the native ABI.
    image = bytearray(128)
    image[:2] = b"MZ"
    image[0x3C:0x40] = (64).to_bytes(4, "little")
    image[64:70] = b"PE\0\0" + machine.to_bytes(2, "little")
    path = tmp_path / "probe.exe"
    path.write_bytes(image)
    if machine == 0xAA64:
        check_arm_exe(path)
    else:
        with pytest.raises(ValueError, match="ARM64"):
            check_arm_exe(path)
