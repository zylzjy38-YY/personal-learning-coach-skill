"""Collect trigger predictions in bounded, independent JSONL batches."""
import argparse
import json
import math
import os
import subprocess
import tempfile
import threading
import time
from concurrent.futures import FIRST_COMPLETED, CancelledError, ThreadPoolExecutor, wait
from pathlib import Path
from uuid import uuid4

from score_triggers import DEFAULT_CASES, load_cases, load_predictions


def wait_for_adapter(process, timeout, stop):
    deadline = time.monotonic() + timeout
    while not stop.is_set():
        remaining = deadline - time.monotonic()
        try:
            return process.wait(timeout=min(0.05, max(remaining, 0)))
        except subprocess.TimeoutExpired:
            if time.monotonic() >= deadline:
                raise
    raise CancelledError()


def checked_lines(source, stop):
    for line in source:
        if stop.is_set():
            raise CancelledError()
        yield line


def collect_batch(command, batch, timeout, number, stop):
    # Regular files avoid blocking on a full stdin pipe when an adapter hangs on Windows.
    with tempfile.TemporaryFile("w+", encoding="utf-8", newline="\n") as requests, \
            tempfile.TemporaryFile("w+", encoding="utf-8-sig") as responses:
        for key, prompt in batch.items():
            if stop.is_set():
                raise CancelledError()
            print(json.dumps({"case_id": key, "prompt": prompt}, ensure_ascii=False), file=requests)
        requests.seek(0)
        if stop.is_set():
            raise CancelledError()
        with subprocess.Popen(command, stdin=requests, stdout=responses) as process:
            try:
                code = wait_for_adapter(process, timeout, stop)
            except subprocess.TimeoutExpired as exc:
                process.kill()
                raise ValueError(f"Batch {number}: adapter timed out") from exc
            except BaseException:
                # Popen.__exit__ waits for the direct child after we stop it.
                process.kill()
                raise
            if code:
                raise ValueError(f"Batch {number}: adapter failed with exit code {code}")
        responses.seek(0)
        return load_predictions(checked_lines(responses, stop), f"Batch {number}", batch)


def collect(prompts, command, jobs, timeout, fail_fast=False):
    # One adapter process per shard keeps initialization costs independent of case count.
    workers = min(jobs, len(prompts))
    batches = [{} for _ in range(workers)]
    for index, (key, (_, prompt)) in enumerate(prompts.items()):
        batches[index % workers][key] = prompt

    stop = threading.Event()
    failure = None
    predictions = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        try:
            pending = {pool.submit(collect_batch, command, batch, timeout, number, stop)
                       for number, batch in enumerate(batches, 1)}
            # A bounded wait lets the main thread process Ctrl+C on Windows.
            while pending:
                done, pending = wait(pending, timeout=0.05, return_when=FIRST_COMPLETED)
                for task in done:
                    try:
                        predictions.update(task.result())
                    except Exception as exc:
                        if fail_fast:
                            raise
                        # By default, allow other adapters to finish, even after an error.
                        if failure is None:
                            failure = exc
            if failure is not None:
                raise failure
        finally:
            # Signal before the pool joins, including on Ctrl+C in either mode.
            stop.set()

    # Keep input order regardless of worker completion order or the adapter's response order.
    return [{"case_id": case_id, "predicted_skill": None if predictions[key] == "<none>" else predictions[key]}
            for key, (case_id, _) in prompts.items()]


def publish(path, results):
    # Create the final name atomically without replacing another writer's file.
    output = tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="\n", dir=path.parent, delete=False)
    temporary = Path(output.name)
    try:
        with output:
            for row in results:
                print(json.dumps(row, ensure_ascii=False), file=output)
        os.link(temporary, path)
    finally:
        temporary.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases-path", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--output", type=Path, required=True, help="New predictions JSONL file")
    parser.add_argument("--jobs", type=int, choices=range(1, 9), default=1)
    parser.add_argument("--timeout", type=float, default=300, help="Seconds per batch")
    parser.add_argument("--fail-fast", action="store_true",
                        help="Kill remaining direct adapter processes on error. Use only with "
                             "independent adapters that can safely be interrupted.")
    parser.add_argument("command", nargs=argparse.REMAINDER, help="-- executable [argument ...]")
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("Provide a trusted adapter command after --")
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("--timeout must be positive and finite")
    if args.output.exists() or not args.output.parent.is_dir():
        parser.error("--output must be a new file in an existing directory")

    try:
        # The original ID often contains the subject. Send a fresh opaque ID instead.
        cases = load_cases(args.cases_path)
        prompts = {uuid4().hex: (case.case_id, case.prompt) for case in cases.values()}
        results = collect(prompts, command, args.jobs, args.timeout, fail_fast=args.fail_fast)
        publish(args.output, results)
        print(f"Collected {len(results)} predictions.")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
