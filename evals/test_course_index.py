"""Course membership for evidence and assessment checks."""
import unittest

from test_evidence_lookup import BASE, CID, make_tree, store


class CourseIndexTests(unittest.TestCase):
    def test_overlapping_names_stay_isolated(self):
        tree = make_tree()
        other_id = CID + "2"
        other_dir = BASE.rstrip("/") + "2/"
        for path, content in make_tree().items():
            name = path.replace(BASE, other_dir)
            data = content.replace(BASE.encode(), other_dir.encode()).replace(CID.encode(), other_id.encode())
            if name == "index.md":
                tree[name] += data
            else:
                tree[name] = data
        tree[other_dir + "notes.md"] = f"AS-{CID}-0001".encode()
        tree[BASE + "archive/notes.md"] = f"AS-{other_id}-0001".encode()
        tree[BASE.upper() + "outside.md"] = f"AS-{CID}-0001".encode()
        tree["index-only.json"] = f"AS-{CID}-0001".encode()
        store.validate(tree)
        tree[BASE + "archive/notes.md"] = f"AS-{CID}-0001".encode()
        with self.assertRaisesRegex(store.Invalid, "assessment counter already used"):
            store.validate(tree)

    def test_evidence_errors_still_follow_input_order(self):
        duplicate = "## EV-MATH-EV-0001\n" * 2
        bad_name = "evidence/bad.md"
        good_name = "evidence/0001-0100.md"
        with self.assertRaisesRegex(store.Invalid, "duplicate evidence"):
            store.validate(make_tree(evidence={good_name: duplicate, bad_name: ""}))
        with self.assertRaisesRegex(store.Invalid, "invalid shard filename"):
            store.validate(make_tree(evidence={bad_name: "", good_name: duplicate}))


if __name__ == "__main__":
    unittest.main()
