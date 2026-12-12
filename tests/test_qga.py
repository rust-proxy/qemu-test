from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from qemu_test import qga


def test_slow_windows_boot_obeys_default_and_explicit_timeouts(monkeypatch):
    now = 0

    def sleep(seconds):
        nonlocal now
        now += seconds

    monkeypatch.setattr(
        qga, "time", SimpleNamespace(monotonic=lambda: now, sleep=sleep)
    )
    monkeypatch.setattr(qga.secrets, "randbelow", lambda _: 42)
    channel = Mock()
    channel.makefile.return_value.readline.return_value = b'\xff{"return":42}\n'

    def connect(name, timeout):
        if now < 180:
            raise TimeoutError("starting")
        return channel

    agent = qga.GuestAgent()
    agent.proc = Mock()
    agent.proc.poll.return_value = None
    agent.sock = agent.stream = None
    agent.connect_control = connect
    agent.call = Mock()
    with pytest.raises(TimeoutError, match="guest-ping timed out"):
        agent.wait_agent(timeout=10)
    assert now == 10
    agent.call.assert_not_called()
    agent.wait_agent()
    agent.call.assert_called_once_with("guest-ping")
    assert now == 180
