"""Offline checks. The fixed null predictions here are fixtures, never model results."""
import io
import json
import os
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
REFERENCE = HERE / "run-trigger-evals.ps1"


def find_pwsh():
    path = os.environ.get("PATH")
    if os.name != "posix" or not os.environ.get("WSL_DISTRO_NAME") or not path:
        return shutil.which("pwsh")

    # Check disjoint sections of WSL's long cross-mount PATH in parallel.
    # Consume them in order, without waiting for slow mounts after a hit.
    from concurrent.futures import Future
    from threading import Thread

    def probe(section, result):
        try:
            result.set_result(shutil.which("pwsh", path=section))
        except Exception as error:
            result.set_exception(error)

    directories = list(dict.fromkeys(d or os.curdir for d in path.split(os.pathsep)))
    size = (len(directories) + 3) // 4
    pending = []
    for start in range(0, len(directories), size):
        section = os.pathsep.join(directories[start:start + size])
        result = Future()
        pending.append(result)
        Thread(target=probe, args=(section, result), daemon=True).start()
    for result in pending:
        match = result.result()
        if match:
            return match


def run(*args, env=None):
    return subprocess.run(args, capture_output=True, encoding="utf-8", errors="replace", env=env)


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
        self.write(self.predictions, dict(case_id="straße", predicted_skill=None))
        rejected = self.score()
        self.assertEqual(rejected.returncode, 2)
        self.assertIn("printable ASCII", rejected.stderr)
        self.assertEqual(run_scorer("--validate-only", "--minimum-accuracy", "1").returncode, 2)

    def test_stream_bom_errors_match_json_loads_and_line_numbers(self):
        for prefix in ("\ufeff", " \ufeff"):
            line = prefix + '{"case_id":"B","predicted_skill":null}'
            with self.subTest(prefix=prefix):
                with self.assertRaises(ValueError) as original:
                    json.loads(line, object_pairs_hook=score_triggers.unique_fields)
                stream = io.StringIO('{"case_id":"A","predicted_skill":null}\n\n' + line)
                with self.assertRaises(ValueError) as actual:
                    list(score_triggers.rows(stream, "predictions.jsonl", ("case_id", "predicted_skill")))
                self.assertEqual(str(actual.exception), f"predictions.jsonl:3: {original.exception}")

    def test_stream_preserves_whitespace_header_bom_and_nested_duplicates(self):
        self.predictions.write_text(
            ' \t{"case_id":"A","predicted_skill":null,"meta":{"left":1,"right":2}} \t \n'
            "\n"
            " \t \n"
            '{"case_id":"A","predicted_skill":null,"meta":{"left":1,"left":2}}\n',
            encoding="utf-8-sig",
        )
        result = self.score()
        self.assertEqual(result.returncode, 2)
        self.assertIn("predictions.jsonl:4: duplicate JSON field", result.stderr)

    def test_repository_and_threshold_match_powershell(self):
        pwsh = find_pwsh()
        if not pwsh:
            self.skipTest("PowerShell 7 is needed for the cross-check")

        fixture = self.predictions.with_name("repository predictions.jsonl")
        cases = (HERE / "trigger-cases.jsonl").read_text(encoding="utf-8-sig").splitlines()
        self.write(fixture, *(dict(case_id=json.loads(line)["case_id"], predicted_skill=None)
                              for line in reversed(cases) if line.strip()))
        skill = "computer-science-learning-coach"
        self.write(self.cases, dict(self.case, expected_skill=skill),
                   dict(self.case, case_id="B"), dict(self.case, case_id="C"))
        other = "mathematics-learning-coach"
        # IDs determine the pairing. Different cases may predict the same skill.
        rows = [dict(case_id="b", predicted_skill=other),
                dict(case_id="c", predicted_skill=skill),
                dict(case_id="a", predicted_skill=skill)]
        self.write(self.predictions, *rows)
        # The reference reader also accepts a single array with a UTF-16 BOM.
        reference = self.predictions.with_suffix(".utf16")
        reference.write_text("\n" + json.dumps(rows), encoding="utf-16")

        single = self.cases.with_suffix(".single")
        # A valid ID may also be the name of a PowerShell hashtable property.
        one = dict(self.case, case_id="Keys", predicted_skill=None)
        single.write_text(json.dumps([one]), encoding="utf-16")
        nested = self.cases.with_suffix(".nested")
        self.write(nested, [[self.case]])
        mixed = self.predictions.with_suffix(".mixed")
        self.write(mixed, [rows[0], rows[1:]])
        legacy = self.cases.with_suffix(".legacy")
        self.write(legacy, [], [one])
        invalid = self.predictions.with_suffix(".invalid")

        # Exercise both readers in the same host. The threshold error must run last.
        original = run(str(Path(pwsh).absolute()), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", r"""
            $ErrorView = 'NormalView'
            if ($env:WSL_DISTRO_NAME) {
                # Skip automatic command discovery across Windows mounts.
                Import-Module Microsoft.PowerShell.Management, Microsoft.PowerShell.Utility -ErrorAction Stop
            }
            $ErrorActionPreference = 'Stop'
            function Assert-Rejected($path, $line, [switch]$Prediction) {
                try {
                    if ($Prediction) {
                        & $env:SCORER -CasesPath $env:SINGLE -PredictionsPath $path -StrictRecords *> $null
                    } else {
                        & $env:SCORER -CasesPath $path -ValidateOnly -StrictRecords *> $null
                    }
                } catch {
                    if (-not $_.Exception.Message.StartsWith("Invalid JSON at $($path):$line ")) { throw }
                    [IO.File]::Open($path, 'Open', 'ReadWrite', 'None').Dispose()
                    return
                }
                throw "Expected strict rejection at $($path):$line"
            }
            try {
                & $env:SCORER -CasesPath '' -ValidateOnly *> $null
                throw 'Empty path selected the default cases'
            } catch [System.Management.Automation.ParameterBindingException] {
                if ($_.Exception.ParameterName -ne 'Path') { throw }
            }
            try {
                & $env:SCORER -CasesPath 'Env:SCORER' -ValidateOnly *> $null
                throw 'An environment variable was used as a filename'
            } catch {
                if ($_.Exception.Message -ne 'Not a filesystem path: Env:SCORER') { throw }
            }
            $one = & $env:SCORER $env:LEGACY $env:SINGLE 1 6>&1
            if ($LASTEXITCODE -ne 0 -or -not ($one -match 'Accuracy: 1/1 ')) { throw 'Single case failed' }
            $strict = & $env:SCORER $env:SINGLE $env:SINGLE -StrictRecords 6>&1
            if ($LASTEXITCODE -ne 0 -or -not ($strict -match 'Accuracy: 1/1 ')) { throw 'Strict UTF-16 array failed' }
            [IO.File]::Open($env:SINGLE, 'Open', 'ReadWrite', 'None').Dispose()
            Assert-Rejected $env:LEGACY 2
            Assert-Rejected $env:NESTED 2
            foreach ($bad in 'null', 'false', '[null]') {
                [IO.File]::WriteAllText($env:INVALID, "`n$bad")
                Assert-Rejected $env:INVALID 2
            }
            [IO.File]::WriteAllText($env:INVALID, "`nfalse")
            Assert-Rejected $env:INVALID 2 -Prediction
            Assert-Rejected $env:MIXED 2 -Prediction
            [IO.File]::WriteAllText($env:INVALID, '[{}]' + "`n`n{")
            Assert-Rejected $env:INVALID 3 -Prediction
            & $env:SCORER -PredictionsPath $env:FIXTURE -MinimumAccuracy 0
            if ($LASTEXITCODE -ne 0) { exit 2 }
            Write-Host '--- threshold ---'
            # Skip formatting the expected terminating error. Propagate ordinary exits unchanged.
            try {
                & $env:SCORER -CasesPath $env:CASES -PredictionsPath $env:PREDICTIONS
                exit $LASTEXITCODE
            } catch {
                if ($_.Exception -isnot [Microsoft.PowerShell.Commands.WriteErrorException]) { throw }
                [Console]::Error.WriteLine($_.Exception.Message)
                exit 1
            }
        """, env=dict(os.environ, SCORER=str(REFERENCE), FIXTURE=str(fixture),
                     CASES=str(self.cases), PREDICTIONS=str(reference), SINGLE=str(single),
                     LEGACY=str(legacy), INVALID=str(invalid), NESTED=str(nested),
                     MIXED=str(mixed)))
        repository, marker, threshold = original.stdout.partition("--- threshold ---")
        self.assertTrue(marker, original.stderr)
        fast = run_scorer("--predictions-path", fixture, "--minimum-accuracy", "0")
        self.assertEqual(fast.returncode, 0, fast.stderr)

        def summary(output):
            # The percent format and table style depend on the PowerShell locale.
            prefix = output.split("Mismatches:")[0]
            return sorted(re.sub(r"^(Accuracy: \d+/\d+).*", r"\1", line.strip())
                          for line in prefix.splitlines() if line.strip())

        self.assertEqual(summary(repository), summary(fast.stdout))
        result = self.score()
        self.assertEqual(original.returncode, 1, original.stderr)
        self.assertIn("is below required", original.stderr)
        self.assertEqual(result.returncode, 1, result.stderr)
        for output in (threshold, result.stdout):
            self.assertIn("Accuracy: 1/3", output)
            self.assertIn(f"{skill} -> {skill}: 1", output)
            self.assertIn(f"<none> -> {other}: 1", output)
            self.assertIn(f"<none> -> {skill}: 1", output)
            mismatches = output.split("Mismatches:")[1]
            self.assertRegex(mismatches, rf"(?s)B\s+test\s+<none>\s+{other}.*C\s+test\s+<none>\s+{skill}")


if __name__ == "__main__":
    unittest.main()
