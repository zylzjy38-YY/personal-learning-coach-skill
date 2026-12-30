"""Validate and score trigger JSONL with the Python standard library."""
import argparse
import json
import sys
from collections import Counter, namedtuple
from pathlib import Path

DEFAULT_CASES = Path(__file__).with_name("trigger-cases.jsonl")
Case = namedtuple("Case", "case_id category prompt expected")
SKILLS = {
    "mathematics-learning-coach",
    "programming-language-learning-coach",
    "computer-science-learning-coach",
    "<none>",
}


def skill(value, location):
    if value is None:
        return "<none>"
    if isinstance(value, str):
        name = value.strip().lower()
        if name in ("", "none"):
            return "<none>"
        if name in SKILLS:
            return name
    raise ValueError(f"{location}: invalid skill")


def unique_fields(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON field")
    return obj


def rows(source, origin, required):
    decoder = json.JSONDecoder(object_pairs_hook=unique_fields)
    for number, line in enumerate(source, 1):
        if not line.strip():
            continue
        location = f"{origin}:{number}"
        try:
            # Let loads produce its specific error for a BOM in the middle of a file.
            if line.startswith("\ufeff"):
                row = json.loads(line, object_pairs_hook=unique_fields)
            else:
                row = decoder.decode(line)
        except ValueError as exc:
            raise ValueError(f"{location}: {exc}") from exc
        if not isinstance(row, dict):
            raise ValueError(f"{location}: expected a JSON object")
        for field in required:
            if field not in row:
                raise ValueError(f"{location}: missing {field}")
        case_id = row["case_id"]
        if not isinstance(case_id, str) or not case_id.strip():
            raise ValueError(f"{location}: empty or invalid case_id")
        if not case_id.isascii() or not case_id.isprintable():
            raise ValueError(f"{location}: expected a nonempty, printable ASCII case_id")
        yield case_id.lower(), row, location


def load_cases(path):
    cases = {}
    fields = ("case_id", "prompt", "expected_skill", "category")
    with path.open(encoding="utf-8-sig") as source:
        for key, row, location in rows(source, path, fields):
            if key in cases:
                raise ValueError(f"{location}: duplicate case_id {row['case_id']}")
            if not isinstance(row["prompt"], str) or not row["prompt"].strip():
                raise ValueError(f"{location}: empty or invalid prompt")
            if not isinstance(row["category"], str):
                raise ValueError(f"{location}: invalid category")
            expected = skill(row["expected_skill"], location)
            cases[key] = Case(row["case_id"], row["category"], row["prompt"], expected)
    if not cases:
        raise ValueError("Trigger case set is empty.")
    return cases


def load_predictions(source, origin, cases):
    predictions = {}
    for key, row, location in rows(source, origin, ("case_id", "predicted_skill")):
        if key in predictions:
            raise ValueError(f"{location}: duplicate prediction for {row['case_id']}")
        predictions[key] = skill(row["predicted_skill"], location)
    missing = cases.keys() - predictions.keys()
    extra = predictions.keys() - cases.keys()
    if missing:
        raise ValueError("Missing predictions: " + ", ".join(sorted(missing)))
    if extra:
        raise ValueError("Unknown prediction case_ids: " + ", ".join(sorted(extra)))

    return predictions


def nonnegative_decimal(value):
    if not value.isascii() or not value.isdecimal():
        raise argparse.ArgumentTypeError("must be a non-negative decimal integer")
    return int(value)


def score(cases, predictions, minimum, show_mismatches=None):
    counts = Counter()
    mismatches = []
    mismatch_count = 0
    for key, case in cases.items():
        predicted = predictions[key]
        counts[case.expected, predicted] += 1
        if predicted != case.expected:
            mismatch_count += 1
            if show_mismatches is None or mismatch_count <= show_mismatches:
                mismatches.append((case.case_id, case.category, case.expected, predicted))

    correct = len(cases) - mismatch_count
    accuracy = correct / len(cases)
    print(f"Accuracy: {correct}/{len(cases)} ({accuracy:.2%})")
    print("Confusion counts:")
    for (expected, predicted), count in sorted(counts.items()):
        print(f"  {expected} -> {predicted}: {count}")
    if mismatch_count:
        print("Mismatches:")
        print("case_id\tcategory\texpected\tpredicted")
        for mismatch in mismatches:
            print(*mismatch, sep="\t")
        if mismatch_count > len(mismatches):
            print(f"... {mismatch_count - len(mismatches)} of {mismatch_count} mismatch rows omitted.")
    if accuracy < minimum:
        print(f"Accuracy {accuracy:.2%} is below required {minimum:.2%}.", file=sys.stderr)
        return 1
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases-path", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--minimum-accuracy", type=float, help="Score threshold (default: 1.0)")
    parser.add_argument("--show-mismatches", type=nonnegative_decimal, metavar="N",
                        help="Show at most N mismatch rows per prediction file (default: show all)")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--validate-only", action="store_true")
    mode.add_argument("--predictions-path", type=Path, nargs="+", action="extend", metavar="FILE",
                      help="One or more prediction files, scored independently")
    args = parser.parse_args(argv)
    if args.validate_only and args.minimum_accuracy is not None:
        parser.error("--minimum-accuracy requires --predictions-path")
    if args.validate_only and args.show_mismatches is not None:
        parser.error("--show-mismatches requires --predictions-path")
    minimum = 1.0 if args.minimum_accuracy is None else args.minimum_accuracy
    if not 0 <= minimum <= 1:
        parser.error("--minimum-accuracy must be between 0 and 1")
    try:
        cases = load_cases(args.cases_path)
        print(f"Validated {len(cases)} trigger cases.")
        categories = Counter(case.category for case in cases.values())
        for category, count in sorted(categories.items()):
            print(f"  {category}: {count}")
        if args.validate_only:
            return 0
        status = 0
        for path in args.predictions_path:
            if len(args.predictions_path) > 1:
                print(f"\nPredictions: {path}")
            with path.open(encoding="utf-8-sig") as source:
                predictions = load_predictions(source, path, cases)
            status = max(status, score(cases, predictions, minimum, args.show_mismatches))
        return status
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
