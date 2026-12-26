"""Run the offline suite with the two PowerShell checks in separate processes."""
import shutil
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent


def iter_cases(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from iter_cases(item)
        else:
            yield item


def run_reference(name):
    # Separate interpreters isolate the scorer's stdout/stderr redirection.
    return subprocess.run([sys.executable, "-B", "-m", "unittest", "-v", name],
                          cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def main():
    suite = unittest.defaultTestLoader.discover(str(HERE))
    if not suite.countTestCases():
        raise SystemExit("No offline tests found.")
    if not shutil.which("pwsh"):
        return int(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())

    local = unittest.TestSuite()
    references = []
    for case in iter_cases(suite):
        name = case.id()
        if name.startswith("test_score_triggers.ScoreTests.") and name.endswith("_powershell"):
            references.append(name)
        else:
            local.addTest(case)

    print(f"Running {local.countTestCases()} local and {len(references)} PowerShell tests.", flush=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(run_reference, name) for name in references]
        passed = unittest.TextTestRunner(verbosity=2).run(local).wasSuccessful()
        for future in futures:
            result = future.result()
            sys.stderr.buffer.write(result.stdout)
            sys.stderr.flush()
            if result.returncode:
                passed = False
    return int(not passed)


if __name__ == "__main__":
    raise SystemExit(main())
