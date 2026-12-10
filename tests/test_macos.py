import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from qemu_test.macos import run_binary


class RemoteBinaryTest(unittest.TestCase):
    def test_preserves_payload_arguments_and_guest_exit_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "test binary"
            binary.write_bytes(b"abc")

            def run(argv, *, stdin, **kwargs):
                self.assertEqual(stdin.read(), b"abc")
                self.assertEqual(argv[-2], "guest")
                self.assertIn("'two words'", argv[-1])
                self.assertIn("ba7816bf", argv[-1])
                self.assertEqual(kwargs["timeout"], 17)
                return subprocess.CompletedProcess(argv, 9, b"guest output")

            with patch("qemu_test.ssh.subprocess.run", side_effect=run):
                report = run_binary("guest", binary, ["two words"], 17)

        self.assertEqual(report["exitcode"], 9)
        self.assertEqual(report["output"], "guest output")
