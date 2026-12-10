"""Run one ignored Rust integration test and check that libtest selected it."""


def exact_args(case):
    return ["--ignored", "--exact", case, "--test-threads=1", "--color=never"]


def verify_libtest(output, case):
    if (
        f"test {case} ... ok" not in output
        or "test result: ok. 1 passed; 0 failed; 0 ignored;" not in output
    ):
        raise ValueError(f"guest did not pass the exact test {case}")
