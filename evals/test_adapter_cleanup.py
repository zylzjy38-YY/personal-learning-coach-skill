"""Check real direct children before the test's own fallback cleanup."""
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import collect_predictions


ADAPTER = r"""
import json, sys, time
from pathlib import Path

mode = json.loads(sys.stdin.readline())["prompt"]
ready = Path(sys.argv[1]) / "peer.ready"
if mode == "fail":
    deadline = time.monotonic() + 8
    while not ready.exists():
        if time.monotonic() >= deadline:
            sys.exit(1)
        time.sleep(0.01)
    sys.exit(29)
ready.touch()
time.sleep(12)
"""


class AdapterCleanupTests(unittest.TestCase):
    def test_fail_fast_reaps_real_direct_children_before_returning(self):
        with tempfile.TemporaryDirectory() as directory:
            spawned = []
            original = subprocess.Popen

            def record_popen(*args, **kwargs):
                process = original(*args, **kwargs)
                spawned.append(process)
                return process

            prompts = {"one": ("C-1", "fail"), "two": ("C-2", "block")}
            command = [sys.executable, "-B", "-c", ADAPTER, directory]
            try:
                with mock.patch.object(subprocess, "Popen", side_effect=record_popen):
                    with self.assertRaisesRegex(ValueError, r"^Batch 1: adapter failed with exit code 29$"):
                        collect_predictions.collect(prompts, command, 2, 10, fail_fast=True)
                self.assertEqual(len(spawned), 2)
                codes = [process.returncode for process in spawned]
                self.assertIn(29, codes)
                self.assertNotIn(None, codes)
                self.assertNotIn(0, codes)
            finally:
                for process in spawned:
                    if process.poll() is None:
                        process.kill()
                    process.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
