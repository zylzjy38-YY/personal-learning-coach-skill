"""Verify the offline runner without starting a second copy of the suite."""
import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

if __package__:
    from . import run_parallel_tests, test_score_triggers
else:
    import run_parallel_tests
    import test_score_triggers


class ParallelTests(unittest.TestCase):
    def test_reference_inherits_cwd_and_propagates_failure(self):
        name = "test_score_triggers.ScoreTests.test_relative_powershell"
        case = unittest.FunctionTestCase(self.fail)
        case.id = lambda: name
        suite = unittest.TestSuite([case])
        error = io.StringIO()
        with patch.object(unittest.defaultTestLoader, "discover", return_value=suite), \
                patch("shutil.which", side_effect=AssertionError("parent probed PATH")), \
                patch("subprocess.Popen") as launch, \
                redirect_stdout(io.StringIO()), redirect_stderr(error):
            child = launch.return_value.__enter__.return_value
            child.communicate.return_value = ("reference failed", None)
            child.returncode = 1
            self.assertEqual(run_parallel_tests.main([]), 1)

        launch.assert_called_once()
        self.assertIn(name, launch.call_args.args[0])
        self.assertIsNone(launch.call_args.kwargs.get("cwd"))
        self.assertIn("reference failed", error.getvalue())

    def test_first_executable_wins_in_path_order(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(tmp.name)
        folders = [Path("not executable"), Path("first choice"), Path("second")]
        files = [folder / ("pwsh.exe" if os.name == "nt" else "pwsh") for folder in folders]
        for folder in folders:
            folder.mkdir()
        files[0].mkdir()
        for file in files[1:]:
            file.touch(mode=0o755)
        with patch.dict(os.environ, PATH=os.pathsep.join(map(str, folders)), PATHEXT=".EXE"):
            found = test_score_triggers.find_pwsh()
            self.assertEqual(Path(found), files[1])
            if os.name == "posix":
                files[1].write_text("#!/bin/sh\necho 'first reference reached' >&2\nexit 1\n",
                                    encoding="utf-8")
                name = "test_score_triggers.ScoreTests.test_repository_and_threshold_match_powershell"
                with run_parallel_tests.start_reference([name]) as child:
                    log, _ = child.communicate(timeout=30)
                    self.assertEqual(child.returncode, 1, log)
                    self.assertIn("first reference reached", log)
