"""Compare the public skill tree with the packaged copy and check local references."""
import re
import sys
from pathlib import Path

CHUNK_SIZE = 256 * 1024
REQUIRED_SKILLS = {
    "mathematics-learning-coach",
    "programming-language-learning-coach",
    "computer-science-learning-coach",
}


def inventory(root):
    return {path.relative_to(root).as_posix(): path for path in root.rglob("*") if path.is_file()}


def same_bytes(first, second):
    with first.open("rb") as left, second.open("rb") as right:
        while True:
            left_chunk = left.read(CHUNK_SIZE)
            right_chunk = right.read(CHUNK_SIZE)
            if left_chunk != right_chunk:
                return False
            if not left_chunk:
                return True


def check(root):
    public = inventory(root / "skills")
    packaged = inventory(root / "plugins/personal-learning-coach/skills")
    errors = []
    references = 0
    entries = REQUIRED_SKILLS | {name.split("/")[0] for name in public if "/" in name}
    for skill in sorted(entries):
        for filename in ("SKILL.md", "agents/openai.yaml"):
            if f"{skill}/{filename}" not in public:
                errors.append(f"Missing required file: {skill}/{filename}")

    for name in sorted(public.keys() | packaged.keys()):
        if name not in public:
            errors.append(f"Only in plugin: {name}")
            continue
        if name not in packaged:
            errors.append(f"Missing from plugin: {name}")
            continue
        if name.count("/") == 1 and name.endswith("/SKILL.md"):
            content = public[name].read_bytes()
            if content != packaged[name].read_bytes():
                errors.append(f"Content differs: {name}")
            skill = name.split("/")[0]
            links = re.findall(r"\]\((?:\./)?(references/[^)#\s]+)(?:#[^)]*)?\)", content.decode("utf-8-sig"))
            for link in links:
                references += 1
                if f"{skill}/{link}" not in public:
                    errors.append(f"Broken reference in {name}: {link}")
        elif not same_bytes(public[name], packaged[name]):
            errors.append(f"Content differs: {name}")

    for error in errors:
        print(error, file=sys.stderr)
    if errors:
        return 1
    print(f"Checked {len(entries)} skills, {len(public)} file pairs, {references} local references.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(check(Path(__file__).resolve().parents[1]))
    except (OSError, UnicodeError) as error:
        print(error, file=sys.stderr)
        raise SystemExit(1)
