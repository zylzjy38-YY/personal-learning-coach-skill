"""Regression tests for large state-file validation and assessment scans."""
import tempfile
import unittest
from pathlib import Path

from test_evidence_lookup import BASE, CID, make_tree, store


def write_tree(root, tree):
    for name, data in tree.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


class HistoryMemoryTests(unittest.TestCase):
    def test_large_bom_chinese_crosses_chunk_and_preserves_snapshot(self):
        boundary = store.TEXT_CHUNK_SIZE - 1
        raw = b"\xef\xbb\xbf" + b"x" * (boundary - 3) + ("中" * 90000).encode()
        self.assertGreater(len(raw), store.LARGE_TEXT_SIZE)
        tree = make_tree()
        tree[BASE + "history.md"] = raw
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve() / ".learning"
            write_tree(root, tree)
            snapshot = store.snapshot(root)
            self.assertEqual(store.read_tree(root), tree)
            self.assertEqual(snapshot["revision"], store.revision(tree))
            self.assertEqual(store.snapshot(root), snapshot)
            (root / BASE / "history.md").write_bytes(
                b"a" * (store.LARGE_TEXT_SIZE + 1) + b"\xe4\xb8")
            with self.assertRaises(UnicodeDecodeError):
                store.read_tree(root)

    def test_direct_validation_still_checks_bytes_without_assessments(self):
        for name in ("history.md", "notes.md"):
            for raw in (b"\xff", b"x" * store.LARGE_TEXT_SIZE + b"\xf0\x90"):
                with self.subTest(name=name, length=len(raw)):
                    tree = make_tree()
                    tree[BASE + name] = raw
                    with self.assertRaises(UnicodeDecodeError):
                        store.validate(tree)

    def test_missing_history_and_fullwidth_assessment_digits(self):
        tree = make_tree()
        del tree[BASE + "history.md"]
        with self.assertRaisesRegex(store.Invalid, "missing state file"):
            store.validate(tree)
        tree = make_tree()
        tree[BASE + "current.md"] = tree[BASE + "current.md"].replace(
            b"Next assessment number: 0001", b"Next assessment number: 0013")
        tree[BASE + "notes.md"] = f"记录 AS-{CID}-１２".encode()
        store.validate(tree)
        tree[BASE + "current.md"] = tree[BASE + "current.md"].replace(b"0013", b"0012")
        with self.assertRaisesRegex(store.Invalid, "assessment counter already used"):
            store.validate(tree)

    def test_large_history_scan_handles_chinese_invalid_prefixes_and_mixed_digits(self):
        line = (
            f"同行 AS-{CID}-0007 AS-{CID}-0０1２ AS-{CID}-AS-{CID}-0009 "
            f"AS-OTHER-9999 AS-{CID}_9999 AS-{CID}-中文 "
            f"连写 AS-{CID}-0006" + "中" * 200000 + "\n"
            f"AS-{CID}-0014"
        )
        raw = line.encode("utf-8")
        self.assertGreater(len(raw), store.LARGE_TEXT_SIZE)
        tree = make_tree()
        tree[BASE + "history.md"] = raw
        tree[BASE + "current.md"] = tree[BASE + "current.md"].replace(b"0001", b"0014")
        with self.assertRaisesRegex(store.Invalid, "assessment counter already used"):
            store.validate(tree)
        tree[BASE + "current.md"] = tree[BASE + "current.md"].replace(b"0014", b"0015")
        store.validate(tree)

    def test_cross_boundary_prefix_and_unicode_decimal_runs(self):
        prefix = f"AS-{CID}-".encode()
        digits = ("0" * 127 + "４𝟝٦").encode()
        # Exercise splits within both the ASCII prefix and multibyte digits.
        for offset in (1, len(prefix) - 1, len(prefix), len(prefix) + 128):
            with self.subTest(offset=offset):
                raw = prefix + b"1#" + b"#" * (store.TEXT_CHUNK_SIZE - offset - len(prefix) - 2)
                raw += prefix + digits
                raw += b"x" * store.TEXT_CHUNK_SIZE + prefix + b"2"
                self.assertEqual(list(store.assessment_numbers(raw, CID)), [1, 456, 2])

    def test_large_history_scan_crosses_chunk_boundary_and_handles_eof(self):
        prefix = ("AS-" + CID + "-").encode("ascii")
        payload = (
            prefix + "0０1２".encode()
            + ("中" * 180000).encode()
            + ("\nAS-" + CID + "-００２０").encode()
        )
        raw = b"#" * (store.TEXT_CHUNK_SIZE - len(prefix) - 2) + payload
        self.assertGreater(len(raw), store.LARGE_TEXT_SIZE)
        tree = make_tree()
        tree[BASE + "history.md"] = raw
        tree[BASE + "current.md"] = tree[BASE + "current.md"].replace(b"0001", b"0020")
        with self.assertRaisesRegex(store.Invalid, "assessment counter already used"):
            store.validate(tree)
        tree[BASE + "current.md"] = tree[BASE + "current.md"].replace(b"0020", b"0021")
        store.validate(tree)

    def test_overlapping_prefix_keeps_first_match_at_eof_and_chunk_boundary(self):
        for first, other in ((1, 2), (9, 1)):
            with self.subTest(first=first):
                cid = f"MATH-{first}-AS-MATH"
                overlap = f"AS-{cid}-{first}-AS-MATH-{other}".encode()
                tree = {key: raw.replace(CID.encode(), cid.encode()) for key, raw in make_tree().items()}
                tree[BASE + "history.md"] = overlap
                tree[BASE + "current.md"] = tree[BASE + "current.md"].replace(
                    b"Next assessment number: 0001", b"Next assessment number: 0002")
                if first == 1:
                    store.validate(tree)
                else:
                    with self.assertRaisesRegex(store.Invalid, "assessment counter already used"):
                        store.validate(tree)

                start = f"AS-{cid}-0 ".encode()
                padding = b" " * (store.TEXT_CHUNK_SIZE - len(start) - len(overlap))
                raw = start + padding + overlap + b"\n" + b"x" * store.TEXT_CHUNK_SIZE
                raw += f"AS-{cid}-３".encode()
                self.assertEqual(list(store.assessment_numbers(raw, cid)), [0, first, 3])

    def test_sparse_multiline_assessments_survive_chunk_split_and_bad_gap(self):
        prefix = f"AS-{CID}-"
        gap = "记录\n".encode() * (store.TEXT_CHUNK_SIZE // 2)
        raw = f"{prefix}０１\n".encode() + gap + f"中段 {prefix}１２\n".encode()
        raw += gap + f"末尾 {prefix}２３".encode()
        self.assertEqual(list(store.assessment_numbers(raw, CID)), [1, 12, 23])
        tree = make_tree()
        tree[BASE + "current.md"] = tree[BASE + "current.md"].replace(b"0001", b"0024")
        tree[BASE + "history.md"] = raw
        store.validate(tree)
        cut = len(gap) // 2
        tree[BASE + "history.md"] = raw[:cut] + b"\xff" + raw[cut:]
        with self.assertRaises(UnicodeDecodeError):
            store.validate(tree)


if __name__ == "__main__":
    unittest.main()
