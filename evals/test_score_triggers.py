"""Offline checks. The fixed null predictions here are fixtures, never model results."""
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

if __package__:
    from . import score_triggers
else:
    import score_triggers

HERE = Path(__file__).resolve().parent
PYTHON = [sys.executable, str(HERE / "score_triggers.py")]
POWERSHELL = ["pwsh", "-NoLogo", "-NoProfile", "-NonInteractive", "-File",
              str(HERE / "run-trigger-evals.ps1")]


def run(*args):
    return subprocess.run(args, capture_output=True, encoding="utf-8", errors="replace")


def run_scorer(*args):
    """Exercise the real parser and scorer without starting Python for each input."""
    argv = [str(arg) for arg in args]
    stdout, stderr = io.StringIO(), io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        try:
            status = score_triggers.main(argv)
        except SystemExit as error:  # argparse exits on invalid input
            status = error.code
    return subprocess.CompletedProcess(argv, status, stdout.getvalue(), stderr.getvalue())


class ScoreTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cases = Path(tmp.name) / "case data.jsonl"
        self.predictions = Path(tmp.name) / "predictions.jsonl"
        self.case = dict(case_id="A", prompt="示例", category="test", expected_skill=None)
        self.write(self.cases, self.case)
        self.write(self.predictions, dict(case_id="a", predicted_skill=" None "))

    def write(self, path, *rows):
        path.write_text("\n" + "\n".join(json.dumps(r, ensure_ascii=False) for r in rows),
                        encoding="utf-8-sig")

    def score(self, *args, cli=False):
        arguments = ("--cases-path", self.cases, "--predictions-path", self.predictions, *args)
        if cli:  # Keep process-level coverage for exit codes 0, 1 and 2.
            return run(*PYTHON, *arguments)
        return run_scorer(*arguments)

    def test_single_case_bom_blanks_and_aliases(self):
        result = self.score(cli=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Accuracy: 1/1", result.stdout)
        self.assertIn("<none> -> <none>: 1", result.stdout)

    def test_multi_file_checks_every_threshold_independently(self):
        wrong = self.predictions.with_name("wrong answer.jsonl")
        self.write(wrong, dict(case_id="A", predicted_skill="mathematics-learning-coach"))
        for files in ((wrong, self.predictions), (self.predictions, wrong)):
            result = run_scorer("--cases-path", self.cases, "--predictions-path", *files,
                                "--minimum-accuracy", "0.5")
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout.count("Validated 1 trigger cases."), 1)
            self.assertEqual(result.stdout.count("Accuracy: 1/1"), 1)
            self.assertEqual(result.stdout.count("Accuracy: 0/1"), 1)
            headings = [s for s in result.stdout.splitlines() if s.startswith("Predictions: ")]
            self.assertEqual(headings, [f"Predictions: {path}" for path in files])

    def test_multi_file_data_error_after_threshold_failure(self):
        bad = self.predictions.with_name("broken.jsonl")
        self.write(self.predictions, dict(case_id="A", predicted_skill="mathematics-learning-coach"))
        self.write(bad, dict(case_id="A", predicted_skill="unknown"))
        result = self.score(bad, cli=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("broken.jsonl:2", result.stderr)
        self.assertIn("Accuracy: 0/1", result.stdout)

    def test_repeated_flag_keeps_earlier_files(self):
        other = self.predictions.with_name("second.jsonl")
        self.write(other, dict(case_id="A", predicted_skill=None))
        result = self.score("--predictions-path", other)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.count("Accuracy: 1/1"), 2)

    def test_mismatch_limit_only_changes_detail_rows_per_file(self):
        skill = "mathematics-learning-coach"
        self.write(self.cases, self.case, dict(self.case, case_id="B"))
        self.write(self.predictions, dict(case_id="B", predicted_skill=skill),
                   dict(case_id="A", predicted_skill=skill))
        full = self.score()
        self.assertEqual(full.returncode, 1)
        self.assertEqual(self.score("--show-mismatches", "2").stdout, full.stdout)
        header = "case_id\tcategory\texpected\tpredicted\n"
        prefix, details = full.stdout.split(header)
        first = f"A\ttest\t<none>\t{skill}\n"
        self.assertEqual(details, first + f"B\ttest\t<none>\t{skill}\n")
        for limit, kept in ((0, ""), (1, first)):
            with self.subTest(limit=limit):
                result = self.score("--show-mismatches", str(limit), "--m", "0.1")
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, prefix + header + kept +
                                 f"... {2-limit} of 2 mismatch rows omitted.\n")
        other = self.predictions.with_name("another.jsonl")
        self.write(other, dict(case_id="A", predicted_skill=None),
                   dict(case_id="B", predicted_skill=skill))
        both = self.score(other, "--show-mismatches", "1")
        self.assertEqual(both.stdout.count("omitted."), 1)
        self.assertIn("Accuracy: 1/2", both.stdout)
        self.assertIn(f"B\ttest\t<none>\t{skill}", both.stdout)

    def test_mismatch_limit_requires_scoring_and_a_nonnegative_count(self):
        self.assertEqual(self.score("--show-mismatches", "0").stdout, self.score().stdout)
        for invalid in ("-1", "1.5", "1_0"):
            self.assertEqual(self.score("--show-mismatches", invalid).returncode, 2)
        self.assertEqual(run_scorer("--validate-only", "--show-mismatches", "0").returncode, 2)

    def test_threshold_uses_unrounded_accuracy(self):
        self.write(self.cases, self.case, dict(self.case, case_id="B", expected_skill="mathematics-learning-coach"))
        self.write(self.predictions, dict(case_id="b", predicted_skill=""), dict(case_id="A", predicted_skill=None))
        result = self.score("--minimum-accuracy", "0.5")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("B\ttest\tmathematics-learning-coach\t<none>", result.stdout)
        self.assertEqual(self.score("--minimum-accuracy", "0.50001", cli=True).returncode, 1)
        for threshold in ("-0.1", "1.1", "nan"):
            self.assertEqual(self.score("--minimum-accuracy", threshold).returncode, 2)

    def test_invalid_cases_fail_even_in_validation_only_mode(self):
        for rows in [[], [{}], [dict(self.case, case_id=" ")], [dict(self.case, prompt=" ")],
                     [dict(self.case, expected_skill="unknown")], [self.case, dict(self.case, case_id="a")]]:
            with self.subTest(rows=rows):
                self.write(self.cases, *rows)
                result = run_scorer("--cases-path", self.cases, "--validate-only")
                self.assertEqual(result.returncode, 2)
        self.cases.write_text("\n{", encoding="utf-8")
        self.assertIn("case data.jsonl:2", self.score().stderr)

    def test_predictions_must_match_exactly_once(self):
        item = dict(case_id="A", predicted_skill=None)
        for rows in [[], [dict(case_id="A")], [item, dict(item, case_id="a")],
                     [dict(item, predicted_skill="unknown")], [item, dict(item, case_id="B")]]:
            with self.subTest(rows=rows):
                self.write(self.predictions, *rows)
                self.assertEqual(self.score("--minimum-accuracy", "0").returncode, 2)

    def test_ambiguous_data_and_unused_threshold_are_rejected(self):
        self.predictions.write_text('{"case_id":"A","predicted_skill":"bad","predicted_skill":null}')
        self.assertIn("duplicate JSON field", self.score().stderr)
        self.write(self.cases, dict(self.case, case_id="straße"))
        self.write(self.predictions, dict(case_id="strasse", predicted_skill=None))
        self.assertEqual(self.score().returncode, 2)
        self.assertEqual(run_scorer("--validate-only", "--minimum-accuracy", "1").returncode, 2)

    @unittest.skipUnless(shutil.which("pwsh"), "PowerShell 7 is needed for the cross-check")
    def test_threshold_failure_and_mismatches_match_powershell(self):
        skill = "computer-science-learning-coach"
        self.write(self.cases, dict(self.case, expected_skill=skill), dict(self.case, case_id="B"))
        self.write(self.predictions, dict(case_id="b", predicted_skill=skill),
                   dict(case_id="a", predicted_skill=skill))
        original = run(*POWERSHELL, "-CasesPath", self.cases, "-PredictionsPath", self.predictions)
        for result in (original, self.score()):
            self.assertEqual(result.returncode, 1)
            self.assertIn("Accuracy: 1/2", result.stdout)
            self.assertIn(f"{skill} -> {skill}: 1", result.stdout)
            self.assertIn(f"<none> -> {skill}: 1", result.stdout)
            self.assertRegex(result.stdout.split("Mismatches:")[1], rf"B\s+test\s+<none>\s+{skill}")

    @unittest.skipUnless(shutil.which("pwsh"), "PowerShell 7 is needed for the cross-check")
    def test_repository_fixture_matches_powershell(self):
        cases = (HERE / "trigger-cases.jsonl").read_text(encoding="utf-8-sig").splitlines()
        self.write(self.predictions, *(dict(case_id=json.loads(line)["case_id"], predicted_skill=None)
                                        for line in reversed(cases) if line.strip()))
        original = run(*POWERSHELL, "-PredictionsPath", self.predictions, "-MinimumAccuracy", "0")
        fast = run_scorer("--predictions-path", self.predictions, "--minimum-accuracy", "0")
        for result in (original, fast):
            self.assertEqual(result.returncode, 0, result.stderr)

        def summary(result):
            # The percent format and table style depend on the PowerShell locale.
            prefix = result.stdout.split("Mismatches:")[0]
            return sorted(re.sub(r"^(Accuracy: \d+/\d+).*", r"\1", line.strip())
                          for line in prefix.splitlines() if line.strip())

        self.assertEqual(summary(original), summary(fast))


if __name__ == "__main__":
    unittest.main()
