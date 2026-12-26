"""Validate an explicitly chosen .learning tree and print its snapshot. Read-only."""
import argparse
import codecs
from contextlib import contextmanager
from functools import lru_cache, partial
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import tempfile


class Invalid(ValueError):
    pass


OWNERS = {
    "Mathematics": ("mathematics", "mathematics-learning-coach", "MATH-"),
    "Computer Science": ("computer-science", "computer-science-learning-coach", "CS-"),
    "Programming": ("programming", "programming-language-learning-coach", "PROG-"),
}
PENDING = ".checkpoint-pending.json"
EV = re.compile(r"^## (EV-[A-Z0-9-]+-\d+)\s*$", re.M)
REF = re.compile(r"(evidence/[0-9-]+\.md)#(EV-[A-Z0-9-]+-\d+)")
LARGE_TEXT_SIZE = 512 * 1024
TEXT_CHUNK_SIZE = 256 * 1024


def require(condition, message):
    if not condition:
        raise Invalid(message)


def field(text, name, default=None):
    values = re.findall(r"^[ \t]*- " + re.escape(name) + r":[ \t]*([^\r\n]*)", text, re.M)
    require(len(values) <= 1, "duplicate field: " + name)
    return values[0].strip() if values else default


def safe_path(name):
    require(isinstance(name, str) and "\\" not in name and ":" not in name,
            "invalid relative path")
    parts = PurePosixPath(name).parts
    require(parts and not name.startswith("/") and all(p not in (".", "..") for p in parts),
            "path escapes repository")
    require(all(not p.endswith((" ", ".")) for p in parts), "ambiguous path")
    return "/".join(parts)


def plain_mode(attrs):
    attributes = getattr(attrs, "st_file_attributes", 0) or 0
    require(not stat.S_ISLNK(attrs.st_mode) and not attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT,
            "linked checkpoint path")
    return attrs.st_mode


def root_path(root, name):
    target = root / safe_path(name)
    require(target.resolve().is_relative_to(root.resolve()), "symlink escapes repository")
    # Keep the snapshot inside the selected directory.
    for p in (target, *target.parents):
        if p == root:
            break
        plain_mode(p.lstat())
    return target


def digest(data):
    return hashlib.sha256(data).hexdigest()


def json_load(text):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, "duplicate JSON key: " + key)
            result[key] = value
        return result
    return json.loads(text, object_pairs_hook=unique)


@contextmanager
def locked(root):
    # Cooperating writers keep a persistent lock in temp. Readers never create it.
    key = digest(str(root.resolve()).casefold().encode())
    path = Path(tempfile.gettempdir()) / ("learning-" + key + ".lock")
    try:
        handle = path.open("rb")
    except FileNotFoundError:
        yield
        # A first checkpoint may have created the lock while we were reading.
        require(not path.exists(), "checkpoint started during snapshot, retry")
        return
    with handle:
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBRLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except OSError as exc:
            raise Invalid("another checkpoint is running") from exc
        try:
            yield
        finally:
            handle.seek(0)
            if os.name == "nt":
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle, fcntl.LOCK_UN)


def decoded_chunks(raw, offset=0):
    if len(raw) - offset <= LARGE_TEXT_SIZE:
        yield raw[offset:].decode("utf-8-sig")
        return
    decoder = codecs.getincrementaldecoder("utf-8-sig")("strict")
    view = memoryview(raw)
    for start in range(offset, len(raw), TEXT_CHUNK_SIZE):
        end = min(start + TEXT_CHUNK_SIZE, len(raw))
        yield decoder.decode(view[start:end], final=end == len(raw))


def validate_encoding(raw):
    for _ in decoded_chunks(raw):
        pass


def assessment_chunks(raw, prefix, start):
    # Skip gaps in already validated text. Neither a prefix nor its digits cross LF.
    while len(raw) - start > TEXT_CHUNK_SIZE:
        line_end = raw.find(b"\n", start + TEXT_CHUNK_SIZE, start + LARGE_TEXT_SIZE)
        if line_end < 0:
            break  # Keep bounded incremental decoding for long unbroken lines.
        yield raw[start:line_end + 1].decode("utf-8")
        start = raw.find(prefix, line_end + 1)
        if start < 0:
            return
    yield from decoded_chunks(raw, start)


def assessment_numbers(raw, cid):
    prefix = f"AS-{cid}-"
    prefix_bytes = prefix.encode("ascii")
    first = raw.find(prefix_bytes)
    if first < 0:
        return
    pattern = re.compile(re.escape(prefix) + r"(\d+)")
    can_overlap = "AS-" in prefix[1:]
    digit_limit = sys.get_int_max_str_digits() if hasattr(sys, "get_int_max_str_digits") else 0
    carry = ""
    for chunk in assessment_chunks(raw, prefix_bytes, first):
        block = carry + chunk
        # Complete lines cannot share a match with the next chunk.
        boundary = block.rfind("\n") + 1
        # A prefix with no inner AS- also gives a safe cut on long single lines.
        if not boundary and not can_overlap:
            boundary = block.rfind(prefix)
        if boundary > 0:
            yield from map(int, pattern.findall(block, 0, boundary))
            carry = block[boundary:]
            continue
        # Prefixes may overlap. Only retain text after the last consumed match.
        consumed = 0
        for match in pattern.finditer(block):
            if match.end() == len(block):
                if digit_limit and len(match[1]) > digit_limit:
                    int(match[1])
                carry = block[match.start():]
                break
            yield int(match[1])
            consumed = match.end()
        else:
            carry = block[max(consumed, len(block) - len(prefix)):]
        # A match retains its entire input, including a potentially long digit run.
        match = None
    yield from map(int, pattern.findall(carry))


def read_tree(root):
    try:
        root_info = root.lstat()
    except FileNotFoundError as exc:
        raise Invalid("missing checkpoint root") from exc
    require(stat.S_ISDIR(plain_mode(root_info)), "invalid checkpoint root")
    root = root.resolve()
    require(not os.path.lexists(root / PENDING), "incomplete checkpoint: inspect journal and recover")
    result = {}
    directories = [root]
    while directories:
        directory = directories.pop()
        with os.scandir(directory) as entries:
            for entry in entries:
                path = Path(entry.path)
                attrs = entry.stat(follow_symlinks=False)
                if stat.S_ISDIR(attrs.st_mode):
                    plain_mode(attrs)
                    directories.append(path)
                    continue
                if path.suffix not in (".md", ".json"):
                    continue
                name = safe_path(path.relative_to(root).as_posix())
                # Check each target against the canonical root before opening it.
                require(path.resolve().is_relative_to(root), "symlink escapes repository")
                require(stat.S_ISREG(plain_mode(attrs)), "unsupported checkpoint entry")
                raw = path.read_bytes()
                # Validate all bytes, including files with no references.
                validate_encoding(raw)
                result[name] = raw
    require("index.md" in result, "missing index.md")
    return result


def revision(tree):
    return digest(json.dumps({k: digest(v) for k, v in sorted(tree.items())},
                             sort_keys=True).encode())


def text(tree, name):
    require(name in tree, "missing state file: " + name)
    return tree[name].decode("utf-8-sig")


def courses(tree):
    index = text(tree, "index.md")
    result, occupied = {}, set()
    for match in re.finditer(r"(?m)^- Course ID: ([^\r\n]+)\r?\n((?:[ \t]+[^\r\n]*\r?\n?)*)", index):
        cid, block = match.group(1).strip(), match.group(0)
        require(re.fullmatch(r"[A-Z][A-Z0-9-]+", cid), "invalid Course ID")
        require(cid not in result, "duplicate course: " + cid)
        category, path = field(block, "Category"), field(block, "Path")
        require(category in OWNERS and path, "missing category/path: " + cid)
        path = safe_path(path) + "/"
        prefix, skill, namespace = OWNERS[category]
        require(path.startswith(prefix + "/") and len(PurePosixPath(path).parts) == 2,
                "category/path mismatch: " + cid)
        require(cid.startswith(namespace), "course namespace mismatch")
        require(path.casefold() not in occupied, "duplicate course path")
        occupied.add(path.casefold())
        aliases = [a.strip() for a in field(block, "Aliases", "").split(",") if a.strip()]
        result[cid] = dict(path=path, skill=skill, category=category,
                           subject=field(block, "Subject"), aliases=aliases, block=block)
    require(len(re.findall(r"(?m)^- Course ID:", index)) == len(result), "malformed course entry")
    names = set(result)
    for item in result.values():
        for alias in item["aliases"]:
            require(alias not in names, "duplicate alias: " + alias)
            names.add(alias)
    return result


class EvidenceIndex:
    """Keep offsets for one course and only the last decoded shard."""

    def __init__(self, tree):
        self.read = lru_cache(maxsize=1)(partial(text, tree))
        self.spans = {}

    def scan(self, name):
        raw = self.read(name)
        entries = list(EV.finditer(raw))
        spans = self.spans[name] = {}
        for i, entry in enumerate(entries):
            end = entries[i + 1].start() if i + 1 < len(entries) else len(raw)
            spans.setdefault(entry[1], (entry.end(), end))
            yield entry[1]


def check_ref(tree, base, pointer, strong=False, *, index=None):
    match = REF.fullmatch(pointer)
    require(match is not None, "invalid evidence pointer: " + pointer)
    name = base + match[1]
    require(name in tree, "missing state file: " + name)
    if index is None:
        index = EvidenceIndex(tree)
        list(index.scan(name))
    span = index.spans[name].get(match[2])
    require(span is not None, "missing evidence anchor: " + pointer)
    if strong:
        start, end = span
        body = index.read(name)[start:end]
        require(field(body, "Status") in ("active", "resolved"), "non-valid passing evidence")


def validate_plan(tree, base, cid, *, index=None):
    plan = json_load(text(tree, base + "chapters.json"))
    require(isinstance(plan, dict), "invalid chapter plan")
    require(plan.get("schema_version") == 2 and plan.get("course_id") == cid,
            "chapter schema/owner mismatch")
    require(cid.startswith("MATH-") and plan.get("curriculum_id") and plan.get("textbook"), "invalid curriculum")
    require(type(plan.get("scope_complete")) is bool, "scope_complete must be boolean")
    require(plan.get("round") in ("foundation", "deepening"), "invalid learning round")
    chapters = plan.get("chapters")
    require(isinstance(chapters, list) and chapters, "empty chapters")
    seen = set()
    for chapter in chapters:
        require(isinstance(chapter, dict), "invalid chapter")
        ch = chapter.get("id", "")
        require(re.fullmatch(r"[a-z0-9][a-z0-9-]*", ch) and ch not in seen, "duplicate/invalid chapter")
        seen.add(ch)
        require(chapter.get("title"), "missing chapter title")
        for name in ("prerequisite_gaps", "review_required"):
            require(isinstance(chapter.get(name), list), "missing chapter gap list")
        stages = chapter.get("stages", {})
        require(isinstance(stages, dict) and set(stages) == set("12345"), "five chapter stages required")
        for n in range(1, 6):
            stage = stages[str(n)]
            require(isinstance(stage, dict), "invalid stage")
            status, refs = stage.get("status"), stage.get("evidence")
            require(status in ("unknown", "not_started", "active", "passed") and isinstance(refs, list),
                    "invalid stage state")
            for pointer in refs:
                check_ref(tree, base, pointer, strong=status == "passed", index=index)
            if status == "passed":
                require(refs, "passing stage requires evidence")
            if n > 1 and status in ("active", "passed"):
                require(all(stages[str(k)]["status"] == "passed" for k in range(1, n)),
                        "chapter stage cannot skip prerequisites")
            if plan["round"] == "foundation" and n >= 4:
                require(status in ("unknown", "not_started"), "stage 4/5 belongs to deepening round")
    require(plan.get("current_chapter") in seen, "unknown current chapter")
    if plan["round"] == "deepening":
        require(plan["scope_complete"], "incomplete book scope")
        require(all(c["stages"][s]["status"] == "passed" for c in chapters for s in ("1", "2")),
                "book foundation incomplete")
    return plan


def validate(tree, *, encoding_checked=False):
    require(len({p.casefold() for p in tree}) == len(tree), "case-colliding state paths")
    registry = courses(tree)
    files_by_course = {}
    for name in tree:
        # courses() requires exactly two directory components.
        parts = name.split("/", 2)
        if len(parts) == 3:
            base = f"{parts[0]}/{parts[1]}/"
            files_by_course.setdefault(base, []).append(name)
    for cid, course in registry.items():
        base = course["path"]
        files = files_by_course.get(base, ())
        current = text(tree, base + "current.md")
        require(field(current, "Course ID") == cid, "current identity mismatch: " + cid)
        version = field(current, "Schema version", "1")
        require(version in ("1", "2"), "unsupported schema version")
        if version == "2":
            require(field(current, "Skill") == course["skill"], "current skill mismatch")
            require(field(current, "Textbook or syllabus") is not None, "missing textbook field")
        stage = field(current, "Current primary stage", field(current, "Current stage"))
        require(stage is not None and field(current, "Current unit") is not None, "missing current stage/unit")
        if version == "2":
            limit = 6 if course["category"] == "Programming" else 5
            require(stage in {"unknown", *map(str, range(1, limit + 1))}, "invalid primary stage")
        history = base + "history.md"
        require(history in tree, "missing state file: " + history)
        if not encoding_checked:
            # Direct callers can supply raw bytes without going through read_tree.
            for name in files:
                validate_encoding(tree[name])
        evidence_ids, numbers = set(), []
        index = EvidenceIndex(tree)
        for name in files:
            if not name.startswith(base + "evidence/") or not name.endswith(".md"):
                continue
            shard = re.fullmatch(r"(\d+)-(\d+)\.md", name.rsplit("/", 1)[-1])
            require(shard, "invalid shard filename")
            lo, hi = map(int, shard.groups())
            require(lo % 100 == 1 and hi == lo + 99, "invalid shard range")
            for eid in index.scan(name):
                require(re.fullmatch("EV-" + re.escape(cid) + r"-\d+", eid), "evidence namespace mismatch")
                require(eid not in evidence_ids, "duplicate evidence: " + eid)
                evidence_ids.add(eid)
                number = int(eid.rsplit("-", 1)[1])
                require(lo <= number <= hi, "evidence outside shard")
                numbers.append(number)
        counter = field(current, "Next evidence number", "")
        require(counter.isdigit() and int(counter) > max(numbers, default=0), "invalid next evidence counter")
        lo = ((int(counter) - 1) // 100) * 100 + 1
        require(field(current, "Next evidence shard") == f"evidence/{lo:04d}-{lo+99:04d}.md", "invalid next shard")
        assessment = field(current, "Next assessment number", "")
        require(assessment.isdigit() and int(assessment) > 0, "invalid assessment counter")
        used_assessments = (n for name in files for n in assessment_numbers(tree[name], cid))
        require(int(assessment) > max(used_assessments, default=0), "assessment counter already used")
        for match in REF.finditer(current):
            check_ref(tree, base, match[0], index=index)
        if base + "chapters.json" in tree:
            require(field(current, "Learning plan") == "chapters.json", "missing chapter plan pointer")
            plan = validate_plan(tree, base, cid, index=index)
            selected = next(c for c in plan["chapters"] if c["id"] == plan["current_chapter"])
            if stage.isdigit():
                require(stage in selected["stages"] and selected["stages"][stage]["status"] in ("active", "passed"),
                        "current stage disagrees with current chapter")
        elif field(current, "Learning plan") == "chapters.json":
            raise Invalid("missing chapters.json")
    for name, raw in tree.items():
        if "/archive/" not in name:
            require(not re.search(rb"(?m)^(<<<<<<< |=======\r?$|>>>>>>> )", raw), "unresolved merge markers: " + name)
    return registry


def snapshot(root):
    with locked(root):
        tree = read_tree(root)
        registry = validate(tree, encoding_checked=True)
        return dict(repository=str(root.parent), revision=revision(tree),
                    courses={cid: {k: v for k, v in c.items() if k != "block"} for cid, c in registry.items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("snapshot", "validate"))
    parser.add_argument("--root", required=True, type=Path, help="Project containing .learning")
    args = parser.parse_args()
    try:
        project = args.root.expanduser().resolve()
        root = root_path(project, ".learning")
        require(root.is_dir(), "missing .learning")
        result = snapshot(root)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        parser.exit(1, f"Progress check failed: {exc}\n")


if __name__ == "__main__":
    main()
