"""Read-only lookup utility for the local authoritative syllabus & past-paper knowledge base.

Standard library only; never modifies `.learning` or knowledge base files.
"""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import stat


SUPPORTED_TEXT_EXTS = {".md", ".txt", ".json", ".yaml", ".yml", ".csv"}
SUPPORTED_ASSET_EXTS = SUPPORTED_TEXT_EXTS | {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".docx"}
BUCKETS = ("syllabi", "past-papers", "textbooks", "problem-banks")
PREFIX_LENGTH = 1024
OTHER_LINE_BREAKS = "\r\v\f\x1c\x1d\x1e\x85\u2028\u2029"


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


def linked(path):
    attrs = path.lstat()
    return stat.S_ISLNK(attrs.st_mode) or bool(
        getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def bucket_files(base):
    for folder, dirs, files in os.walk(base):
        parent = Path(folder)
        dirs[:] = [d for d in dirs if not linked(parent / d)]
        for name in files:
            path = parent / name
            if not linked(path) and path.is_file():
                yield path


def scan_files(root, kind=None):
    if kind is not None and kind not in BUCKETS:
        raise ValueError("Unknown bucket")
    buckets = (kind,) if kind else BUCKETS
    items = []
    for bucket in buckets:
        base = root / bucket
        if not base.is_dir() or linked(base):
            continue
        for p in sorted(bucket_files(base)):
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
                "size": p.stat().st_size,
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


def sparse_lines(text, folded, token):
    # Jump over unmatched lines without building a list for the whole document.
    cursor = 0
    number = 1
    while (hit := folded.find(token, cursor)) >= 0:
        number += text.count("\n", cursor, hit)
        start = text.rfind("\n", 0, hit) + 1
        end = text.find("\n", hit)
        if end < 0:
            yield number, text[start:]
            return
        yield number, text[start:end]
        cursor = end + 1
        number += 1


def matching_lines(text, tokens, *, prefix=None, folded=None):
    if prefix is None:
        prefix = text[:PREFIX_LENGTH].casefold()
    if not any(tok in prefix for tok in tokens):
        if folded is None:
            folded = text.casefold()
        if not any(tok in folded for tok in tokens):
            return ()
        # Only index the original text when case folding preserves offsets.
        # Keep splitlines for dense hits and non-LF line endings.
        if (len(tokens) == 1 and (text.isascii() or text == folded)
                and folded.count(tokens[0]) < 32
                and not any(char in text for char in OTHER_LINE_BREAKS)):
            return sparse_lines(text, folded, tokens[0])
    return enumerate(text.splitlines(), 1)


def cmd_search(root, queries, limit=20):
    tokens = tokenize_queries(queries)
    if not tokens:
        raise ValueError("Empty search query")
    all_files = scan_files(root)
    counts = bucket_counts(all_files)
    return search_groups(root, all_files, counts, [tokens], limit)[0]


def cmd_search_batch(root, queries, limit=20, *, track=None, kind=None):
    if track is not None or kind is not None:
        raise ValueError("--track and --kind are not supported for search-batch")
    groups = [tokenize_queries([query]) for query in queries]
    if not groups or not all(groups):
        raise ValueError("Empty search query")
    files = scan_files(root)
    return search_groups(root, files, bucket_counts(files), groups, limit)


def search_groups(root, files, counts, groups, limit):
    def rank(match):
        return -match["score"], match["path"]

    # One score per independent query. Retain the original order and duplicate results.
    matches = {tuple(tokens): [] for tokens in groups}
    frequency = Counter(tok for group in matches for tok in group) if len(matches) > 1 else {}
    shared_tokens = tuple(tok for tok, count in frequency.items() if count > 1)
    # For large queries, building a table for many absent terms can cost more than splitting.
    small_multiword_batch = len(matches) < len(frequency) <= 16
    trim_at = max(64, 2 * limit) if limit is not None and limit >= 0 else None
    for item in (files if limit != 0 else ()):
        text = document_text(item)
        prefix = text[:PREFIX_LENGTH].casefold() if len(matches) > 1 else None
        folded = stats = None
        path_terms = None
        if not text and len(matches) > 1:
            path = item["path"].casefold()
            path_terms = {tok for tok in frequency if tok in path}
            if not path_terms:
                continue
        elif len(matches) > 1 and not shared_tokens and (
            all(tok in prefix for tok in frequency)
            or (small_multiword_batch and len(text) > PREFIX_LENGTH
                and all(any(tok in prefix for tok in group) for group in matches))
        ):
            stats = dense_line_stats(text, frequency)
        elif len(matches) > 1:
            folded = text.casefold()
            if shared_tokens:
                stats = dense_shared_stats(text, frequency, prefix, folded, shared_tokens)
        for tokens, hits in matches.items():
            if path_terms is not None:
                path_hits = path_terms.intersection(tokens)
                if not path_hits:
                    continue
                match = finalize_match(item, tokens, 0, path_hits, [], path_hits=path_hits)
            elif stats is None:
                match = score_document(item, tokens, text, prefix=prefix, folded=folded)
            else:
                match = score_shared_document(item, tokens, stats)
            if match is not None:
                hits.append(match)
                # A discarded hit cannot re-enter the top results as more files arrive.
                if trim_at is not None and len(hits) > trim_at:
                    hits.sort(key=rank)
                    del hits[limit:]

    for hits in matches.values():
        hits.sort(key=rank)
    return [
        {"knowledge_base": str(root), "queries": tokens, "counts": counts,
         "matches": matches[tuple(tokens)][:limit]}
        for tokens in groups
    ]


def document_text(item):
    if item["ext"] in SUPPORTED_TEXT_EXTS and item["size"] <= 2_000_000:
        try:
            return Path(item["abs_path"]).read_text(encoding="utf-8-sig", errors="ignore")
        except OSError:
            pass
    return ""


def dense_shared_stats(text, tokens, prefix, folded, shared_tokens):
    occurrences = 0
    for tok in shared_tokens:
        if tok in prefix:
            occurrences += folded.count(tok)
            if occurrences >= 32:
                break
    if occurrences < 32:
        return None
    # Avoid testing absent terms against every line in a large mixed batch.
    present = [tok for tok in tokens if tok in folded]
    return dense_line_stats(text, present)


def dense_line_stats(text, tokens):
    scores = dict.fromkeys(tokens, 0)
    snippets = {tok: [] for tok in tokens}
    for idx, line in enumerate(text.splitlines(), 1):
        line_lower = line.casefold()
        snippet = None
        for tok in tokens:
            if tok in line_lower:
                scores[tok] += 1
                if len(snippets[tok]) < 4:
                    if snippet is None:
                        snippet = (idx, line.strip()[:160])
                    snippets[tok].append(snippet)
    return {tok: (scores[tok], snippets[tok]) for tok in tokens}


def score_shared_document(item, tokens, stats):
    line_score = 0
    matched_tokens = set()
    snippets = {}
    for tok in tokens:
        count, token_snippets = stats.get(tok, (0, ()))
        line_score += count
        if count:
            matched_tokens.add(tok)
        for line, snippet in token_snippets:
            snippets.setdefault(line, snippet)
    ordered = [{"line": line, "text": snippets[line]} for line in sorted(snippets)[:4]]
    return finalize_match(item, tokens, line_score, matched_tokens, ordered)


def finalize_match(item, tokens, line_score, matched_tokens, snippets, *, path_hits=None):
    if path_hits is None:
        path = item["path"].casefold()
        path_hits = [tok for tok in tokens if tok in path]
        matched_tokens.update(path_hits)
    score = line_score + len(path_hits) * 4
    if not matched_tokens:
        return None
    score += len(matched_tokens) * 3
    return {
        "score": score,
        "matched_tokens": sorted(matched_tokens),
        "bucket": item["bucket"],
        "path": item["path"],
        "abs_path": item["abs_path"],
        "snippets": snippets,
    }


def score_document(item, tokens, text, *, prefix=None, folded=None):
    line_score = 0
    matched_tokens = set()
    snippets = []
    if text:
        for idx, line in matching_lines(text, tokens, prefix=prefix, folded=folded):
            line_lower = line.casefold()
            has_hit = False
            for tok in tokens:
                if tok in line_lower:
                    has_hit = True
                    line_score += 1
                    matched_tokens.add(tok)
            if has_hit and len(snippets) < 4:
                snippets.append({"line": idx, "text": line.strip()[:160]})
    return finalize_match(item, tokens, line_score, matched_tokens, snippets)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("status", "list", "syllabus", "search", "search-batch"))
    parser.add_argument(
        "query",
        nargs="*",
        help="Search keywords, or one query group per argument for search-batch",
    )
    parser.add_argument("--root", required=True, type=Path, help="Local knowledge base directory")
    parser.add_argument("--track", help="Track ID (e.g., science)")
    parser.add_argument("--kind", choices=BUCKETS, help="Filter by bucket")
    parser.add_argument("--limit", type=int, default=20, help="Max search results")
    args = parser.parse_intermixed_args()

    try:
        root = args.root.expanduser().resolve()
        if not root.is_dir():
            raise ValueError("Missing knowledge base directory")
        if args.command == "status":
            result = cmd_status(root)
        elif args.command == "search-batch":
            if not args.query:
                parser.exit(2, "query is required for search-batch command\n")
            result = cmd_search_batch(root, args.query, limit=args.limit, track=args.track, kind=args.kind)
        elif args.command == "list":
            result = cmd_list(root, track=args.track, kind=args.kind)
        elif args.command == "syllabus":
            if not args.track:
                parser.exit(2, "--track is required for syllabus command\n")
            result = cmd_syllabus(root, args.track)
        else:
            if not args.query:
                parser.exit(2, "query is required for search command\n")
            result = cmd_search(root, args.query, limit=args.limit)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        parser.exit(1, f"Knowledge base lookup failed: {exc}\n")


if __name__ == "__main__":
    main()
