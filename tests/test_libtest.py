import pytest

from qemu_test.libtest import verify_libtest


def test_require_exact_guest_test():
    case = "guest_regression"
    summary = "test result: ok. 1 passed; 0 failed; 0 ignored;"
    verify_libtest(f"test {case} ... ok\n{summary}", case)
    with pytest.raises(ValueError, match="exact"):
        verify_libtest(f"test other_case ... ok\n{summary}", case)
    with pytest.raises(ValueError, match="exact"):
        verify_libtest("test result: ok. 0 passed; 0 failed; 0 ignored;", case)
