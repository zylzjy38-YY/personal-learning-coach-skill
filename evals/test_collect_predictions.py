"""End-to-end, offline checks using a local adapter with no model credentials."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ADAPTER = r"""
import json, sys, time
from pathlib import Path

mode = sys.argv[1]
if mode == "stall":
    time.sleep(5)
requests = list(map(json.loads, sys.stdin.buffer))
# Each process leaves one marker, which also lets the test check shard balance.
Path(requests[0]["case_id"] + ".batch").write_text(str(len(requests)))
assert all(set(q) == {"case_id", "prompt"} and len(q["case_id"]) == 32 for q in requests)
if mode == "fail-fast":
    if requests[0]["prompt"] == "line 0":
        deadline = time.monotonic() + 12
        while len(list(Path(".").glob("*.batch"))) < 2:
            assert time.monotonic() < deadline
            time.sleep(0.01)
        sys.exit(29)
    time.sleep(12)
if mode == "timeout":
    time.sleep(5)
if mode == "exit":
    sys.exit(23)
if mode == "barrier":
    deadline = time.monotonic() + 12
    while len(list(Path(".").glob("*.batch"))) < 3:
        assert time.monotonic() < deadline
        time.sleep(0.02)
if mode == "race":
    Path("predictions file.jsonl").write_text("another writer")
if mode == "duplicate":
    requests.append(requests[0])
if mode == "missing":
    requests.pop()
if mode == "foreign":
    requests[0]["case_id"] = "not-issued"
if mode == "malformed":
    print("oops")
for q in reversed(requests):
    prediction = "mathematics-learning-coach" if q["prompt"] == "中文\n样本" else None
    row = {"case_id": q["case_id"], "predicted_skill": prediction}
    if mode == "no-choice":
        del row["predicted_skill"]
    if mode == "invalid-skill":
        row["predicted_skill"] = "made-up"
    if mode == "repeated-key":
        print(json.dumps(row)[:-1] + ',"predicted_skill":null}')
        continue
    print(json.dumps(row))
"""


class CollectionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.output = self.root / "predictions file.jsonl"
        self.adapter = self.root / "test adapter.py"
        self.adapter.write_text(ADAPTER, encoding="utf-8")
        self.cases = self.root / "cases.jsonl"
        self.cases.write_text("\n".join(json.dumps(dict(
            case_id=f"secret-{i}", category="private", expected_skill=None,
            prompt="中文\n样本" if i % 2 else f"line {i}", notes="private"
        ), ensure_ascii=False) for i in range(7)), encoding="utf-8-sig")

    def invoke(self, mode="normal", jobs=3, timeout=20, fail_fast=False, runner_timeout=35):
        command = [
            sys.executable, "-B", str(HERE / "collect_predictions.py"), "--output", str(self.output),
            "--cases-path", str(self.cases), "--jobs", str(jobs), "--timeout", str(timeout),
        ]
        if fail_fast:
            command.append("--fail-fast")
        command.extend(["--", sys.executable, str(self.adapter), mode])
        # A stalled adapter may inherit stderr. Don't wait for its pipe after a timeout.
        with tempfile.TemporaryFile() as errors:
            result = subprocess.run(command, cwd=self.root, stdout=subprocess.PIPE,
                                    stderr=errors, timeout=runner_timeout)
            errors.seek(0)
            result.stderr = errors.read()
            return result

    def test_anonymous_balanced_batches_and_order(self):
        result = self.invoke("barrier")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(sorted(int(p.read_text()) for p in self.root.glob("*.batch")), [2, 2, 3])
        rows = list(map(json.loads, self.output.read_text(encoding="utf-8").splitlines()))
        self.assertEqual(rows, [
            {"case_id": f"secret-{i}", "predicted_skill": "mathematics-learning-coach" if i % 2 else None}
            for i in range(7)
        ])

    def test_serial_and_concurrent_output_match(self):
        self.assertEqual(self.invoke(jobs=1).returncode, 0)
        serial = self.output.read_bytes()
        self.output = self.root / "parallel.jsonl"
        self.assertEqual(self.invoke(jobs=8, fail_fast=True).returncode, 0)
        self.assertEqual(serial, self.output.read_bytes())

    def test_never_publish_partial_predictions(self):
        for mode in ("duplicate", "missing", "foreign", "malformed", "no-choice", "exit",
                     "invalid-skill", "repeated-key", "timeout"):
            with self.subTest(mode=mode):
                result = self.invoke(mode, jobs=2, timeout=0.1 if mode == "timeout" else 20)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.output.exists())

    def test_concurrent_writer_wins_without_being_overwritten(self):
        result = self.invoke("race", jobs=1)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.output.read_text(), "another writer")

    def test_timeout_when_adapter_does_not_read_a_large_input(self):
        case = dict(case_id="one", prompt="z" * 500000, category="test", expected_skill=None)
        self.cases.write_text(json.dumps(case))
        result = self.invoke("stall", jobs=1, timeout=0.2)
        self.assertIn(b"Batch 1: adapter timed out", result.stderr)
        self.assertFalse(self.output.exists())

    def test_fail_fast_cancels_started_peer_and_reports_first_error(self):
        result = self.invoke("fail-fast", jobs=2, timeout=20, fail_fast=True, runner_timeout=8)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"Batch 1: adapter failed with exit code 29", result.stderr)
        self.assertFalse(self.output.exists())
        self.assertEqual(len(list(self.root.glob("*.batch"))), 2)

    def test_preflight_rejects_invalid_jobs_cases_and_existing_output(self):
        for jobs in (0, 9):
            self.assertNotEqual(self.invoke(jobs=jobs).returncode, 0)
        self.output.write_text("keep", encoding="utf-8")
        self.assertNotEqual(self.invoke().returncode, 0)
        self.assertEqual(self.output.read_text(encoding="utf-8"), "keep")
        self.output = self.root / "new.jsonl"
        first = dict(case_id="a", prompt="x", category="test", expected_skill=None)
        self.cases.write_text(json.dumps(first) + "\n" + json.dumps(dict(first, case_id="A")))
        self.assertNotEqual(self.invoke().returncode, 0)
        self.assertFalse(list(self.root.glob("*.batch")))


if __name__ == "__main__":
    unittest.main()
