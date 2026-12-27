"""Offline CLI and in-process validation checks with no model credentials."""
import contextlib
import io
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import collect_predictions as collector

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
if mode == "malformed":
    print("oops")
for q in reversed(requests):
    prediction = "mathematics-learning-coach" if q["prompt"] == "中文\n样本" else None
    row = {"case_id": q["case_id"], "predicted_skill": prediction}
    print(json.dumps(row))
"""


def fake_adapter(mode, issued):
    """Supply malformed rows through the real temporary output stream."""
    def run(command, *, stdin, stdout):
        ids = [json.loads(line)["case_id"] for line in stdin]
        issued.extend(ids)
        rows = [{"case_id": key, "predicted_skill": None} for key in ids]
        if mode == "duplicate":
            rows.append(rows[0])
        elif mode == "missing":
            rows.pop()
        elif mode == "foreign":
            rows.append({"case_id": "not-issued", "predicted_skill": None})
        elif mode == "no-choice":
            del rows[0]["predicted_skill"]
        elif mode == "invalid-skill":
            rows[0]["predicted_skill"] = "made-up"
        for row in rows:
            text = json.dumps(row)
            if mode == "repeated-key":
                text = text[:-1] + ',"predicted_skill":null}'
            print(text, file=stdout)
        return contextlib.nullcontext(mock.Mock(**{"wait.return_value": 0}))

    return run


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

    def cli_args(self, mode="normal", jobs=3, timeout=20, fail_fast=False):
        args = [
            "--output", str(self.output), "--cases-path", str(self.cases),
            "--jobs", str(jobs), "--timeout", str(timeout),
        ]
        if fail_fast:
            args.append("--fail-fast")
        return args + ["--", sys.executable, "-B", "-S", str(self.adapter), mode]

    def invoke(self, mode="normal", jobs=3, timeout=20, fail_fast=False, runner_timeout=35):
        command = [sys.executable, "-B", str(HERE / "collect_predictions.py"),
                   *self.cli_args(mode, jobs, timeout, fail_fast)]
        # A stalled adapter may inherit stderr. Don't wait for its pipe after a timeout.
        with tempfile.TemporaryFile() as errors:
            result = subprocess.run(command, cwd=self.root, stdout=subprocess.PIPE,
                                    stderr=errors, timeout=runner_timeout)
            errors.seek(0)
            result.stderr = errors.read()
            return result

    def main_exit_2(self, args):
        stderr = io.StringIO()
        with mock.patch.object(sys, "argv", ["collect_predictions.py", *args]), \
                contextlib.redirect_stderr(stderr), contextlib.redirect_stdout(io.StringIO()), \
                self.assertRaises(SystemExit) as raised:
            collector.main()
        self.assertEqual(raised.exception.code, 2)
        return stderr.getvalue()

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
        expected_errors = {
            "malformed": b"Batch ",
            "exit": b"adapter failed with exit code 23",
            "timeout": b"adapter timed out",
        }
        for mode in ("malformed", "exit", "timeout"):
            with self.subTest(mode=mode):
                result = self.invoke(mode, jobs=2, timeout=0.1 if mode == "timeout" else 20)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(expected_errors[mode], result.stderr)
                self.assertFalse(self.output.exists())

    def test_in_process_rejects_invalid_adapter_fields_without_publishing(self):
        error_patterns = {
            "duplicate": r"Batch [12]:\d+: duplicate prediction for ([0-9a-f]{32})",
            "missing": r"Missing predictions: ([0-9a-f]{32})",
            "foreign": r"Unknown prediction case_ids: not-issued",
            "no-choice": r"Batch [12]:\d+: missing predicted_skill",
            "invalid-skill": r"Batch [12]:\d+: invalid skill",
            "repeated-key": r"Batch [12]:\d+: duplicate JSON field",
        }
        for mode, pattern in error_patterns.items():
            with self.subTest(mode=mode):
                issued = []
                with mock.patch.object(collector.subprocess, "Popen",
                                       fake_adapter(mode, issued)):
                    error = self.main_exit_2(self.cli_args(mode=mode, jobs=2))
                self.assertFalse(self.output.exists())
                self.assertRegex(error, pattern)
                self.assertEqual(len(issued), 7)
                self.assertEqual(len(set(issued)), 7)
                self.assertTrue(all(re.fullmatch(r"[0-9a-f]{32}", key) for key in issued))
                match = re.search(r"([0-9a-f]{32})", error)
                if match:
                    self.assertIn(match.group(1), issued)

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
        with mock.patch.object(collector.subprocess, "Popen",
                               side_effect=AssertionError("adapter must not start")) as start:
            for jobs in (0, 9):
                with self.subTest(jobs=jobs):
                    error = self.main_exit_2(self.cli_args(jobs=jobs))
                    self.assertIn("--jobs", error)
                    self.assertIn("invalid choice", error)
                    self.assertFalse(self.output.exists())
            self.output.write_text("keep", encoding="utf-8")
            error = self.main_exit_2(self.cli_args())
            self.assertIn("--output must be a new file in an existing directory", error)
            self.assertEqual(self.output.read_text(encoding="utf-8"), "keep")
            self.output = self.root / "new.jsonl"
            first = dict(case_id="a", prompt="x", category="test", expected_skill=None)
            self.cases.write_text(json.dumps(first) + "\n" +
                                  json.dumps(dict(first, case_id="A")))
            error = self.main_exit_2(self.cli_args())
            self.assertIn("duplicate case_id A", error)
            self.assertFalse(self.output.exists())
            start.assert_not_called()
        self.assertFalse(list(self.root.glob("*.batch")))


if __name__ == "__main__":
    unittest.main()
