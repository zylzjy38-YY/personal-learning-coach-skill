"""Check output support before collecting predictions, without a real adapter."""
import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import collect_predictions as collector


class OutputPreflightTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.output = self.root / "out.jsonl"

    def rejected(self):
        error = io.StringIO()
        with mock.patch.object(sys, "argv", ["collect", "--output", str(self.output), "--", "unused"]), \
                mock.patch.object(collector, "collect") as collect, contextlib.redirect_stderr(error), \
                self.assertRaises(SystemExit) as raised:
            collector.main()
        self.assertEqual(raised.exception.code, 2)
        collect.assert_not_called()
        return error.getvalue()

    def test_unsupported_links_leave_no_file(self):
        with mock.patch.object(os, "link", side_effect=OSError("unsupported")):
            self.assertIn("unsupported", self.rejected())
        self.assertEqual(list(self.root.iterdir()), [])

    def test_probe_does_not_remove_another_writers_file(self):
        def race(source, target):
            Path(target).write_text("keep", encoding="utf-8")
            raise FileExistsError("collision")

        with mock.patch.object(os, "link", side_effect=race):
            self.assertIn("collision", self.rejected())
        other, = self.root.iterdir()
        self.assertEqual(other.read_text(encoding="utf-8"), "keep")

    def test_dangling_symlink_is_already_in_use(self):
        try:
            self.output.symlink_to(self.root / "missing")
        except OSError as exc:
            self.skipTest(f"symlink unavailable: {exc}")
        self.assertIn("new file", self.rejected())
        self.assertTrue(self.output.is_symlink())


if __name__ == "__main__":
    unittest.main()
