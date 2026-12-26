"""Run the offline suite with PowerShell checks isolated from the main runner."""
import argparse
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


def run_reference(names):
    # Separate interpreters isolate the scorer's stdout/stderr redirection.
    return subprocess.run([sys.executable, "-B", "-m", "unittest", "-v", *names],
                          cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference-workers", type=int, choices=(1, 2), default=1)
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    suite = unittest.defaultTestLoader.discover(str(HERE))
    if not suite.countTestCases():
        raise SystemExit("No offline tests found.")
    if not shutil.which("pwsh"):
        return int(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())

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
    with ThreadPoolExecutor(max_workers=args.reference_workers) as pool:
        futures = [pool.submit(run_reference, batch) for batch in batches]
        passed = unittest.TextTestRunner(verbosity=2).run(local).wasSuccessful()
        for future in futures:
            result = future.result()
            sys.stderr.buffer.write(result.stdout)
            sys.stderr.flush()
            if result.returncode:
                passed = False
    if deferred.countTestCases() and not unittest.TextTestRunner(verbosity=2).run(deferred).wasSuccessful():
        passed = False
    return int(not passed)


if __name__ == "__main__":
    raise SystemExit(main())
