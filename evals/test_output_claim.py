"""Offline checks for coordinating collectors before any adapter work."""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import collect_predictions as collector


@unittest.skipUnless(os.name == "nt" or sys.platform.startswith("linux"), "requires Windows or Linux")
class OutputClaimTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.output = self.root / "predictions.jsonl"

    def test_competing_process_stops_before_starting_adapter(self):
        marker = self.root / "started"
        adapter = "from pathlib import Path; import sys; Path(sys.argv[1]).touch()"
        command = [sys.executable, "-B", collector.__file__, "--output", str(self.output),
                   "--claim-output", "--", sys.executable, "-c", adapter, str(marker)]
        with collector.claim_output(self.output), collector.claim_output(self.root / "other"):
            result = subprocess.run(command, capture_output=True, timeout=20)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn(b"Output lock already in use", result.stderr)
        self.assertFalse(marker.exists())
        self.assertEqual(list(self.root.iterdir()), [])

    def test_claim_covers_adapter_and_publication_and_releases_after_failure(self):
        def check_claim(*args, fail_fast=False):
            self.assertFalse(fail_fast)
            with self.assertRaises(OSError), collector.claim_output(self.output):
                self.fail("claim released early")

        def fail_publish(*args):
            check_claim()
            raise OSError("failed")

        args = ["collector", "--claim-output", "--output", str(self.output), "--", "unused"]
        with mock.patch.object(sys, "argv", args), contextlib.redirect_stderr(io.StringIO()), \
                mock.patch.object(collector, "collect", side_effect=check_claim) as collect, \
                mock.patch.object(collector, "publish", side_effect=fail_publish) as publish:
            with self.assertRaises(SystemExit) as error:
                collector.main()
            self.assertEqual(error.exception.code, 2)
            collect.assert_called_once()
            publish.assert_called_once()
        with collector.claim_output(self.output):
            self.assertFalse(self.output.exists())
        self.output.write_bytes(b"keep")
        with self.assertRaises(OSError), collector.claim_output(self.output):
            self.fail("published output was accepted")
        self.assertEqual(self.output.read_bytes(), b"keep")

    @unittest.skipUnless(os.name == "nt", "Windows lock names")
    def test_preserves_existing_lock_and_rejects_ambiguous_targets(self):
        lock = self.root / ".collect-predictions.jsonl.lock"
        lock.write_bytes(b"keep")
        for target in (self.output, lock, self.root / "x.", self.root / "x ", self.root / "CON.txt",
                       self.root / "LPT1", self.root / "out:stream"):
            with self.subTest(target=target), self.assertRaises(OSError), collector.claim_output(target):
                self.fail("reserved or occupied target was accepted")
        self.assertEqual(lock.read_bytes(), b"keep")
        with mock.patch.object(os, "open", side_effect=OSError) as attempt, \
                self.assertRaises(OSError), collector.claim_output(Path("D:relative")):
            self.fail("claim ignored open failure")
        self.assertEqual(attempt.call_args[0][0], Path("D:.collect-relative.lock"))

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux parent alias")
    def test_claim_shared_through_directory_symlink(self):
        alias = self.root / "alias"
        alias.symlink_to(self.root, target_is_directory=True)
        with collector.claim_output(self.output), self.assertRaises(OSError), \
                collector.claim_output(alias / self.output.name):
            self.fail("directory alias bypassed claim")


if __name__ == "__main__":
    unittest.main()
