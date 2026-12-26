"""Exercise the standalone lookup tool using only temporary, synthetic input."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import redirect_stdout
from io import StringIO

SOURCE = Path(__file__).resolve().parents[1] / "tools/kb_lookup.py"
spec = importlib.util.spec_from_file_location("kb_lookup", SOURCE)
kb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kb)


class LookupTests(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.root = Path(area.name).resolve() / "data"
        self.papers = self.root / "past-papers"
        self.papers.mkdir(parents=True)

    def test_unicode_scoring_and_line_numbers(self):
        path = self.papers / "Straße.txt"
        path.write_bytes("\ufeffno\r\nStraße STRASSE\u2028数学 Straße\r数学\n".encode() + b"\xffSTRASSE")
        result = kb.cmd_search(self.root, ["strasse，数学", "STRASSE"])
        self.assertEqual(result["queries"], ["strasse", "数学"])
        self.assertEqual(result["counts"]["past-papers"], 1)
        self.assertEqual(result["matches"], [{
            "bucket": "past-papers", "path": "past-papers/Straße.txt", "abs_path": str(path),
            "matched_tokens": ["strasse", "数学"], "score": 4 + 5 + 6,
            "snippets": [
                {"line": 2, "text": "Straße STRASSE"},
                {"line": 3, "text": "数学 Straße"},
                {"line": 4, "text": "数学"},
                {"line": 5, "text": "STRASSE"},
            ],
        }])

    def test_miss_still_counts_path_binary_and_oversize_hits(self):
        (self.papers / "x.txt").write_bytes(b"no match\n" * 500)
        (self.papers / "x.pdf").write_bytes(b"x")
        (self.papers / "x.md").write_bytes(b"x" * 2_000_001)
        (self.papers / "unrelated.csv").write_bytes(b"absent")
        result = kb.cmd_search(self.root, ["x"])
        self.assertEqual(result["counts"]["past-papers"], 4)
        hits = [(m["path"], m["score"], m["snippets"]) for m in result["matches"]]
        self.assertEqual(hits, [("past-papers/x." + ext, 7, []) for ext in ("md", "pdf", "txt")])
        self.assertFalse(kb.cmd_search(self.root, ["nothing"])["matches"])

    def test_match_spanning_the_sample_boundary_and_intermixed_options(self):
        (self.papers / "data.md").write_bytes(("n\n" * 510 + "Straße").encode())
        output = StringIO()
        with patch("sys.argv", ["kb_lookup", "search", "--root", str(self.root), "STRASSE"]):
            with redirect_stdout(output):
                kb.main()
        match, = json.loads(output.getvalue())["matches"]
        self.assertEqual(match["snippets"], [{"line": 511, "text": "Straße"}])

    def test_direct_call_cannot_scan_an_unknown_bucket(self):
        with self.assertRaisesRegex(ValueError, "Unknown bucket"):
            kb.cmd_list(self.root, kind="../outside")

    def test_unset_optional_directory_in_catalog(self):
        (self.root / "catalog.json").write_bytes(b'{"tracks":{"science":{"past_papers_dir":null}}}')
        self.assertEqual(kb.cmd_status(self.root)["tracks"]["science"]["past_papers_count"], 0)

    def test_count_all_lines_but_limit_snippets_and_results(self):
        line = "alpha " * 40
        for name in ("02.md", "01.md"):
            (self.papers / name).write_bytes(((line + "\n") * 10).encode())
        matches = kb.cmd_search(self.root, ["alpha"], limit=1)["matches"]
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["score"], 13)
        self.assertEqual(matches[0]["path"], "past-papers/01.md")
        self.assertEqual(matches[0]["snippets"],
                         [{"line": n, "text": line[:160]} for n in range(1, 5)])

    def test_unreadable_file_keeps_path_match(self):
        (self.papers / "sample.md").write_bytes(b"sample")
        with patch.object(Path, "read_text", side_effect=OSError):
            match, = kb.cmd_search(self.root, ["sample"])["matches"]
        self.assertEqual(match["score"], 7)
        self.assertEqual(match["snippets"], [])

    def test_syllabus_must_stay_inside_the_explicit_root(self):
        (self.root.parent / "outside.md").write_bytes(b"synthetic")
        catalog = self.root / "catalog.json"
        catalog.write_bytes(json.dumps({"tracks": {"one": {"syllabus": "../outside.md"}}}).encode())
        with self.assertRaisesRegex(ValueError, "outside knowledge base"):
            kb.cmd_syllabus(self.root, "one")
        with self.assertRaisesRegex(ValueError, "outside knowledge base"):
            kb.cmd_status(self.root)

    def test_links_do_not_expand_the_search_root(self):
        outside = self.root.parent / "outside"
        outside.mkdir()
        (outside / "data.txt").write_bytes(b"spare")
        try:
            (self.papers / "alias").symlink_to(outside, target_is_directory=True)
            (self.papers / "link.txt").symlink_to(outside / "data.txt")
        except (OSError, NotImplementedError):
            self.skipTest("symbolic links unavailable")
        self.assertEqual(kb.cmd_list(self.root)["files"], [])


if __name__ == "__main__":
    unittest.main()
