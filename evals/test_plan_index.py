"""Behavioral tests for per-call plan evidence indexing."""
import unittest
from unittest.mock import patch

from test_evidence_lookup import BASE, CID, POINTER, entry, make_tree, store


SHARD1 = "evidence/0001-0100.md"
SHARD2 = "evidence/0101-0200.md"
SHARD3 = "evidence/0201-0300.md"


def record_scans(calls):
    original = store.EvidenceIndex.scan

    def scan(index, name):
        calls.append(name)
        return original(index, name)

    return patch.object(store.EvidenceIndex, "scan", scan)


class PlanIndexTests(unittest.TestCase):
    def test_alternating_references_scan_each_target_once(self):
        shards = {
            SHARD1: entry("EV-MATH-EV-0001", "active") + entry("EV-MATH-EV-0002", "active"),
            SHARD2: entry("EV-MATH-EV-0101", "resolved"),
        }
        refs = [
            POINTER + "EV-MATH-EV-0001",
            SHARD2 + "#EV-MATH-EV-0101",
            POINTER + "EV-MATH-EV-0002",
            SHARD2 + "#EV-MATH-EV-0101",
            POINTER + "EV-MATH-EV-0001",
        ]
        tree = make_tree({"status": "passed", "evidence": refs}, shards)
        calls = []
        with record_scans(calls):
            result = store.validate_plan(tree, BASE, CID)
        self.assertEqual(result["chapters"][0]["stages"]["1"]["evidence"], refs)
        self.assertEqual(calls, [BASE + SHARD1, BASE + SHARD2])

    def test_missing_reference_and_irrelevant_damage(self):
        stage = {"status": "passed", "evidence": [POINTER + "EV-MATH-EV-0001"]}
        shards = {
            SHARD1: entry("EV-MATH-EV-0001", "active"),
            SHARD2: b"\xff\xfe broken unrelated evidence",
        }
        calls = []
        with record_scans(calls):
            store.validate_plan(make_tree(stage, shards), BASE, CID)
        self.assertEqual(calls, [BASE + SHARD1])
        missing_file = dict(stage, evidence=[SHARD3 + "#EV-MATH-EV-0201"])
        calls = []
        with record_scans(calls), self.assertRaisesRegex(store.Invalid, "missing state file"):
            store.validate_plan(make_tree(missing_file, shards), BASE, CID)
        self.assertEqual(calls, [])
        missing_anchor = dict(stage, evidence=[POINTER + "EV-MATH-EV-0999"])
        calls = []
        with record_scans(calls), self.assertRaisesRegex(store.Invalid, "missing evidence anchor"):
            store.validate_plan(make_tree(missing_anchor, shards), BASE, CID)
        self.assertEqual(calls, [BASE + SHARD1])

    def test_reference_order_controls_first_error(self):
        shards = {
            SHARD1: entry("EV-MATH-EV-0001", "active"),
            SHARD2: entry("EV-MATH-EV-0101", "rejected"),
            SHARD3: entry("EV-MATH-EV-0201", "active"),
        }
        refs = [
            POINTER + "EV-MATH-EV-0001",
            SHARD2 + "#EV-MATH-EV-0101",
            SHARD3 + "#EV-MATH-EV-0201",
        ]
        calls = []
        with record_scans(calls), self.assertRaisesRegex(store.Invalid, "non-valid passing evidence"):
            store.validate_plan(make_tree({"status": "passed", "evidence": refs}, shards), BASE, CID)
        self.assertEqual(calls, [BASE + SHARD1, BASE + SHARD2])
        calls = []
        invalid_first = ["bad-pointer", SHARD2 + "#EV-MATH-EV-0101"]
        with record_scans(calls), self.assertRaisesRegex(store.Invalid, "invalid evidence pointer"):
            store.validate_plan(make_tree({"status": "passed", "evidence": invalid_first}, shards), BASE, CID)
        self.assertEqual(calls, [])

    def test_consecutive_changes_do_not_reuse_old_index(self):
        pointer = POINTER + "EV-MATH-EV-0001"
        stage = {"status": "passed", "evidence": [pointer]}
        shard = BASE + SHARD1
        tree = make_tree(stage, {SHARD1: entry("EV-MATH-EV-0001", "active")})
        calls = []
        with record_scans(calls):
            self.assertEqual(store.validate_plan(tree, BASE, CID)["course_id"], CID)
            tree[shard] = ("# shifted one\n\n" * 300 + entry("EV-MATH-EV-0001", "rejected")).encode("utf-8")
            with self.assertRaisesRegex(store.Invalid, "non-valid passing evidence"):
                store.validate_plan(tree, BASE, CID)
            tree[shard] = ("# shifted two\n\n" * 650 + entry("EV-MATH-EV-0001", "resolved")).encode("utf-8")
            store.validate_plan(tree, BASE, CID)
        self.assertEqual(calls, [shard, shard, shard])

    def test_validate_does_not_rescan_its_existing_index(self):
        shards = {
            SHARD1: entry("EV-MATH-EV-0001", "active") + entry("EV-MATH-EV-0002", "active"),
            SHARD2: entry("EV-MATH-EV-0101", "resolved"),
        }
        refs = [
            SHARD2 + "#EV-MATH-EV-0101",
            POINTER + "EV-MATH-EV-0002",
            POINTER + "EV-MATH-EV-0001",
        ]
        current = "- Evidence: " + SHARD2 + "#EV-MATH-EV-0101\n"
        tree = make_tree({"status": "passed", "evidence": refs}, shards, current_extra=current)
        calls = []
        with record_scans(calls):
            self.assertEqual(set(store.validate(tree)), {CID})
        self.assertCountEqual(calls, [BASE + SHARD1, BASE + SHARD2])


if __name__ == "__main__":
    unittest.main()
