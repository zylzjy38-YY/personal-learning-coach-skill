"""Read a shard's statuses on demand, never once per reference."""
import unittest
from unittest.mock import patch

from test_evidence_lookup import BASE, CID, POINTER, entry, make_tree, store

SHARD = POINTER[:-1]


def anchor(number):
    return f"EV-{CID}-{number:04}"


class EvidenceStatusTests(unittest.TestCase):
    def test_alternating_statuses_and_duplicate_fields_match_field_semantics(self):
        shard = (
            entry(anchor(1), "active")
            + entry(anchor(2), "rejected")
            + "## " + anchor(3) + "\n- Status: active\n- Status: resolved\n\n"
            + entry(anchor(4), "resolved")
            + "## " + anchor(5) + "\n- Task: no status\n\n"
            + entry(anchor(6), "active")
            + "## " + anchor(7) + "\n- Task: first\n- Task: second\n- Status: resolved\n\n"
            + "## " + anchor(8) + "\r\n  - Status: \t active  \r\n\r\n"
        )
        tree = make_tree(evidence={SHARD: shard})
        for number in (1, 4, 7, 8):
            with self.subTest(accepted=number):
                store.check_ref(tree, BASE, POINTER + anchor(number), strong=True)
        for number in (2, 5):
            with self.subTest(rejected=number):
                with self.assertRaisesRegex(store.Invalid, "non-valid passing evidence"):
                    store.check_ref(tree, BASE, POINTER + anchor(number), strong=True)
        with self.assertRaisesRegex(store.Invalid, "duplicate field: Status"):
            store.check_ref(tree, BASE, POINTER + anchor(3), strong=True)
        weak_refs = [POINTER + anchor(number) for number in range(1, 9)]
        store.validate(make_tree({"status": "active", "evidence": weak_refs}, {SHARD: shard}))

    def test_first_matching_anchor_keeps_its_state(self):
        shard = (
            "## " + anchor(1) + "\n- Status: active\n\n"
            + entry(anchor(1), "rejected")
            + "## " + anchor(2) + "\n- Status: rejected\n\n"
            + entry(anchor(2), "active")
            + "## " + anchor(3) + "\n- Status: active\n- Status: rejected\n\n"
            + entry(anchor(3), "resolved")
            + "## " + anchor(4) + "\n- Status: active\n\n"
            + "## " + anchor(4) + "\n- Status: resolved\n- Status: rejected\n\n"
        )
        tree = make_tree(evidence={SHARD: shard})
        store.check_ref(tree, BASE, POINTER + anchor(1), strong=True)
        store.check_ref(tree, BASE, POINTER + anchor(4), strong=True)
        with self.assertRaisesRegex(store.Invalid, "non-valid passing evidence"):
            store.check_ref(tree, BASE, POINTER + anchor(2), strong=True)
        with self.assertRaisesRegex(store.Invalid, "duplicate field: Status"):
            store.check_ref(tree, BASE, POINTER + anchor(3), strong=True)

    def test_duplicate_waits_for_strong_access_and_unreferenced_entries_pass(self):
        shard = (
            "## " + anchor(1) + "\n- Status: active\n- Status: rejected\n\n"
            + entry(anchor(2), "rejected")
            + entry(anchor(3), "resolved")
        )
        unreferenced = make_tree(evidence={SHARD: shard})
        store.validate(unreferenced)
        index = store.EvidenceIndex(unreferenced)
        self.assertEqual(list(index.scan(BASE + SHARD)), [anchor(1), anchor(2), anchor(3)])
        store.check_ref(unreferenced, BASE, POINTER + anchor(1), index=index)
        self.assertFalse(index.statuses)
        store.check_ref(unreferenced, BASE, POINTER + anchor(3), strong=True, index=index)
        with self.assertRaisesRegex(store.Invalid, "non-valid passing evidence"):
            store.check_ref(unreferenced, BASE, POINTER + anchor(2), strong=True, index=index)
        with self.assertRaisesRegex(store.Invalid, "duplicate field: Status"):
            store.check_ref(unreferenced, BASE, POINTER + anchor(1), strong=True, index=index)

    def test_status_is_extracted_once_and_strong_checks_reuse_the_result(self):
        shard = (
            entry(anchor(1), "active")
            + "## " + anchor(2) + "\n- Status: active\n- Status: rejected\n\n"
            + entry(anchor(3), "rejected")
            + entry(anchor(4), "resolved")
        )
        tree = make_tree(evidence={SHARD: shard})
        index = store.EvidenceIndex(tree)
        with patch.object(store, "field_values", wraps=store.field_values) as parse:
            self.assertEqual(list(index.scan(BASE + SHARD)), [anchor(1), anchor(2),
                                                              anchor(3), anchor(4)])
            parse.assert_not_called()
            store.check_ref(tree, BASE, POINTER + anchor(1), strong=True, index=index)
            self.assertEqual(parse.call_count, 4)
            store.check_ref(tree, BASE, POINTER + anchor(4), strong=True, index=index)
            with self.assertRaisesRegex(store.Invalid, "non-valid passing evidence"):
                store.check_ref(tree, BASE, POINTER + anchor(3), strong=True, index=index)
            with self.assertRaisesRegex(store.Invalid, "duplicate field: Status"):
                store.check_ref(tree, BASE, POINTER + anchor(2), strong=True, index=index)
            self.assertEqual(parse.call_count, 4)


if __name__ == "__main__":
    unittest.main()
