"""Exercise top-k collection in cmd_search using synthetic files."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

if __package__:
    from .test_kb_scope import kb
else:
    from test_kb_scope import kb


class SearchTopKTests(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.root = Path(area.name).resolve()

    def write(self, relative_path, text="alpha\n"):
        path = self.root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_small_prefix_matches_full_ranking_even_in_reverse_order(self):
        for name in ("z.txt", "a.txt", "m.txt", "b.txt", "d.txt"):
            self.write(f"past-papers/{name}")
        self.write("syllabi/other.md", "alpha\nalpha\n")
        self.write("textbooks/miss.txt", "nothing\n")
        files = list(reversed(kb.scan_files(self.root)))
        with patch.object(kb, "search_files", return_value=files):
            full = kb.cmd_search(self.root, ["alpha"])
            for limit in (1, 2, 3, 4, 6, 20):
                with self.subTest(limit=limit):
                    result = kb.cmd_search(self.root, ["alpha"], limit=limit)
                    self.assertEqual(result, {**full, "matches": full["matches"][:limit]})
        self.assertEqual([match["path"] for match in full["matches"][:3]],
                         ["syllabi/other.md", "past-papers/a.txt", "past-papers/b.txt"])
        self.assertEqual(full["counts"]["textbooks"], 1)

    def test_zero_limit_counts_files_without_opening_contents(self):
        self.write("past-papers/hit.md")
        self.write("past-papers/miss.txt", "nothing\n")
        self.write("past-papers/asset.pdf")
        self.write("syllabi/other.md")
        with patch.object(Path, "read_text", side_effect=AssertionError):
            result = kb.cmd_search(self.root, ["alpha"], limit=0)
        self.assertEqual(result["matches"], [])
        self.assertEqual(result["counts"], {
            "syllabi": 1,
            "past-papers": 3,
            "textbooks": 0,
            "problem-banks": 0,
        })

    def test_negative_limit_preserves_sort_then_slice(self):
        self.write("past-papers/z.txt", "alpha\nalpha\n")
        self.write("past-papers/a.txt", "alpha\n")
        self.write("past-papers/m.txt", "alpha\nalpha\nalpha\n")
        result = kb.cmd_search(self.root, ["alpha"], limit=-1)
        self.assertEqual(
            [match["path"] for match in result["matches"]],
            ["past-papers/m.txt", "past-papers/z.txt"],
        )
        self.assertEqual(result["counts"]["past-papers"], 3)


if __name__ == "__main__":
    unittest.main()
