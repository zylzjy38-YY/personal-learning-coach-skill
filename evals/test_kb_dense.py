"""Check dense multi-token line scoring with synthetic input only."""
import importlib.util
import tempfile
import unittest
from pathlib import Path


SOURCE = Path(__file__).resolve().parents[1] / "tools/kb_lookup.py"
spec = importlib.util.spec_from_file_location("kb_lookup", SOURCE)
kb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kb)


class DenseSearchTests(unittest.TestCase):
    def test_multi_token_lines_keep_original_snippets_and_score(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        root = Path(area.name).resolve()
        papers = root / "past-papers"
        papers.mkdir()
        (papers / "notes.md").write_text(
            "APPLE pear\napple\npear APPLE\napple pear\napple\napple pear\n",
            encoding="utf-8",
        )
        match, = kb.cmd_search(root, ["APPLE，pear", "apple"])["matches"]
        self.assertEqual(match["score"], 16)
        self.assertEqual(match["matched_tokens"], ["apple", "pear"])
        self.assertEqual(match["snippets"], [
            {"line": 1, "text": "APPLE pear"},
            {"line": 2, "text": "apple"},
            {"line": 3, "text": "pear APPLE"},
            {"line": 4, "text": "apple pear"},
        ])


if __name__ == "__main__":
    unittest.main()
