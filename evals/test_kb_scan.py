"""Check the lookup scanner with synthetic files only."""
import importlib.util
import os
from pathlib import Path
import stat
import tempfile
from types import SimpleNamespace
import unittest

SOURCE = Path(__file__).resolve().parents[1] / "tools/kb_lookup.py"
spec = importlib.util.spec_from_file_location("kb_lookup", SOURCE)
kb_lookup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kb_lookup)


class KbScanTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)

    def write(self, relative, data=b"x", root=None):
        path = (root or self.root) / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def test_filters_sizes_and_path_order(self):
        contents = {
            "syllabi/README.md": b"syllabus",
            "syllabi/notes.TXT": b"abc",
            "syllabi/ignored.bin": b"ignored",
            "past-papers/beta.json": b"{}",
            "past-papers/Alpha.yaml": b"x",
            "past-papers/sub/Gamma.csv": b"123",
            "past-papers/README.md": b"hidden",
            "past-papers/readme.MD": b"hidden",
            "past-papers/sub/README.md": b"hidden",
            "past-papers/ignore.py": b"hidden",
            "past-papers/noext": b"hidden",
            "textbooks/diagram.JPEG": b"12345",
            "textbooks/ignored.bin": b"hidden",
            "problem-banks/a.yml": b"12",
            "problem-banks/b.docx": b"123456",
            "problem-banks/c.webp": b"123",
            "problem-banks/d.jpeg": b"1",
            "problem-banks/e.jpg": b"12",
            "problem-banks/f.png": b"123",
            "problem-banks/g.pdf": b"1234",
            "outside-bucket/visible.md": b"outside",
        }
        for relative, data in contents.items():
            self.write(relative, data)

        included = {
            "syllabi": ["syllabi/README.md", "syllabi/notes.TXT"],
            "past-papers": [
                "past-papers/Alpha.yaml",
                "past-papers/beta.json",
                "past-papers/sub/Gamma.csv",
            ],
            "textbooks": ["textbooks/diagram.JPEG"],
            "problem-banks": [
                "problem-banks/a.yml",
                "problem-banks/b.docx",
                "problem-banks/c.webp",
                "problem-banks/d.jpeg",
                "problem-banks/e.jpg",
                "problem-banks/f.png",
                "problem-banks/g.pdf",
            ],
        }
        expected = []
        for bucket, paths in included.items():
            for relative in sorted(self.root / path for path in paths):
                rel = relative.relative_to(self.root).as_posix()
                expected.append({
                    "bucket": bucket,
                    "path": rel,
                    "abs_path": str(relative),
                    "ext": relative.suffix.lower(),
                    "size": len(contents[rel]),
                })

        self.assertEqual(kb_lookup.scan_files(self.root), expected)
        self.assertEqual(kb_lookup.scan_files(self.root, kind="textbooks"), expected[5:6])

    def test_identifies_windows_reparse_points_before_descending(self):
        attrs = SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
        self.assertTrue(kb_lookup.linked(attrs))

    @unittest.skipUnless(hasattr(os, "mkfifo"), "FIFO test requires a POSIX filesystem")
    def test_ignores_special_files_without_opening_them(self):
        self.write("syllabi/real.md")
        os.mkfifo(self.root / "syllabi/pipe.md")
        self.assertEqual([item["path"] for item in kb_lookup.scan_files(self.root)], ["syllabi/real.md"])


if __name__ == "__main__":
    unittest.main()
