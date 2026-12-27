"""Verify kind and track scoping for the standalone knowledge-base lookup tool."""
import importlib.util
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[1] / "tools/kb_lookup.py"
spec = importlib.util.spec_from_file_location("kb_lookup", SOURCE)
kb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kb)


class ScopeTests(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.root = Path(area.name).resolve() / "data"
        self.root.mkdir()

    def write_file(self, relative_path, content="needle\n"):
        path = self.root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def configure(self, tracks):
        (self.root / "catalog.json").write_text(
            json.dumps({"tracks": tracks}),
            encoding="utf-8",
        )

    def guarded_reader(self, read_paths, allowed_paths):
        original_read_text = Path.read_text
        catalog_path = (self.root / "catalog.json").resolve()
        allowed_resolved = {path.resolve() for path in allowed_paths}

        def guarded_read(path, *args, **kwargs):
            resolved = path.resolve()
            if resolved != catalog_path:
                read_paths.append(resolved)
                if resolved not in allowed_resolved:
                    raise AssertionError(f"Read out-of-scope file: {resolved}")
            return original_read_text(path, *args, **kwargs)

        return guarded_read

    def test_filters_apply_before_content_reads_and_limit(self):
        allowed = [self.write_file(name) for name in (
            "syllabi/science.md", "past-papers/science/ok.md", "problem-banks/science/ok.txt",
        )]
        for name in ("past-papers/social-science/other.md", "past-papers/science-extra/a.md",
                     "syllabi/science.md.txt", "syllabi/science/extra.md"):
            self.write_file(name, "needle\n" * 8)
        self.configure({"science": {
            "syllabus": "syllabi/science.md",
            "past_papers_dir": "past-papers/science",
            "problem_banks_dir": "problem-banks/science/",
        }})
        reads = []
        with patch.object(Path, "read_text", self.guarded_reader(reads, allowed)):
            result = kb.cmd_search(self.root, ["needle"], track="science", limit=1)
        self.assertCountEqual(reads, allowed)
        self.assertEqual([m["path"] for m in result["matches"]], ["past-papers/science/ok.md"])
        self.assertEqual(result["counts"], {"syllabi": 1, "past-papers": 1,
                                            "textbooks": 0, "problem-banks": 1})

        output = StringIO()
        args = ["kb_lookup", "search", "needle", "--root", str(self.root),
                "--track", "science", "--kind", "syllabi"]
        with patch("sys.argv", args), redirect_stdout(output), \
                patch.object(Path, "read_text", self.guarded_reader([], allowed[:1])):
            kb.main()
        result = json.loads(output.getvalue())
        self.assertEqual([m["path"] for m in result["matches"]], ["syllabi/science.md"])
        self.assertEqual(result["counts"]["past-papers"], 0)

    def test_without_track_no_catalog_is_needed(self):
        syllabus = self.write_file("syllabi/one.md")
        self.write_file("past-papers/one.md")
        with patch.object(kb, "load_catalog", side_effect=AssertionError("catalog read")):
            self.assertEqual(len(kb.cmd_search(self.root, ["needle"])["matches"]), 2)
            with patch.object(Path, "read_text", self.guarded_reader([], [syllabus])):
                result = kb.cmd_search(self.root, ["needle"], kind="syllabi")
        self.assertEqual([m["path"] for m in result["matches"]], ["syllabi/one.md"])

    def test_unknown_track_and_whole_directory_fallback(self):
        allowed = self.write_file("past-papers/Science/a.md")
        self.write_file("past-papers/social-science/a.md")
        self.write_file("syllabi/science.md")
        self.configure({"science": {}})
        reads = []
        with patch.object(Path, "read_text", self.guarded_reader(reads, [allowed])):
            with self.assertRaisesRegex(ValueError, "Unknown track: missing"):
                kb.cmd_search(self.root, ["needle"], track="missing")
            self.assertEqual(reads, [])
            kb.cmd_search(self.root, ["needle"], track="science")
        self.assertEqual(reads, [allowed])


if __name__ == "__main__":
    unittest.main()
