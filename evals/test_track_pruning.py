"""Check which directories are opened in a scoped knowledge-base search."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_kb_scope import kb


class TrackPruningTests(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.root = Path(area.name).resolve() / "data"
        self.root.mkdir()

    def write(self, relative_path):
        path = self.root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("needle\n", encoding="utf-8")

    def search(self, track, kind=None):
        (self.root / "catalog.json").write_text(
            json.dumps({"tracks": {"t": track}}), encoding="utf-8"
        )
        with patch.object(os, "scandir", wraps=os.scandir) as scan:
            result = kb.cmd_search(self.root, ["needle"], track="t", kind=kind)
        visited = [Path(call.args[0]).relative_to(self.root).as_posix()
                   for call in scan.call_args_list]
        return [m["path"] for m in result["matches"]], visited

    def test_exact_syllabus_parent_nested_banks_and_directory_boundary(self):
        paths = ["past-papers/t/02.txt", "past-papers/t/sub/01.md",
                 "problem-banks/T/deep/03.csv", "syllabi/t/syllabus.md"]
        for name in paths + ["past-papers/t-extra/other.md", "textbooks/t/x.txt",
                             "problem-banks/T2/ignored.md", "syllabi/t/syllabus.md.txt",
                             "syllabi/t/other/x.md"]:
            self.write(name)
        track = {"syllabus": "syllabi/t/syllabus.md", "past_papers_dir": "past-papers/t",
                 "problem_banks_dir": "problem-banks\\T\\"}
        matches, visited = self.search(track)
        self.assertEqual(matches, paths)
        self.assertCountEqual(visited, [
            "syllabi", "syllabi/t", "past-papers", "past-papers/t", "past-papers/t/sub",
            "problem-banks", "problem-banks/T", "problem-banks/T/deep",
        ])
        self.assertEqual(self.search(track, "textbooks"), ([], []))
        self.assertEqual(self.search(track, "syllabi"), ([paths[-1]], ["syllabi", "syllabi/t"]))
        self.assertEqual(self.search({"syllabus": r"syllabi\t\syllabus.md"}),
                         ([paths[-1]], ["syllabi", "syllabi/t"]))
        self.assertEqual(self.search({"past_papers_dir": "past-papers/T"}), ([], ["past-papers"]))

    def test_no_paths_still_searches_whole_directory_names(self):
        self.write("past-papers/T/a.md")
        self.write("textbooks/sub/t/b.md")
        self.write("textbooks/not-t/c.md")
        paths, visited = self.search({"syllabus": "", "past_papers_dir": None})
        self.assertEqual(paths, ["past-papers/T/a.md", "textbooks/sub/t/b.md"])
        self.assertIn("textbooks/not-t", visited)

    def test_catalog_values_never_become_traversal_roots(self):
        self.write("problem-banks/t/a.md")
        self.write("past-papers/t/a.md")
        (self.root.parent / "outside.md").write_text("needle\n", encoding="utf-8")
        matches, visited = self.search({
            "syllabus": "../outside.md", "past_papers_dir": "/outside",
            "problem_banks_dir": "problem-banks/t/../../../outside",
        })
        self.assertEqual(matches, [])
        self.assertCountEqual(visited, ["problem-banks", "problem-banks/t"])

    def test_selected_directory_link_is_not_followed(self):
        self.write("textbooks/other/file.md")
        link = self.root / "past-papers" / "alias"
        link.parent.mkdir()
        try:
            link.symlink_to(self.root / "textbooks/other", target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(str(exc))
        self.assertEqual(self.search({"past_papers_dir": "past-papers/alias"}),
                         ([], ["past-papers"]))


if __name__ == "__main__":
    unittest.main()
