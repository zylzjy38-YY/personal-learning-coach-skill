"""Read-only lookup utility for the local authoritative syllabus & past-paper knowledge base.

Standard library only; never modifies `.learning` or knowledge base files.
"""
import argparse
import heapq
import json
import os
from pathlib import Path
import re
import stat


SUPPORTED_TEXT_EXTS = {".md", ".txt", ".json", ".yaml", ".yml", ".csv"}
SUPPORTED_ASSET_EXTS = SUPPORTED_TEXT_EXTS | {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".docx"}
BUCKETS = ("syllabi", "past-papers", "textbooks", "problem-banks")


def load_catalog(root):
    catalog_path = root / "catalog.json"
    if not catalog_path.is_file():
        return {"tracks": {}}
    if not catalog_path.resolve().is_relative_to(root):
        raise ValueError("Catalog outside knowledge base")
    data = json.loads(catalog_path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not isinstance(data.get("tracks", {}), dict):
        raise ValueError("Invalid catalog")
    for info in data.get("tracks", {}).values():
        if not isinstance(info, dict):
            raise ValueError("Invalid track")
        for field in ("syllabus", "past_papers_dir", "problem_banks_dir"):
            if info.get(field) is not None and not isinstance(info[field], str):
                raise ValueError(f"Invalid track path: {field}")
    return data


def linked(attrs):
    return stat.S_ISLNK(attrs.st_mode) or bool(
        getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def bucket_files(base, may_enter=None):
    pending = [base]
    while pending:
        try:
            with os.scandir(pending.pop()) as directory:
                entries = list(directory)
        except OSError:
            # Match os.walk's default handling of inaccessible directories.
            continue
        for entry in entries:
            attrs = entry.stat(follow_symlinks=False)
            if linked(attrs):
                continue
            if stat.S_ISDIR(attrs.st_mode):
                child = Path(entry.path)
                if may_enter is None or may_enter(child.relative_to(base.parent).as_posix()):
                    pending.append(child)
            elif stat.S_ISREG(attrs.st_mode):
                yield Path(entry.path), attrs.st_size


def scan_files(root, kind=None, may_enter=None):
    if kind is not None and kind not in BUCKETS:
        raise ValueError("Unknown bucket")
    buckets = (kind,) if kind else BUCKETS
    items = []
    for bucket in buckets:
        if may_enter is not None and not may_enter(bucket):
            continue
        base = root / bucket
        if not base.is_dir() or linked(base.lstat()):
            continue
        for p, size in sorted(bucket_files(base, may_enter), key=lambda item: item[0]):
            if p.name.lower() == "readme.md" and bucket != "syllabi":
                continue
            if p.suffix.lower() not in SUPPORTED_ASSET_EXTS:
                continue
            rel = p.relative_to(root).as_posix()
            items.append({
                "bucket": bucket,
                "path": rel,
                "abs_path": str(p),
                "ext": p.suffix.lower(),
                "size": size,
            })
    return items


def bucket_counts(files):
    counts = {b: 0 for b in BUCKETS}
    for f in files:
        counts[f["bucket"]] += 1
    return counts


def cmd_status(root):
    catalog = load_catalog(root)
    files = scan_files(root)
    counts = bucket_counts(files)
    tracks = {}
    for tid, info in catalog.get("tracks", {}).items():
        pp_dir = info.get("past_papers_dir", "")
        pp_count = sum(1 for f in files if pp_dir and f["path"].startswith(pp_dir.rstrip("/") + "/"))
        syl = info.get("syllabus", "")
        if syl and not (root / syl).resolve().is_relative_to(root):
            raise ValueError("Syllabus outside knowledge base")
        tracks[tid] = {
            "name": info.get("name", tid),
            "syllabus": syl,
            "syllabus_exists": (root / syl).is_file() if syl else False,
            "past_papers_dir": pp_dir,
            "past_papers_count": pp_count,
            "subjects": info.get("subjects", []),
        }
    return {
        "configured": True,
        "knowledge_base": str(root),
        "counts": counts,
        "preferred_sources": catalog.get("preferred_sources", {}),
        "tracks": tracks,
    }


def cmd_list(root, track=None, kind=None):
    catalog = load_catalog(root)
    files = scan_files(root, kind=kind)
    if track:
        info = catalog.get("tracks", {}).get(track)
        if not info:
            raise ValueError(f"Unknown track: {track}")
        allowed_prefixes = []
        if info.get("syllabus"):
            allowed_prefixes.append(info["syllabus"])
        if info.get("past_papers_dir"):
            allowed_prefixes.append(info["past_papers_dir"].rstrip("/") + "/")
        if info.get("problem_banks_dir"):
            allowed_prefixes.append(info["problem_banks_dir"].rstrip("/") + "/")
        files = [
            f for f in files
            if any(f["path"] == pref or f["path"].startswith(pref) for pref in allowed_prefixes)
            or track.lower() in f["path"].lower()
        ]
    return {"knowledge_base": str(root), "track": track, "kind": kind, "files": files}


def search_files(root, track, kind):
    if not track:
        return scan_files(root, kind=kind)
    info = load_catalog(root).get("tracks", {}).get(track)
    if info is None:
        raise ValueError(f"Unknown track: {track}")

    syllabus = (info.get("syllabus") or "").replace("\\", "/")
    prefixes = tuple(info[key].replace("\\", "/").rstrip("/") + "/"
                     for key in ("past_papers_dir", "problem_banks_dir") if info.get(key))
    if syllabus or prefixes:
        def may_contain_match(relative_dir):
            child_prefix = relative_dir + "/"
            if syllabus and syllabus.startswith(child_prefix):
                return True
            return any(prefix.startswith(child_prefix) or child_prefix.startswith(prefix)
                       for prefix in prefixes)

        files = scan_files(root, kind=kind, may_enter=may_contain_match)
        return [item for item in files
                if item["path"] == syllabus or item["path"].startswith(prefixes)]
    # With no configured paths, match whole directory names, never substrings.
    files = scan_files(root, kind=kind)
    name = track.casefold()
    return [item for item in files if name in item["path"].casefold().split("/")[:-1]]


def cmd_syllabus(root, track):
    catalog = load_catalog(root)
    info = catalog.get("tracks", {}).get(track)
    if not info:
        raise ValueError(f"Unknown track: {track}. Available: {', '.join(sorted(catalog.get('tracks', {})))}")
    syl_rel = info.get("syllabus", "")
    syl_path = (root / syl_rel).resolve()
    if not syl_path.is_relative_to(root):
        raise ValueError("Syllabus outside knowledge base")
    if not syl_path.is_file():
        raise FileNotFoundError(f"Syllabus file missing: {syl_path}")
    return {
        "track": track,
        "name": info.get("name", track),
        "path": str(syl_path),
        "content": syl_path.read_text(encoding="utf-8-sig"),
    }


def tokenize_queries(raw_queries):
    tokens = []
    for part in raw_queries:
        for tok in re.split(r"[\s,，、;|/]+", part.strip()):
            t = tok.casefold()
            if t and t not in tokens:
                tokens.append(t)
    return tokens


def matching_lines(text, tokens):
    # Dense hits need the line scan anyway. Avoid folding the whole document twice.
    prefix = text[:1024].casefold()
    if not any(tok in prefix for tok in tokens):
        folded = text.casefold()
        if not any(tok in folded for tok in tokens):
            return ()
    return text.splitlines()


def iter_search_matches(files, tokens):
    for item in files:
        score = 0
        matched_tokens = set()
        snippets = []
        path_lower = item["path"].casefold()
        for tok in tokens:
            if tok in path_lower:
                score += 4
                matched_tokens.add(tok)
        if item["ext"] in SUPPORTED_TEXT_EXTS and item["size"] <= 2_000_000:
            try:
                text = Path(item["abs_path"]).read_text(encoding="utf-8-sig", errors="ignore")
            except OSError:
                text = ""
            for idx, line in enumerate(matching_lines(text, tokens), 1):
                line_lower = line.casefold()
                line_hits = [tok for tok in tokens if tok in line_lower]
                if line_hits:
                    score += len(line_hits)
                    matched_tokens.update(line_hits)
                    if len(snippets) < 4:
                        snippets.append({"line": idx, "text": line.strip()[:160]})
        if matched_tokens:
            score += len(matched_tokens) * 3
            yield {
                "score": score,
                "matched_tokens": sorted(matched_tokens),
                "bucket": item["bucket"],
                "path": item["path"],
                "abs_path": item["abs_path"],
                "snippets": snippets,
            }


def cmd_search(root, queries, limit=20, *, track=None, kind=None):
    tokens = tokenize_queries(queries)
    if not tokens:
        raise ValueError("Empty search query")
    files = search_files(root, track, kind)

    def rank(match):
        return -match["score"], match["path"]

    # A heap saves space for a small prefix but adds overhead near a full sort.
    if limit == 0:
        matches = []
    elif 0 < 2 * limit < len(files):
        matches = heapq.nsmallest(limit, iter_search_matches(files, tokens), key=rank)
    else:
        matches = sorted(iter_search_matches(files, tokens), key=rank)[:limit]
    return {
        "knowledge_base": str(root),
        "queries": tokens,
        "counts": bucket_counts(files),
        "matches": matches,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("status", "list", "syllabus", "search"))
    parser.add_argument("query", nargs="*", help="One or more search keywords (for search command)")
    parser.add_argument("--root", required=True, type=Path, help="Local knowledge base directory")
    parser.add_argument("--track", help="Track ID from catalog.json. Search uses exact syllabus and directory paths.")
    parser.add_argument("--kind", choices=BUCKETS, help="Filter list/search by bucket")
    parser.add_argument("--limit", type=int, default=20, help="Max search results")
    args = parser.parse_intermixed_args()

    try:
        root = args.root.expanduser().resolve()
        if not root.is_dir():
            raise ValueError("Missing knowledge base directory")
        if args.command == "status":
            result = cmd_status(root)
        elif args.command == "list":
            result = cmd_list(root, track=args.track, kind=args.kind)
        elif args.command == "syllabus":
            if not args.track:
                parser.exit(2, "--track is required for syllabus command\n")
            result = cmd_syllabus(root, args.track)
        else:
            if not args.query:
                parser.exit(2, "query is required for search command\n")
            result = cmd_search(root, args.query, limit=args.limit, track=args.track, kind=args.kind)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        parser.exit(1, f"Knowledge base lookup failed: {exc}\n")


if __name__ == "__main__":
    main()
