"""Shared-token dense batch scanning, parity, and fast-path tests."""
import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[1] / "tools/kb_lookup.py"
spec = importlib.util.spec_from_file_location("kb_lookup", SOURCE)
kb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kb)


class SharedTermsTests(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.root = Path(area.name).resolve() / "data"
        self.papers = self.root / "past-papers"
        self.papers.mkdir(parents=True)

    def test_dense_shared_tokens_scan_once_and_match_single_searches(self):
        lines = [f"line {n:02d} alpha beta shared" for n in range(40)]
        lines[3] = "ALPHA only"
        lines[7] = "beta only"
        (self.papers / "alpha-notes.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        groups = ["alpha beta", "alpha gamma", "beta delta", "ALPHA，BETA"]
        expected = [kb.cmd_search(self.root, [query]) for query in groups]

        original_stats = kb.dense_shared_stats
        stat_calls = []

        def wrapped_stats(*args, **kwargs):
            stat_calls.append(args[0])
            return original_stats(*args, **kwargs)

        with patch.object(kb, "dense_shared_stats", wrapped_stats), patch.object(
            kb, "matching_lines", side_effect=AssertionError("dense fallback used")
        ):
            got = kb.cmd_search_batch(self.root, groups)

        self.assertEqual(got, expected)
        self.assertEqual(len(stat_calls), 1)
        alpha_beta = got[0]["matches"][0]
        self.assertEqual(alpha_beta["score"], 4 + 39 + 39 + 6)
        self.assertEqual(alpha_beta["matched_tokens"], ["alpha", "beta"])
        self.assertEqual([s["line"] for s in alpha_beta["snippets"]], [1, 2, 3, 4])
        self.assertEqual(got[0], got[3])

    def test_sparse_no_hit_and_single_group_use_original_fast_path(self):
        (self.papers / "sample.md").write_text(
            "rare alpha\n" + "filler\n" * 30 + "rare beta\n", encoding="utf-8"
        )
        cases = [
            ["alpha beta"],
            ["alpha beta", "alpha beta"],
            ["alpha beta", "gamma delta"],
            ["rare alpha", "rare beta"],
            ["missing alpha", "missing beta"],
        ]
        original_score = kb.score_document
        for groups in cases:
            scored = []

            def wrapped_score(*args, **kwargs):
                scored.append(args[1])
                return original_score(*args, **kwargs)

            with patch.object(kb, "score_document", wrapped_score), patch.object(
                kb, "score_shared_document", side_effect=AssertionError("shared path used")
            ):
                kb.cmd_search_batch(self.root, groups)
            self.assertEqual(len(scored), len(set(tuple(kb.tokenize_queries([q])) for q in groups)))

        class NoSplit(str):
            def splitlines(self):
                raise AssertionError("sparse/no-hit helper scanned lines")

        self.assertIsNone(
            kb.dense_shared_stats(
                NoSplit("rare alpha\n" * 20), ("rare", "alpha"), "rare alpha", "rare alpha", {"rare"}
            )
        )
        self.assertIsNone(
            kb.dense_shared_stats(
                NoSplit("filler\n" * 20), ("missing", "alpha"), "filler", "filler", {"missing"}
            )
        )

    def test_cross_line_casefold_and_different_separators(self):
        pieces = ["Straße alpha beta", "cross", "line alpha beta",
                  "STRASSE alpha gamma", "alpha beta", "alpha"]
        separators = ["\r\n", "\u2028", "\r", "\x85"]
        text = ""
        for index in range(40):
            text += pieces[index % len(pieces)] + separators[index % len(separators)]
        (self.papers / "fold.txt").write_text(text, encoding="utf-8")
        groups = ["STRASSE alpha", "strasse beta", "crossline alpha", "alpha beta"]
        got = kb.cmd_search_batch(self.root, groups)
        expected = [kb.cmd_search(self.root, [query]) for query in groups]
        self.assertEqual(got, expected)
        first = got[0]["matches"][0]
        self.assertIn("strasse", first["matched_tokens"])
        self.assertEqual(first["snippets"][0], {"line": 1, "text": "Straße alpha beta"})
        self.assertEqual(got[2]["matches"][0]["matched_tokens"], ["alpha"])

    def test_disjoint_prefix_hits_share_one_line_scan(self):
        groups = ["harbor lantern", "quartz meadow", "velvet canyon", "willow thicket"]
        block = "\n".join(groups)
        text = block + "\n" + "filler\n" * 200 + block + "\nStraße"
        (self.papers / "prefix.txt").write_text(text, encoding="utf-8")

        class CountingText(str):
            splits = 0

            def splitlines(self):
                self.splits += 1
                return super().splitlines()

            def casefold(self):
                raise AssertionError("unexpected whole-document casefold")

        partial = ["harbor STRASSE", "missing quartz", "velvet prefix", "willow absent"]
        for queries in (groups, partial):
            with self.subTest(queries=queries):
                expected = [kb.cmd_search(self.root, [query]) for query in queries]
                counted = CountingText(text)
                with patch.object(kb, "document_text", return_value=counted):
                    got = kb.cmd_search_batch(self.root, queries)
                self.assertEqual(got, expected)
                self.assertEqual(counted.splits, 1)

    def test_shared_counts_dedupe_snippets_and_truncate_at_four(self):
        (self.papers / "topic.txt").write_text(
            "\n".join([
                "alpha " * 35,
                "beta",
                "alpha beta",
                "gamma",
                "ALPHA GAMMA",
                "beta gamma",
                "alpha",
                "beta",
            ]) + "\n",
            encoding="utf-8",
        )
        groups = ["alpha beta", "alpha gamma", "ALPHA，BETA"]
        got = kb.cmd_search_batch(self.root, groups)
        left, right, duplicate = (item["matches"][0] for item in got)
        self.assertEqual(left["score"], 14)
        self.assertEqual(right["score"], 13)
        self.assertEqual(left, duplicate)
        self.assertEqual([s["line"] for s in left["snippets"]], [1, 2, 3, 5])
        self.assertEqual([s["line"] for s in right["snippets"]], [1, 3, 4, 5])
        self.assertEqual(len(left["snippets"]), 4)
        self.assertEqual(len(right["snippets"]), 4)

    def test_tied_scores_sort_by_path_and_limit_is_preserved(self):
        content = "\n".join(f"alpha beta shared {n}" for n in range(35)) + "\n"
        for name in ("z.md", "a.md", "m.md"):
            (self.papers / name).write_text(content, encoding="utf-8")
        groups = ["alpha beta", "alpha gamma"]
        full = kb.cmd_search_batch(self.root, groups, limit=20)
        limited = kb.cmd_search_batch(self.root, groups, limit=1)
        self.assertEqual(
            [m["path"] for m in full[0]["matches"]],
            ["past-papers/a.md", "past-papers/m.md", "past-papers/z.md"],
        )
        self.assertEqual(full[0]["matches"][0], limited[0]["matches"][0])
        self.assertEqual(len(limited[0]["matches"]), 1)
        self.assertEqual(
            [m["path"] for m in full[1]["matches"]],
            ["past-papers/a.md", "past-papers/m.md", "past-papers/z.md"],
        )


if __name__ == "__main__":
    unittest.main()
