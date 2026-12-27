"""Check sparse ASCII search keeps the original lookup semantics."""
import importlib.util
import tempfile
import unittest
from pathlib import Path


SOURCE = Path(__file__).resolve().parents[1] / "tools/kb_lookup.py"
spec = importlib.util.spec_from_file_location("kb_lookup", SOURCE)
kb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kb)


class SparseSearchTests(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.root = Path(area.name).resolve() / "data"
        self.papers = self.root / "past-papers"
        self.papers.mkdir(parents=True)

    def test_sparse_ascii_dedups_lines_and_keeps_line_numbers(self):
        content = "filler\n" * 200 + "Rare RARE rare\n" + "\n\n" + "RARE\n"
        (self.papers / "sparse.md").write_text(content, encoding="utf-8")
        match, = kb.cmd_search(self.root, ["RARE"])["matches"]
        self.assertEqual(match["score"], 5)
        self.assertEqual(match["matched_tokens"], ["rare"])
        self.assertEqual(match["snippets"], [
            {"line": 201, "text": "Rare RARE rare"},
            {"line": 204, "text": "RARE"},
        ])

    def test_sparse_terms_emit_each_matching_line_once_in_document_order(self):
        text = "filler\n" * 300 + "Pear pear\nRare PEAR\n\nRARE"
        self.assertEqual(list(kb.matching_lines(text, ["rare", "ear", "pear"])), [
            (301, "Pear pear"), (302, "Rare PEAR"), (304, "RARE"),
        ])

    def test_path_only_hit_and_multi_token_fallback(self):
        (self.papers / "Rare-topic.md").write_text("other\n", encoding="utf-8")
        (self.papers / "two.md").write_text(
            "filler\n" * 200 + "RARE pear\n", encoding="utf-8"
        )
        matches = kb.cmd_search(self.root, ["RARE", "pear"])["matches"]
        self.assertEqual([
            (m["path"], m["score"], m["matched_tokens"], m["snippets"])
            for m in matches
        ], [
            ("past-papers/two.md", 8, ["pear", "rare"],
             [{"line": 201, "text": "RARE pear"}]),
            ("past-papers/Rare-topic.md", 7, ["rare"], []),
        ])

    def test_dense_ascii_fills_fallback_to_splitlines(self):
        dense_line = "rare " * 40
        (self.papers / "dense.md").write_text(
            "filler\n" * 200 + dense_line + "\nrare\n", encoding="utf-8"
        )
        match, = kb.cmd_search(self.root, ["rare"])["matches"]
        self.assertEqual(match["score"], 5)
        self.assertEqual(match["snippets"], [
            {"line": 201, "text": dense_line.strip()[:160]},
            {"line": 202, "text": "rare"},
        ])

    def test_unicode_separators_keep_splitlines_numbering(self):
        (self.papers / "split.md").write_text(
            "filler\n" * 300 + "before\u2028rare\u2029rare\x85rare\n", encoding="utf-8"
        )
        match, = kb.cmd_search(self.root, ["rare"])["matches"]
        self.assertEqual(match["score"], 6)
        self.assertEqual(match["snippets"], [
            {"line": 302, "text": "rare"},
            {"line": 303, "text": "rare"},
            {"line": 304, "text": "rare"},
        ])

    def test_ascii_control_separators_keep_splitlines_numbering(self):
        (self.papers / "controls.md").write_text(
            "before\vRare\frare\x1cRARE\x1drare\x1erare\n", encoding="utf-8"
        )
        match, = kb.cmd_search(self.root, ["rare"])["matches"]
        self.assertEqual(match["score"], 8)
        self.assertEqual(match["snippets"], [
            {"line": 2, "text": "Rare"},
            {"line": 3, "text": "rare"},
            {"line": 4, "text": "RARE"},
            {"line": 5, "text": "rare"},
        ])

    def test_non_ascii_casefold_keeps_expanding_match(self):
        (self.papers / "fold.txt").write_text(
            "Straße\nSTRASSE\n", encoding="utf-8"
        )
        match, = kb.cmd_search(self.root, ["STRASSE"])["matches"]
        self.assertEqual(match["score"], 5)
        self.assertEqual(match["snippets"], [
            {"line": 1, "text": "Straße"},
            {"line": 2, "text": "STRASSE"},
        ])


if __name__ == "__main__":
    unittest.main()
