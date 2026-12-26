"""Behavioral status tests: isolated synthetic knowledge bases, no user-config reads."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / "tools/kb_lookup.py"
spec = importlib.util.spec_from_file_location("kb_lookup", SOURCE)
lookup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lookup)


class KbStatusTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "kb"
        self.root.mkdir()

    def test_directory_counts_match_literal_prefix_rules(self):
        for name in (
            "past-papers/t1/note.md", "past-papers/t1/README.md",
            "past-papers/t1/nested/exam.txt", "past-papers/t10/exam.md",
            "past-papers/MixedCase/专题/练习.md", "textbooks/t1/book.md",
            "syllabi/outline.md",
        ):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"content")

        directories = [
            "", None, "/", "///", ".", "past-papers", "past-papers/",
            "past-papers/t", "past-papers/t1", "past-papers/t1///",
            "past-papers/t10", "past-papers/t1/nested", "past-papers/t1/note.md",
            "past-papers/MixedCase/专题", "past-papers/mixedcase/专题",
            "./past-papers/t1", "past-papers//t1", "past-papers\\t1",
            "textbooks/t1", "past-papers/t1", "syllabi",
        ]
        tracks = {str(i): {"past_papers_dir": path} for i, path in enumerate(directories)}
        tracks["extra"] = {"syllabus": "syllabi/outline.md", "subjects": ["Sample"]}
        catalog = {"tracks": tracks, "preferred_sources": {"topic": "sample"}}
        (self.root / "catalog.json").write_text(json.dumps(catalog), encoding="utf-8")

        result = lookup.cmd_status(self.root)
        files = lookup.scan_files(self.root)
        self.assertEqual(list(result["tracks"]), list(tracks))
        self.assertEqual(result["counts"], lookup.bucket_counts(files))
        self.assertEqual(result["preferred_sources"], catalog["preferred_sources"])
        self.assertTrue(result["tracks"]["extra"]["syllabus_exists"])
        self.assertEqual(result["tracks"]["extra"]["subjects"], ["Sample"])
        for tid, info in tracks.items():
            directory = info.get("past_papers_dir", "")
            expected = sum(1 for item in files
                           if directory and item["path"].startswith(directory.rstrip("/") + "/"))
            self.assertEqual(result["tracks"][tid]["past_papers_count"], expected, directory)
            self.assertEqual(result["tracks"][tid]["past_papers_dir"], directory)

    def test_thousand_categories_two_thousand_files(self):
        tracks = {str(i): {"past_papers_dir": f"past-papers/t{i}"} for i in range(1000)}
        files = [{"bucket": "past-papers", "path": f"past-papers/t{i % 1000}/{i}.md"}
                 for i in range(2000)]
        with patch.object(lookup, "scan_files", return_value=files), \
                patch.object(lookup, "load_catalog", return_value={"tracks": tracks}):
            result = lookup.cmd_status(self.root)
        self.assertEqual(list(result["tracks"]), list(tracks))
        self.assertEqual({info["past_papers_count"] for info in result["tracks"].values()}, {2})
        self.assertEqual(result["counts"]["past-papers"], 2000)


if __name__ == "__main__":
    unittest.main()
