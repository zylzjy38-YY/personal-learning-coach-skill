"""In-process checks for read-only progress commands."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from .test_evidence_lookup import BASE, make_tree, store
else:
    from test_evidence_lookup import BASE, make_tree, store


def invoke_cli(*args):
    stdout = io.StringIO()
    stderr = io.StringIO()
    argv = ["progress_store.py", *(str(arg) for arg in args)]
    with patch.object(sys, "argv", argv), redirect_stdout(stdout), redirect_stderr(stderr):
        try:
            store.main()
            code = 0
        except SystemExit as exc:
            code = exc.code
    return code, stdout.getvalue(), stderr.getvalue()


def create_entry_link(kind, link, target):
    if kind == "symlink":
        try:
            os.symlink(target, link, target_is_directory=Path(target).is_dir())
        except (OSError, NotImplementedError) as exc:
            raise unittest.SkipTest(f"symbolic links unavailable: {exc}")
    elif kind == "junction":
        if os.name != "nt":
            raise unittest.SkipTest("Junctions are Windows-only")
        try:
            import _winapi
            _winapi.CreateJunction(str(target), str(link))
        except (ImportError, AttributeError, OSError) as exc:
            raise unittest.SkipTest(f"Junctions unavailable: {exc}")
    else:
        raise ValueError("unknown link kind: " + kind)


class ProgressCliTests(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.project = Path(area.name).resolve() / "project"
        self.project.mkdir()
        self.root = self.project / ".learning"

    def populate(self, target):
        for name, data in make_tree().items():
            path = target / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)

    def test_validate_checks_contents_without_printing_metadata(self):
        self.populate(self.root)
        expected = store.snapshot(self.root)
        with patch.object(store, "revision", side_effect=AssertionError("unexpected hash")):
            code, out, err = invoke_cli("validate", "--root", self.project)
        self.assertEqual((code, json.loads(out), err), (0, {"valid": True}, ""))
        code, out, err = invoke_cli("snapshot", "--root", self.project)
        self.assertEqual((code, json.loads(out), err), (0, expected, ""))
        (self.root / BASE / "history.md").write_bytes(b"<<<<<<< HEAD\n")
        code, out, err = invoke_cli("validate", "--root", self.project)
        self.assertEqual((code, out), (1, ""))
        self.assertIn("unresolved merge markers", err)

    def test_trusted_link_requires_opt_in(self):
        outside = self.project.parent / "records"
        self.populate(outside)
        create_entry_link("symlink", self.root, outside)
        for command in ("snapshot", "validate"):
            self.assertEqual(invoke_cli(command, "--root", self.project)[0], 1)
            result = invoke_cli(command, "--root", self.project, "--follow-root-link")
            self.assertEqual(result[0], 0, result[2])
        target = self.project / "external.md"
        target.write_bytes(b"synthetic")
        create_entry_link("symlink", outside / "internal.md", target)
        code, out, err = invoke_cli("validate", "--root", self.project, "--follow-root-link")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("escapes repository", err)

    @unittest.skipUnless(os.name == "nt", "Windows Junctions only")
    def test_junction_requires_opt_in(self):
        outside = self.project.parent / "records"
        self.populate(outside)
        create_entry_link("junction", self.root, outside)
        self.assertEqual(invoke_cli("validate", "--root", self.project)[0], 1)
        code, out, err = invoke_cli("validate", "--root", self.project, "--follow-root-link")
        self.assertEqual((code, json.loads(out), err), (0, {"valid": True}, ""))


if __name__ == "__main__":
    unittest.main()
