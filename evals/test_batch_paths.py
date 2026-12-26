"""Path-only batch hits, duplicate groups, and negative limits."""
import tempfile
import unittest
from pathlib import Path

from test_kb_batch import kb


class BatchPathTests(unittest.TestCase):
    def test_no_body_groups_keep_path_hits_and_negative_limit_order(self):
        with tempfile.TemporaryDirectory() as area:
            root = Path(area).resolve()
            papers = root / "past-papers"
            papers.mkdir()
            (papers / "Straße.pdf").write_bytes(b"x")
            (papers / "empty.txt").write_bytes(b"")
            with (papers / "large.txt").open("wb") as stream:
                stream.write(b"strasse sse\n")
                stream.truncate(2_000_001)
            (papers / "Z.pdf").write_bytes(b"x")
            (papers / "a.pdf").write_bytes(b"x")

            got = kb.cmd_search_batch(root, ["strasse sse", "strasse sse", "past papers"])
            self.assertEqual(got[0], got[1])
            match, = got[0]["matches"]
            self.assertEqual((match["path"], match["matched_tokens"], match["score"], match["snippets"]),
                             ("past-papers/Straße.pdf", ["sse", "strasse"], 7 * 2, []))
            hits = got[2]["matches"]
            expected = ["past-papers/Straße.pdf", "past-papers/Z.pdf", "past-papers/a.pdf",
                        "past-papers/empty.txt", "past-papers/large.txt"]
            self.assertEqual([item["path"] for item in hits], expected)
            self.assertTrue(all(item["score"] == 14 and item["snippets"] == [] for item in hits))
            limited = kb.cmd_search_batch(root, ["past papers", "strasse"], limit=-2)[0]["matches"]
            self.assertEqual([item["path"] for item in limited], expected[:3])


if __name__ == "__main__":
    unittest.main()
