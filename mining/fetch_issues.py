"""Stage 1: pull crash-related bug reports from each library's GitHub history.

Resumable by design. The search API allows 30 requests a minute and the corpus
spans ten repositories, so a run that dies halfway must not cost the whole
fetch: each repository's result is written to its own file and an existing file
is skipped unless --refresh is passed.

Raw output is gitignored. It is large, regenerable, and rate-limited to refetch,
so committing it would bloat the repo without making the study reproducible --
the derived patterns under data/derived/ are what reproduce.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"

# Terms that appear in reports of the failures this study is about: memory
# safety and crashes. Deliberately NOT including "bug" or "error", which match
# feature-request noise and would dilute the corpus.
CRASH_TERMS: tuple[str, ...] = (
    "crash", "segfault", "segmentation", "overflow", "sanitizer", "asan",
    "ubsan", "fuzz", "use-after-free", "infinite", "hang", "assertion",
    "nesting", "recursion", "memory",
)
"""Terms that appear in reports of the failures this study is about: memory
safety and crashes. Deliberately excludes "bug" and "error", which match
feature-request noise and would dilute the corpus.

Queried ONE AT A TIME and merged by issue number. `gh search issues` does not
support boolean OR in its keyword argument -- it silently returns an empty list
rather than erroring, which is how an earlier version of this script reported
zero reports for all ten repositories while the data was sitting right there.
"""

SEARCH_FIELDS = "number,title,body,url,createdAt,closedAt,state,labels,commentsCount"

PER_REPO_LIMIT = 100
"""GitHub search caps hard at 1000 and realistically these repos have well under
100 matching reports each; the probe counted 8 to 135."""

RATE_PAUSE_S = 2.2
"""Search API allows 30 requests/minute. 2.5s keeps us comfortably under."""


def load_corpus() -> list[dict]:
    """Minimal YAML read -- the corpus file is a flat list, so a dependency on
    PyYAML would buy nothing and add an install step for anyone reproducing."""
    text = (ROOT / "corpus" / "libraries.yaml").read_text(encoding="utf-8")
    libs, cur = [], None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("- id:"):
            if cur:
                libs.append(cur)
            cur = {"id": stripped.split("id:", 1)[1].strip()}
        elif cur is not None and ":" in stripped and not stripped.startswith("#"):
            k, v = stripped.split(":", 1)
            cur[k.strip()] = v.strip()
    if cur:
        libs.append(cur)
    return libs


def fetch_repo(repo: str, limit: int = PER_REPO_LIMIT) -> list[dict]:
    """Union of one search per term, deduplicated by issue number."""
    merged: dict[int, dict] = {}
    for term in CRASH_TERMS:
        cmd = [
            "gh", "search", "issues", term,
            "--repo", repo,
            "--limit", str(limit),
            "--json", SEARCH_FIELDS,
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
        if proc.returncode != 0:
            # One failed term should not lose the other fourteen.
            print(f"      ! term {term!r}: {proc.stderr.strip()[:120]}", file=sys.stderr)
            continue
        for issue in json.loads(proc.stdout or "[]"):
            issue["matched_terms"] = sorted(
                set(issue.get("matched_terms", [])) | {term}
            )
            if issue["number"] in merged:
                merged[issue["number"]]["matched_terms"] = sorted(
                    set(merged[issue["number"]]["matched_terms"])
                    | set(issue["matched_terms"])
                )
            else:
                merged[issue["number"]] = issue
        time.sleep(RATE_PAUSE_S)
    return sorted(merged.values(), key=lambda i: -i["number"])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true",
                    help="refetch repositories that already have a raw file")
    args = ap.parse_args()

    RAW.mkdir(parents=True, exist_ok=True)
    libs = load_corpus()
    print(f"corpus: {len(libs)} libraries\n")

    total = 0
    for lib in libs:
        out = RAW / f"issues-{lib['id']}.json"
        if out.exists() and not args.refresh:
            n = len(json.loads(out.read_text(encoding="utf-8")))
            print(f"  {lib['id']:<10} cached   {n:>4} reports")
            total += n
            continue
        try:
            issues = fetch_repo(lib["repo"])
        except Exception as exc:               # noqa: BLE001 - want the id in the log
            print(f"  {lib['id']:<10} FAILED   {exc}", file=sys.stderr)
            continue
        out.write_text(json.dumps(issues, indent=1), encoding="utf-8")
        print(f"  {lib['id']:<10} fetched  {len(issues):>4} reports  ({lib['repo']})")
        total += len(issues)
        time.sleep(RATE_PAUSE_S)

    print(f"\ntotal reports: {total}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
