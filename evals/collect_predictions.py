"""Collect trigger predictions in bounded, independent JSONL batches."""
import argparse
import errno
import json
import math
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import ExitStack, contextmanager, nullcontext
from pathlib import Path
from uuid import uuid4

from score_triggers import DEFAULT_CASES, load_cases, load_predictions


def collect_batch(command, batch, timeout, number):
    # Regular files avoid blocking on a full stdin pipe when an adapter hangs on Windows.
    with tempfile.TemporaryFile("w+", encoding="utf-8", newline="\n") as requests, \
            tempfile.TemporaryFile("w+", encoding="utf-8-sig") as responses:
        for key, prompt in batch.items():
            print(json.dumps({"case_id": key, "prompt": prompt}, ensure_ascii=False), file=requests)
        requests.seek(0)
        try:
            subprocess.run(command, stdin=requests, stdout=responses, timeout=timeout, check=True)
        except subprocess.TimeoutExpired as exc:
            raise ValueError(f"Batch {number}: adapter timed out") from exc
        except subprocess.CalledProcessError as exc:
            raise ValueError(f"Batch {number}: adapter failed with exit code {exc.returncode}") from exc
        responses.seek(0)
        return load_predictions(responses, f"Batch {number}", batch)


def collect(prompts, command, jobs, timeout):
    # One adapter process per shard keeps initialization costs independent of case count.
    workers = min(jobs, len(prompts))
    batches = [{} for _ in range(workers)]
    for index, (key, (_, prompt)) in enumerate(prompts.items()):
        batches[index % workers][key] = prompt

    predictions = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        tasks = [pool.submit(collect_batch, command, batch, timeout, number)
                 for number, batch in enumerate(batches, 1)]
        for task in as_completed(tasks):
            predictions.update(task.result())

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


def check_output_preflight(parent):
    # Exercise the same directory as publish(), without reserving the final name.
    fd, source = tempfile.mkstemp(dir=parent)
    os.close(fd)
    target = source + ".link"
    try:
        try:
            os.link(source, target)
        except OSError as exc:
            raise OSError(f"Cannot create hard links for output in {parent}: {exc}") from exc
        os.unlink(target)
    finally:
        os.unlink(source)


@contextmanager
def claim_output(path):
    """Coordinate local collectors through publication, without a persistent lease."""
    with ExitStack() as release:
        if os.name == "nt":
            name = path.name
            lock_name = name.lower().startswith(".collect-") and name.lower().endswith(".lock")
            device = name.split(".", 1)[0].rstrip(" ").upper()
            if (name.endswith((" ", ".")) or ":" in name or lock_name
                    or device in {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
                    or (device[:3] in {"COM", "LPT"} and len(device) == 4 and device[3] in "0123456789¹²³")):
                raise OSError(f"Reserved Windows output filename: {name!r}")
            # Use the filesystem's own case rules, including drive-relative paths.
            lock = path.with_name(f".collect-{name}.lock")
            flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_TEMPORARY
            try:
                descriptor = os.open(lock, flags, 0o600)
            except FileExistsError as exc:
                raise OSError(f"Output lock already in use: {lock}") from exc
            release.callback(os.close, descriptor)
        elif sys.platform.startswith("linux"):
            import hashlib
            import socket

            parent = path.parent.stat()
            identity = f"{parent.st_dev}:{parent.st_ino}:".encode("ascii") + os.fsencode(path.name)
            address = b"\0.collect-" + hashlib.sha256(identity).hexdigest().encode("ascii")
            if not hasattr(socket, "AF_UNIX"):
                raise OSError("Output claims require Linux abstract sockets")
            lock = release.enter_context(socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM))
            try:
                lock.bind(address)
            except OSError as exc:
                if exc.errno != errno.EADDRINUSE:
                    raise
                raise OSError(f"Output lock already in use: {path}") from exc
        else:
            raise OSError("Output claims require Windows or Linux")
        # Another collector may have published since our initial check.
        if os.path.lexists(path):
            raise OSError(f"Output already exists: {path}")
        yield


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases-path", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--output", type=Path, required=True, help="New predictions JSONL file")
    parser.add_argument("--claim-output", action="store_true",
                        help="Refuse concurrent collection for the same output on Windows or Linux")
    parser.add_argument("--jobs", type=int, choices=range(1, 9), default=1)
    parser.add_argument("--timeout", type=float, default=300, help="Seconds per batch")
    parser.add_argument("command", nargs=argparse.REMAINDER, help="-- executable [argument ...]")
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("Provide a trusted adapter command after --")
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("--timeout must be positive and finite")
    if os.path.lexists(args.output) or not args.output.parent.is_dir():
        parser.error("--output must be a new file in an existing directory")

    try:
        cases = load_cases(args.cases_path)
        check_output_preflight(args.output.parent)
        with claim_output(args.output) if args.claim_output else nullcontext():
            # The original ID often contains the subject. Send a fresh opaque ID instead.
            prompts = {uuid4().hex: (case.case_id, case.prompt) for case in cases.values()}
            results = collect(prompts, command, args.jobs, args.timeout)
            publish(args.output, results)
        print(f"Collected {len(results)} predictions.")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
