"""Run the offline suite with PowerShell checks isolated from the main runner."""
import argparse
import os
import subprocess
import sys
import unittest
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent


def iter_cases(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from iter_cases(item)
        else:
            yield item


def start_reference(names):
    # Import tests from evals/ without changing how relative PATH entries resolve.
    command = [sys.executable, "-B", str(Path(__file__).resolve()), "--run-reference", *names]
    return subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            env=dict(os.environ, PYTHONIOENCODING="utf-8"), encoding="utf-8")


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference-workers", type=int, choices=(1, 2), default=1)
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    suite = unittest.defaultTestLoader.discover(str(HERE))
    if not suite.countTestCases():
        raise SystemExit("No offline tests found.")
    local = unittest.TestSuite()
    deferred = unittest.TestSuite()
    references = []
    for case in iter_cases(suite):
        name = case.id()
        if name.startswith("test_score_triggers.ScoreTests.") and name.endswith("_powershell"):
            references.append(name)
        elif args.reference_workers == 1 and name.startswith("test_collect_predictions."):
            deferred.addTest(case)
        else:
            local.addTest(case)

    local_count = local.countTestCases() + deferred.countTestCases()
    print(f"Running {local_count} local and {len(references)} PowerShell tests.", flush=True)
    workers = args.reference_workers
    batches = [references[i::workers] for i in range(min(workers, len(references)))]
    # Start children before local tests can patch the environment or subprocess.
    with ExitStack() as stack:
        children = [stack.enter_context(start_reference(batch)) for batch in batches]
        passed = True
        if local.countTestCases():
            passed = unittest.TextTestRunner(verbosity=2).run(local).wasSuccessful()
        for child in children:
            output, _ = child.communicate()
            sys.stderr.write(output)
            sys.stderr.flush()
            if child.returncode:
                passed = False
    if deferred.countTestCases() and not unittest.TextTestRunner(verbosity=2).run(deferred).wasSuccessful():
        passed = False
    return int(not passed)


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--run-reference":
        unittest.main(module=None, argv=[sys.argv[0], "-v", *sys.argv[2:]])
    raise SystemExit(main())
