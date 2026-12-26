"""Offline traversal tests for progress_store.read_tree."""
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest import mock


TOOLS = Path(__file__).resolve().parents[1] / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import progress_store


class ProgressWalkTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.root = self.base / ".learning"
        self.root.mkdir()

    def write(self, relative, data):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, str):
            data = data.encode("utf-8")
        path.write_bytes(data)
        return path

    def make_symlink(self, target, link, *, directory=False):
        try:
            os.symlink(target, link, target_is_directory=directory)
        except (NotImplementedError, OSError) as exc:
            self.skipTest("symlink creation unavailable: " + str(exc))
        self.addCleanup(lambda: link.unlink(missing_ok=True))

    def test_nested_regular_files_and_utf8_bytes(self):
        index = b"\xef\xbb\xbf# Index\n"
        self.write("index.md", index)
        self.write("mathematics/topic one/current.md", "当前进度\n")
        self.write("mathematics/topic one/chapters.json", '{"ok": true}')

        tree = progress_store.read_tree(self.root)

        self.assertEqual(set(tree), {
            "index.md",
            "mathematics/topic one/current.md",
            "mathematics/topic one/chapters.json",
        })
        self.assertEqual(tree["index.md"], index)
        self.assertEqual(tree["mathematics/topic one/current.md"], "当前进度\n".encode("utf-8"))
        self.assertEqual(tree["mathematics/topic one/chapters.json"], b'{"ok": true}')

    def test_repeated_reads_detect_changed_content(self):
        self.write("index.md", b"# Index\n")
        changed = self.write("changed.md", b"one")
        original = changed.stat()
        self.assertEqual(progress_store.read_tree(self.root)["changed.md"], b"one")

        changed.write_bytes(b"two")
        os.utime(changed, ns=(original.st_atime_ns, original.st_mtime_ns))

        self.assertEqual(progress_store.read_tree(self.root)["changed.md"], b"two")

    def test_missing_index_and_missing_root_are_rejected(self):
        self.write("mathematics/current.md", "state")
        with self.assertRaisesRegex(progress_store.Invalid, "missing index.md"):
            progress_store.read_tree(self.root)
        with self.assertRaisesRegex(progress_store.Invalid, "missing checkpoint root"):
            progress_store.read_tree(self.base / "missing")

    def test_non_target_files_and_suffix_named_directories(self):
        self.write("index.md", b"# Index\n")
        self.write("ignored.txt", b"\xff\xfe")
        self.write("IGNORED.MD", b"\xff\xfe")
        self.write("folder.md/nested.json", b"{}")
        self.write("folder.json/deep/value.md", b"ok")

        tree = progress_store.read_tree(self.root)

        self.assertEqual(set(tree), {
            "index.md",
            "folder.md/nested.json",
            "folder.json/deep/value.md",
        })

    def test_non_regular_non_directory_entry_is_rejected(self):
        self.write("index.md", b"# Index\n")

        class FakeEntry:
            name = "pipe.md"
            path = str(self.root / "pipe.md")

            def stat(self, *, follow_symlinks=True):
                if follow_symlinks:
                    raise AssertionError("traversal followed a link")
                return os.stat_result((stat.S_IFIFO | 0o600, 0, 0, 1, 0, 0, 0, 0, 0, 0))

        class FakeScandir:
            def __enter__(self):
                return iter([FakeEntry()])

            def __exit__(self, *_):
                return False

        with mock.patch.object(progress_store.os, "scandir", return_value=FakeScandir()):
            with self.assertRaisesRegex(progress_store.Invalid, "unsupported checkpoint entry"):
                progress_store.read_tree(self.root)

    def test_invalid_utf8_is_not_suppressed(self):
        self.write("index.md", b"# Index\n")
        self.write("bad.json", b"\xff\xfe")
        with self.assertRaises(UnicodeDecodeError):
            progress_store.read_tree(self.root)

    def test_only_regular_state_files_are_read(self):
        self.write("index.md", b"# Index\n")
        target = self.write("outside.txt", b"secret")
        self.make_symlink(target, self.root / "linked.txt")
        self.assertEqual(set(progress_store.read_tree(self.root)), {"index.md"})
        self.make_symlink(target, self.root / "linked.md")
        with self.assertRaisesRegex(progress_store.Invalid, "linked checkpoint path"):
            progress_store.read_tree(self.root)
        (self.root / "linked.md").unlink()

        outside = self.base / "outside"
        outside.mkdir()
        (outside / "secret.md").write_bytes(b"secret")
        self.make_symlink(outside, self.root / "linked-dir", directory=True)
        self.assertEqual(set(progress_store.read_tree(self.root)), {"index.md"})

        real_root = self.base / "real-root"
        real_root.mkdir()
        (real_root / "index.md").write_bytes(b"# Index\n")
        root_link = self.base / "root-link"
        self.make_symlink(real_root, root_link, directory=True)
        with self.assertRaisesRegex(progress_store.Invalid, "linked checkpoint path"):
            progress_store.read_tree(root_link)

    @unittest.skipUnless(os.name == "nt", "Windows junction behavior")
    def test_windows_junctions_are_rejected_for_entries_and_root(self):
        try:
            import _winapi
        except (ImportError, AttributeError) as exc:
            self.skipTest(str(exc))
        self.write("index.md", b"# Index\n")

        outside = self.base / "junction-target"
        outside.mkdir()
        (outside / "secret.md").write_bytes(b"secret")
        entry_junction = self.root / "linked-junction"
        try:
            _winapi.CreateJunction(str(outside), str(entry_junction))
        except OSError as exc:
            self.skipTest("junction creation unavailable: " + str(exc))
        self.addCleanup(lambda: os.unlink(entry_junction)
                        if os.path.lexists(entry_junction) else None)
        with self.assertRaisesRegex(progress_store.Invalid, "linked checkpoint path"):
            progress_store.read_tree(self.root)

        root_target = self.base / "junction-root-target"
        root_target.mkdir()
        (root_target / "index.md").write_bytes(b"# Index\n")
        root_junction = self.base / "junction-root"
        _winapi.CreateJunction(str(root_target), str(root_junction))
        self.addCleanup(lambda: os.unlink(root_junction)
                        if os.path.lexists(root_junction) else None)
        with self.assertRaisesRegex(progress_store.Invalid, "linked checkpoint path"):
            progress_store.read_tree(root_junction)


if __name__ == "__main__":
    unittest.main()
