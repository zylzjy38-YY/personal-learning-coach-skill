"""Offline boundary checks for the package inventory walk."""
import os
import tempfile
import unittest
from pathlib import Path

if __package__:
    from .check_skill_package import inventory
else:
    from check_skill_package import inventory


class InventoryTests(unittest.TestCase):
    def make_tree(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return Path(tmp.name)

    def test_missing_root_and_regular_file_root_are_empty(self):
        root = self.make_tree()
        plain = root / "plain.txt"
        plain.write_bytes(b"x")
        self.assertEqual(inventory(root / "missing"), {})
        self.assertEqual(inventory(plain), {})

    def test_nested_files_use_posix_names_and_ignore_directories(self):
        root = self.make_tree()
        (root / "a" / "b").mkdir(parents=True)
        (root / "empty").mkdir()
        leaf = root / "a" / "b" / "file.txt"
        leaf.write_bytes(b"x")
        self.assertEqual(inventory(root), {"a/b/file.txt": leaf})

    def test_symlinks_include_file_targets_without_following_directories(self):
        root = self.make_tree()
        outside = self.make_tree()
        target_file = root / "target.txt"
        target_file.write_bytes(b"x")
        (outside / "secret.txt").write_bytes(b"y")
        try:
            os.symlink(target_file, root / "file-link")
            os.symlink(outside, root / "dir-link")
        except OSError as error:
            self.skipTest(f"symlinks unavailable: {error}")
        self.assertEqual(inventory(root), {"file-link": root / "file-link", "target.txt": target_file})


if __name__ == "__main__":
    unittest.main()
