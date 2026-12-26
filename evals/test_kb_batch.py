"""Batch search parity, read-count, and CLI validation tests."""
import importlib.util
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / "tools/kb_lookup.py"
spec = importlib.util.spec_from_file_location("kb_lookup", SOURCE)
kb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kb)


class BatchSearchTests(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.root = Path(area.name).resolve() / "data"
        papers = self.root / "past-papers"
        papers.mkdir(parents=True)
        (papers / "中文.md").write_bytes(
            b"\xef\xbb\xbfalpha beta\r\n\xe6\x95\xb0\xe5\xad\xa6 alpha\r\nStra\xc3\x9fe\r\n"
        )
        (papers / "hit.txt").write_bytes(b"alpha\r\n")
        (papers / "asset.pdf").write_bytes(b"alpha")

    def test_groups_match_single_search_across_limits(self):
        groups = ["alpha beta", "数学", "Straße", "ALPHA BETA", "数学", "alpha"]
        for limit in (2, 0, -1):
            got = kb.cmd_search_batch(self.root, groups, limit=limit)
            expected = [kb.cmd_search(self.root, [query], limit=limit) for query in groups]
            self.assertEqual(got, expected)
        self.assertEqual(got[1], got[4])
        self.assertEqual([result["queries"] for result in got],
                         [["alpha", "beta"], ["数学"], ["strasse"],
                          ["alpha", "beta"], ["数学"], ["alpha"]])
        self.assertEqual([(match["path"], match["score"]) for match in got[-1]["matches"]],
                         [("past-papers/中文.md", 5)])

    def test_batch_scans_once_and_reads_each_text_file_once(self):
        original_read = Path.read_text
        reads = []

        def wrapped_read(path, *args, **kwargs):
            reads.append(path)
            return original_read(path, *args, **kwargs)

        groups = ["alpha", "alpha", "数学"]
        counts = {"syllabi": 0, "past-papers": 3, "textbooks": 0, "problem-banks": 0}
        with patch.object(kb, "scan_files", wraps=kb.scan_files) as scan, patch.object(
                Path, "read_text", wrapped_read):
            full = kb.cmd_search_batch(self.root, groups)
            scan.assert_called_once_with(self.root)
            self.assertCountEqual(reads, [self.root / "past-papers/hit.txt", self.root / "past-papers/中文.md"])
            self.assertEqual([result["counts"] for result in full], [counts] * 3)
            scan.reset_mock()
            reads.clear()
            zero = kb.cmd_search_batch(self.root, groups, limit=0)
            scan.assert_called_once_with(self.root)
            self.assertEqual(reads, [])
        self.assertEqual([result["queries"] for result in zero], [[term] for term in groups])
        for result in zero:
            self.assertEqual(result["counts"], counts)
            self.assertEqual(result["matches"], [])

    def test_empty_query_is_rejected_before_scan(self):
        for queries in ([], ["alpha", " ， "]):
            with patch.object(kb, "scan_files", side_effect=AssertionError), self.assertRaisesRegex(ValueError, "Empty search query"):
                kb.cmd_search_batch(self.root, queries)

    def test_batch_trim_retains_leading_tied_pdfs_before_later_high_score(self):
        # Exercise trimming at 65 hits, with the best match arriving after the cut.
        names = [f"alpha-{index:02d}.pdf" for index in reversed(range(65))] + ["alpha-beta.pdf"]
        files = [{"bucket": "past-papers", "path": f"past-papers/{name}", "ext": ".pdf",
                  "abs_path": str(self.root / "past-papers" / name), "size": 4} for name in names]
        got = kb.search_groups(self.root, files, kb.bucket_counts(files), [["alpha"], ["alpha", "beta"]], 2)
        self.assertEqual(
            [[(match["path"], match["score"]) for match in result["matches"]] for result in got],
            [
                [("past-papers/alpha-00.pdf", 7), ("past-papers/alpha-01.pdf", 7)],
                [("past-papers/alpha-beta.pdf", 14), ("past-papers/alpha-00.pdf", 7)],
            ],
        )

    def test_cli_json_array_and_explicit_filter_rejection(self):
        output = StringIO()
        with patch("sys.argv", ["kb_lookup", "search-batch", "--root", str(self.root),
                                "alpha beta", "数学", "数学"]), redirect_stdout(output):
            kb.main()
        self.assertEqual(json.loads(output.getvalue()),
                         kb.cmd_search_batch(self.root, ["alpha beta", "数学", "数学"]))
        for flag, value in (("--track", "science"), ("--kind", "past-papers")):
            error = StringIO()
            argv = ["kb_lookup", "search-batch", "--root", str(self.root),
                    flag, value, "alpha"]
            with patch("sys.argv", argv), redirect_stderr(error):
                with self.assertRaises(SystemExit) as caught:
                    kb.main()
            self.assertEqual(caught.exception.code, 1)
            self.assertIn(flag, error.getvalue())
            self.assertIn("not supported", error.getvalue())


if __name__ == "__main__":
    unittest.main()
