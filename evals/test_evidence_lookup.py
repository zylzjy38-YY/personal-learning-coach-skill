"""Behavioral tests for evidence lookup in isolated synthetic trees."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / "tools/progress_store.py"
spec = importlib.util.spec_from_file_location("progress_store", SOURCE)
store = importlib.util.module_from_spec(spec)
spec.loader.exec_module(store)

CID = "MATH-EV"
BASE = "mathematics/evidence-course/"
POINTER = "evidence/0001-0100.md#"


def entry(eid, status):
    return f"## {eid}\n- Task: independent assessment\n- Status: {status}\n\n"


def make_tree(stage1=None, evidence=None, current_extra=""):
    stage1 = {"status": "active", "evidence": []} if stage1 is None else stage1
    stages = {str(n): {"status": "not_started", "evidence": []} for n in range(1, 6)}
    stages["1"] = stage1
    plan = dict(schema_version=2, course_id=CID, curriculum_id="book", textbook="Synthetic",
                scope_complete=True, round="foundation", current_chapter="ch01",
                chapters=[dict(id="ch01", title="Chapter", prerequisite_gaps=[], review_required=[],
                               stages=stages)])
    current = (
        "# Current Learning State\n\n"
        "- Schema version: 2\n"
        "- Skill: mathematics-learning-coach\n"
        f"- Course ID: {CID}\n"
        "- Textbook or syllabus: Synthetic\n"
        "- Current primary stage: 1\n"
        "- Current unit: sample\n"
        "- Next evidence number: 0201\n"
        "- Next evidence shard: evidence/0201-0300.md\n"
        "- Next assessment number: 0001\n"
        "- Learning plan: chapters.json\n"
        + current_extra
    )
    tree = {
        "index.md": (
            "# Learning Index\n\n"
            f"- Course ID: {CID}\n"
            "  - Category: Mathematics\n"
            "  - Subject: Synthetic\n"
            f"  - Path: {BASE}\n"
        ).encode("utf-8"),
        BASE + "current.md": current.encode("utf-8"),
        BASE + "history.md": b"# History\n",
        BASE + "chapters.json": json.dumps(plan).encode("utf-8"),
    }
    for name, content in (evidence or {}).items():
        tree[BASE + name] = content.encode("utf-8") if isinstance(content, str) else content
    return tree


class EvidenceLookupTests(unittest.TestCase):
    def test_snapshot_does_not_create_a_lock_and_detects_first_writer(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(
                store.tempfile, "gettempdir", return_value=directory):
            root = Path(directory).resolve()
            key = store.digest(str(root).casefold().encode())
            lock = root / ("learning-" + key + ".lock")
            with store.locked(root):
                self.assertFalse(lock.exists())
            self.assertFalse(lock.exists())
            with self.assertRaisesRegex(store.Invalid, "checkpoint started"):
                with store.locked(root):
                    lock.write_bytes(b"0")
            with store.locked(root):
                pass
            self.assertEqual(lock.read_bytes(), b"0")

    def test_snapshot_is_read_only_and_changes_with_input(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve() / ".learning"
            tree = make_tree()
            for name, data in tree.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            before = store.snapshot(root)
            self.assertEqual(before["revision"], store.revision(tree))
            self.assertEqual(store.read_tree(root), tree)
            self.assertEqual(set(before["courses"]), {CID})
            (root / BASE / "history.md").write_bytes(b"changed")
            self.assertNotEqual(store.snapshot(root)["revision"], before["revision"])
            (root / store.PENDING).write_bytes(b"{}")
            with self.assertRaisesRegex(store.Invalid, "incomplete checkpoint"):
                store.snapshot(root)

    def test_rejects_outside_links_and_colliding_paths(self):
        tree = make_tree()
        tree["Index.md"] = tree["index.md"]
        with self.assertRaisesRegex(store.Invalid, "case-colliding"):
            store.validate(tree)
        with tempfile.TemporaryDirectory() as directory:
            area = Path(directory).resolve()
            root = area / ".learning"
            root.mkdir()
            (area / "outside.md").write_bytes(b"")
            try:
                (root / "index.md").symlink_to(area / "outside.md")
            except (OSError, NotImplementedError):
                self.skipTest("symbolic links unavailable")
            with self.assertRaisesRegex(store.Invalid, "escapes repository"):
                store.snapshot(root)

    def test_repeated_and_out_of_order_evidence(self):
        shards = {
            "evidence/0001-0100.md": "\ufeff" + entry("EV-MATH-EV-0001", "resolved"),
            "evidence/0101-0200.md": entry("EV-MATH-EV-0101", "active").replace("\n", "\r\n"),
        }
        refs = [POINTER + "EV-MATH-EV-0001", "evidence/0101-0200.md#EV-MATH-EV-0101"] * 3
        store.validate(make_tree({"status": "passed", "evidence": refs}, shards))

    def test_evidence_must_belong_to_referenced_shard(self):
        shards = {
            "evidence/0001-0100.md": entry("EV-MATH-EV-0001", "active"),
            "evidence/0101-0200.md": entry("EV-MATH-EV-0101", "active"),
        }
        valid = make_tree({"status": "passed", "evidence": [
            POINTER + "EV-MATH-EV-0001",
            "evidence/0101-0200.md#EV-MATH-EV-0101",
        ]}, shards)
        store.validate(valid)
        for pointer in (
            POINTER + "EV-MATH-EV-0101",
            "evidence/0101-0200.md#EV-MATH-EV-0001",
        ):
            with self.assertRaisesRegex(store.Invalid, "missing evidence anchor"):
                store.validate(make_tree({"status": "passed", "evidence": [pointer]}, shards))

    def test_duplicate_evidence_is_rejected(self):
        for shards in (
            {"evidence/0001-0100.md": entry("EV-MATH-EV-0001", "active") * 2},
            {
                "evidence/0001-0100.md": entry("EV-MATH-EV-0001", "active"),
                "evidence/0101-0200.md": entry("EV-MATH-EV-0001", "active"),
            },
        ):
            with self.assertRaisesRegex(store.Invalid, "duplicate evidence"):
                store.validate(make_tree(evidence=shards))

    def test_adjacent_entries_keep_separate_status(self):
        shards = {"evidence/0001-0100.md": (
            entry("EV-MATH-EV-0001", "active")
            + "## EV-MATH-EV-0002\n- Task: no status here\n\n"
            + entry("EV-MATH-EV-0003", "rejected")
            + entry("EV-MATH-EV-0004", "resolved")
        )}
        for eid in ("0001", "0004"):
            pointer = POINTER + "EV-MATH-EV-" + eid
            store.validate(make_tree({"status": "passed", "evidence": [pointer]}, shards))
        for eid in ("0002", "0003"):
            pointer = POINTER + "EV-MATH-EV-" + eid
            with self.assertRaisesRegex(store.Invalid, "non-valid passing evidence"):
                store.validate(make_tree({"status": "passed", "evidence": [pointer]}, shards))
        weak = POINTER + "EV-MATH-EV-0002"
        store.validate(make_tree({"status": "active", "evidence": [weak]}, shards))

    def test_status_is_checked_only_for_referenced_strong_evidence(self):
        shards = {"evidence/0001-0100.md": (
            "## EV-MATH-EV-0001\n- Status: active\n- Status: rejected\n\n"
            + entry("EV-MATH-EV-0002", "rejected")
            + entry("EV-MATH-EV-0003", "active")
        )}
        store.validate(make_tree(evidence=shards))
        duplicated = POINTER + "EV-MATH-EV-0001"
        store.validate(make_tree({"status": "active", "evidence": [duplicated]}, shards))
        with self.assertRaisesRegex(store.Invalid, "duplicate field: Status"):
            store.validate(make_tree({"status": "passed", "evidence": [duplicated]}, shards))
        rejected = POINTER + "EV-MATH-EV-0002"
        with self.assertRaisesRegex(store.Invalid, "non-valid passing evidence"):
            store.validate(make_tree({"status": "passed", "evidence": [rejected]}, shards))

    def test_invalid_pointers_and_missing_targets(self):
        shards = {"evidence/0001-0100.md": entry("EV-MATH-EV-0001", "active")}
        for pointer in (
            "evidence/0001-0100.md#NOT-EV",
            "other/0001-0100.md#EV-MATH-EV-0001",
            "evidence/0001-0100.md",
        ):
            with self.assertRaisesRegex(store.Invalid, "invalid evidence pointer"):
                store.validate(make_tree({"status": "passed", "evidence": [pointer]}, shards))
        missing_shard = "evidence/0301-0400.md#EV-MATH-EV-0301"
        with self.assertRaisesRegex(store.Invalid, "missing state file"):
            store.validate(make_tree({"status": "passed", "evidence": [missing_shard]}, shards))
        missing_anchor = POINTER + "EV-MATH-EV-0099"
        for status in ("passed", "active"):
            with self.assertRaisesRegex(store.Invalid, "missing evidence anchor"):
                store.validate(make_tree({"status": status, "evidence": [missing_anchor]}, shards))

    def test_current_references_use_index_and_stay_weak(self):
        shards = {"evidence/0001-0100.md": entry("EV-MATH-EV-0001", "rejected")}
        store.validate(make_tree(evidence=shards,
                                 current_extra="- Evidence: " + POINTER + "EV-MATH-EV-0001\n"))
        missing = make_tree(evidence=shards,
                            current_extra="- Evidence: " + POINTER + "EV-MATH-EV-0999\n")
        with self.assertRaisesRegex(store.Invalid, "missing evidence anchor"):
            store.validate(missing)

    def test_shard_namespace_and_numbering_preserved(self):
        cases = (
            ({"evidence/0001-0100.md": entry("EV-PROG-C-0001", "active")}, "evidence namespace mismatch"),
            ({"evidence/0001-0100.md": entry("EV-MATH-EV-0101", "active")}, "evidence outside shard"),
            ({"evidence/0001-0100.md": entry("EV-MATH-EV-0000", "active")}, "evidence outside shard"),
            ({"evidence/0001-0200.md": entry("EV-MATH-EV-0001", "active")}, "invalid shard range"),
        )
        for shards, message in cases:
            with self.assertRaisesRegex(store.Invalid, message):
                store.validate(make_tree(evidence=shards))

    def test_content_changes_are_never_looked_up_stale(self):
        pointer = POINTER + "EV-MATH-EV-0001"
        stage = {"status": "passed", "evidence": [pointer]}
        shard = BASE + "evidence/0001-0100.md"
        tree = make_tree(stage, {"evidence/0001-0100.md": entry("EV-MATH-EV-0001", "active")})
        store.validate(tree)
        tree[shard] = ("# shifted\n\n" * 400 + entry("EV-MATH-EV-0001", "rejected")).encode("utf-8")
        with self.assertRaisesRegex(store.Invalid, "non-valid passing evidence"):
            store.validate(tree)
        tree[shard] = ("# shifted\n\n" * 400 + entry("EV-MATH-EV-0001", "resolved")).encode("utf-8")
        store.validate(tree)
        tree[shard] = (
            "# shifted\n\n" * 50
            + "## EV-MATH-EV-0001\n- Task: no status\n\n"
            + entry("EV-MATH-EV-0002", "active")
        ).encode("utf-8")
        with self.assertRaisesRegex(store.Invalid, "non-valid passing evidence"):
            store.validate(tree)
        other = make_tree(stage, {"evidence/0001-0100.md": entry("EV-MATH-EV-0002", "active")})
        with self.assertRaisesRegex(store.Invalid, "missing evidence anchor"):
            store.validate(other)

    def test_external_check_ref_and_validate_plan_keep_contract(self):
        shards = {"evidence/0001-0100.md": (
            entry("EV-MATH-EV-0001", "active")
            + entry("EV-MATH-EV-0002", "rejected")
            + entry("EV-MATH-EV-0003", "active")
        )}
        tree = make_tree({"status": "passed", "evidence": [POINTER + "EV-MATH-EV-0002"]}, shards)
        store.check_ref(tree, BASE, POINTER + "EV-MATH-EV-0003", strong=True)
        store.check_ref(tree, BASE, POINTER + "EV-MATH-EV-0002")
        with self.assertRaisesRegex(store.Invalid, "non-valid passing evidence"):
            store.check_ref(tree, BASE, POINTER + "EV-MATH-EV-0002", strong=True)
        with self.assertRaisesRegex(store.Invalid, "missing evidence anchor"):
            store.check_ref(tree, BASE, POINTER + "EV-MATH-EV-0099")
        with self.assertRaisesRegex(store.Invalid, "invalid evidence pointer"):
            store.check_ref(tree, BASE, "bad-pointer")
        with self.assertRaisesRegex(store.Invalid, "non-valid passing evidence"):
            store.validate_plan(tree, BASE, CID)
        plan = json.loads(tree[BASE + "chapters.json"].decode("utf-8"))
        plan["chapters"][0]["stages"]["1"]["evidence"] = [POINTER + "EV-MATH-EV-0003"]
        tree[BASE + "chapters.json"] = json.dumps(plan).encode("utf-8")
        store.validate_plan(tree, BASE, CID)
        store.validate(tree)


if __name__ == "__main__":
    unittest.main()
