"""Exercise the replay harness offline. Never starts a real agent."""
import io
import json
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import replay_actions as replay
else:
    import replay_actions as replay


class ReplayTests(unittest.TestCase):
    def test_default_keeps_labels_private_and_does_not_launch_codex(self):
        with patch.object(subprocess, "run", side_effect=AssertionError), redirect_stdout(io.StringIO()):
            self.assertEqual(replay.main([]), 0)
        case = dict(id="D-hidden", state="state-boundary", ask="request-boundary",
                    answer=["practice", 937, False, False])
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            prompt, markers, _ = replay.prepare(work, {case["id"]: case}, "candidate")
            self.assertIn("request-boundary", prompt)
            self.assertNotIn("state-boundary", prompt)
            for key, name in (("agents", "AGENTS.md"), ("system", "system.md"),
                              ("policy", "policy.md"), ("states", "本轮 [记录].jsonl")):
                self.assertIn(markers[key], (work / name).read_text(encoding="utf-8-sig"))
            self.assertIn("state-boundary", (work / "本轮 [记录].jsonl").read_text(encoding="utf-8-sig"))
            for data in [prompt, *(p.read_text(encoding="utf-8-sig") for p in work.rglob("*") if p.is_file())]:
                self.assertNotIn("D-hidden", data)
                self.assertNotIn('"answer"', data)

    def test_wrong_numbers_do_not_pass_as_flags_and_answers_are_keyed(self):
        row = ["practice", 1, False, False]
        other = ["pause", 0, False, False]
        batch = {"D2": dict(answer=row), "D1": dict(answer=other)}
        self.assertEqual(replay.score({"items": {"2": other, "1": other}}, batch), {"D2": other})
        for bad in ({"1": row}, {"1": row, "3": other},
                    {"1": ["practice", True, False, False], "2": other},
                    {"1": ["practice", 1, 0, False], "2": other}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                replay.score({"items": bad}, batch)
        with self.assertRaises(ValueError):
            json.loads('{"1":null,"1":true}', object_pairs_hook=replay.unique_fields)

    def test_refuse_non_subscription_before_exec(self):
        login = subprocess.CompletedProcess([], 0, b"Logged in using an API key", b"")
        with patch.object(replay.shutil, "which", return_value="codex"), \
             patch.object(subprocess, "run", return_value=login) as run, \
             redirect_stderr(io.StringIO()):
            self.assertEqual(replay.main(["--codex"]), 2)
            self.assertEqual([c.args[0] for c in run.call_args_list], [["codex", "login", "status"]])

    def test_reject_unverified_context_even_if_all_decisions_match(self):
        cases = {"D1": {"state": "submitted", "ask": "stop", "answer": ["pause", 0, False, False]}}

        def simulate(work, prompt, model):
            result = {"items": {"1": cases["D1"]["answer"]}}
            return result, [prompt.splitlines()[1]], 0, 0.1

        stdout = io.StringIO()
        with patch.object(replay, "load_cases", return_value=cases), \
             patch.object(replay, "run_codex", side_effect=simulate), redirect_stdout(stdout):
            self.assertEqual(replay.main(["--codex"]), 2)
        report = json.loads(stdout.getvalue())
        self.assertFalse(report["verified"])
        self.assertEqual(report["correct"], 1)
        self.assertCountEqual(report["missing"], ["agents", "policy", "system", "states"])

    def test_pair_exec_metadata_with_commands_and_reject_truncated_traces(self):
        meta = dict(id="a", type="tool_call", tool="exec")
        cmd = dict(id="b", type="command_execution", command="cat policy.md",
                   status="completed", exit_code=0)
        reply = dict(id="c", type="agent_message", text='{"items":{}}')

        def trace(*events):
            return b"\n".join(json.dumps(dict(type="item." + event, item=item)).encode()
                              for event, item in (*events, ("completed", reply)))

        pair = [("started", meta), ("started", cmd), ("completed", cmd), ("completed", meta)]
        _, calls, failed = replay.parse_trace(trace(*pair))
        self.assertEqual((calls, failed), (["cat policy.md"], 0))
        _, calls, _ = replay.parse_trace(trace(*pair, *pair))
        self.assertEqual(calls, ["cat policy.md"] * 2)
        for extra in ([("started", cmd)], [("started", meta), ("completed", meta)],
                      [("completed", cmd)], [("started", dict(meta, tool="other"))]):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                replay.parse_trace(trace(*pair, *extra))

    def test_only_expected_reader_command_is_counted(self):
        command = "Get-Content -LiteralPath 'sample [1].txt'"
        self.assertTrue(replay.matches_reader(f'pwsh.exe -Command "{command}"', command))
        self.assertFalse(replay.matches_reader(f'pwsh.exe -Command "Get-Date; {command}"', command))
        self.assertTrue(replay.matches_reader("bash -lc 'cat policy.md'", "cat policy.md"))
        self.assertFalse(replay.matches_reader("cat elsewhere.md", "cat policy.md"))
