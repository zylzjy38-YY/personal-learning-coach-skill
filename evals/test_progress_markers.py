"""Equivalence tests for the merge-marker fast path."""
import random
import re
import unittest

if __package__:
    from .test_evidence_lookup import BASE, make_tree, store
else:
    from test_evidence_lookup import BASE, make_tree, store


ORIGINAL = re.compile(rb"(?m)^(<<<<<<< |=======\r?$|>>>>>>> )")


class ProgressMarkerTests(unittest.TestCase):
    def test_boundary_cases_match_original_regex(self):
        for prefix in (b"", b"\n", b"x\r\n", b" ", b"\r", b"text"):
            for marker in (b"<<<<<<< ", b">>>>>>> ", b"=======", b"========",
                           b"<<<<<<<", b">>>>>>>", b"======", b" ======="):
                for ending in (b"", b"\n", b"\r", b"\r\n", b" ", b"other\n"):
                    raw = prefix + marker + ending
                    self.assertEqual(store.has_conflict_markers(raw), bool(ORIGINAL.search(raw)), raw)

    def test_random_multiline_documents_match_original_regex(self):
        rng = random.Random(20261227)
        line_pool = (
            b"", b"text", b"## Heading", b"  indented",
            b"<<<<<<< HEAD", b"<<<<<<< ", b"<<<<<<<", b"<<<<<<<< HEAD",
            b" <<<<<<< HEAD", b"x<<<<<<< HEAD",
            b">>>>>>> branch", b">>>>>>> ", b">>>>>>>", b">>>>>>>> branch",
            b" >>>>>>> branch", b"x>>>>>>> branch",
            b"=======", b"======= ", b"=======x", b"========",
            b" =======", b"=======\r", b"=======\rX",
        )
        endings = (b"", b"\n", b"\r\n", b"\r")
        seen_true = False
        seen_false = False
        for _ in range(300):
            lines = [rng.choice(line_pool) for _ in range(rng.randint(1, 8))]
            raw = b""
            for index, line in enumerate(lines):
                raw += line
                if index + 1 < len(lines):
                    raw += rng.choice((b"\n", b"\r\n", b"\r"))
                else:
                    raw += rng.choice(endings)
            expected = bool(ORIGINAL.search(raw))
            self.assertEqual(store.has_conflict_markers(raw), expected, msg=repr(raw))
            seen_true |= expected
            seen_false |= not expected
        self.assertTrue(seen_true)
        self.assertTrue(seen_false)

    def test_archive_exception_and_non_archive_rejection(self):
        for marker in (b"<<<<<<< HEAD\n", b">>>>>>> branch\n", b"=======\r\n", b"======="):
            tree = make_tree()
            tree[BASE + "archive/old.md"] = marker
            store.validate(tree)
            for name in (BASE + "history.md", BASE + "myarchive/old.md", "archive/old.md"):
                with self.assertRaisesRegex(store.Invalid, "unresolved merge markers: " + re.escape(name)):
                    store.validate({**tree, name: marker})


if __name__ == "__main__":
    unittest.main()
