"""Stage 2: label each mined bug report with the defect pattern(s) it attests.

This is what makes leave-one-out meaningful. Without attribution, "a pattern
mined from other projects" is just a pattern someone wrote down; with it, each
pattern carries the set of libraries whose own history evidences it, and a
held-out library can be scored using only patterns attested ELSEWHERE.

METHOD, AND ITS LIMITS
----------------------
Labelling is keyword-based and deliberately conservative: every rule is visible
in EVIDENCE below, every decision is reproducible without an API key, and a
report matching nothing is left unlabelled rather than forced into a class.

That under-counts. Bug reports describe symptoms in prose and a regex will miss
paraphrase, so the per-pattern counts here are a LOWER BOUND on how often each
pattern appears in these histories. IssueMut uses an LLM for the equivalent
step and would almost certainly label more. The conservative choice is the
right one for a claim of the form "this pattern IS attested in project X" --
a false positive would corrupt the leave-one-out split, a false negative only
makes the result harder to obtain.
"""

from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from mining.taxonomy import BY_ID, PATTERNS            # noqa: E402

RAW = ROOT / "data" / "raw"
DERIVED = ROOT / "data" / "derived"

# Each pattern maps to alternatives; a report matches if ANY alternative is
# found in title or body. Phrases are preferred over bare words to hold down
# false positives -- "depth" alone matches colour-depth chatter, "nesting
# depth" does not.
EVIDENCE: dict[str, tuple[str, ...]] = {
    "unbounded_nesting": (
        r"stack[ -]overflow", r"stack exhaust", r"deeply nest", r"deep nest",
        r"nesting depth", r"nesting limit", r"infinite recursion",
        r"recursion depth", r"too deep", r"unbounded recursion",
    ),
    "alternating_container_depth": (
        r"nest(ed|ing).{0,40}(array|object|map|list).{0,40}(object|array|map|list)",
        r"mixed nest", r"alternat\w*.{0,20}nest",
    ),
    "unclosed_container_eof": (
        r"unterminated", r"premature(ly)? end", r"unexpected end",
        r"truncat", r"incomplete (input|document|json|xml|file)",
        r"missing clos", r"unclosed",
    ),
    "huge_sibling_count": (
        r"large (file|input|document|array|number of)", r"many (elements|keys|items|nodes)",
        r"huge (file|input|array|document)", r"out of memory", r"\boom\b",
        r"memory exhaust", r"quadratic", r"\bslow\b.{0,30}(parse|large)",
    ),
    "empty_container_edge": (
        r"empty (string|array|object|input|file|document|value|key|section)",
        r"zero[- ]length", r"blank (line|input|file)",
    ),
    "malformed_escape": (
        r"escape sequence", r"invalid escape", r"backslash",
        r"\\u[0-9a-fA-F]", r"bad escape",
    ),
    "invalid_utf8_continuation": (
        r"utf-?8", r"utf-?16", r"surrogate", r"multibyte", r"multi-byte",
        r"invalid (unicode|encoding)", r"bom\b", r"code ?point",
    ),
    "numeric_literal_edge": (
        r"(integer|int|numeric|number|float|double) overflow",
        r"big(gest)? number", r"large number", r"exponent",
        r"strtod", r"strtol", r"atoi", r"scientific notation",
    ),
    "unterminated_string": (
        r"unterminated string", r"unclosed (string|quote)",
        r"missing (closing )?quote", r"string.{0,20}not (be )?(closed|terminated)",
    ),
    "embedded_control_bytes": (
        r"null byte", r"nul byte", r"\\0\b", r"control character",
        r"embedded null", r"binary (data|input|garbage)", r"non-?printable",
    ),
    "duplicate_key": (
        r"duplicate (key|name|entry|section|attribute)", r"repeated key",
        r"same key (twice|again)", r"key.{0,20}defined twice",
    ),
    "type_redefinition": (
        r"redefin", r"already (defined|exists)", r"conflict\w*.{0,25}(type|key|name)",
        r"type (mismatch|conflict)",
    ),
    "declared_length_mismatch": (
        r"length (mismatch|prefix)", r"declared (length|size|count)",
        r"size (mismatch|disagree)",
    ),
}

COMPILED = {k: [re.compile(p, re.I | re.S) for p in v] for k, v in EVIDENCE.items()}


def label(text: str) -> list[str]:
    return [pid for pid, regexes in COMPILED.items()
            if any(r.search(text) for r in regexes)]


def main() -> int:
    files = sorted(RAW.glob("issues-*.json"))
    if not files:
        print("no mined reports; run mining/fetch_issues.py first", file=sys.stderr)
        return 1

    attestation: dict[str, set[str]] = defaultdict(set)   # pattern -> libraries
    counts: dict[str, dict[str, int]] = defaultdict(dict) # pattern -> lib -> n
    per_lib_total, per_lib_labelled = {}, {}
    labelled_reports = []

    for f in files:
        lib = f.stem.replace("issues-", "")
        reports = json.loads(f.read_text(encoding="utf-8"))
        per_lib_total[lib] = len(reports)
        hit = 0
        for rep in reports:
            text = f"{rep.get('title','')}\n{rep.get('body','') or ''}"
            pids = label(text)
            if pids:
                hit += 1
                labelled_reports.append(dict(
                    library=lib, number=rep.get("number"),
                    title=rep.get("title"), url=rep.get("url"), patterns=pids))
            for pid in pids:
                attestation[pid].add(lib)
                counts[pid][lib] = counts[pid].get(lib, 0) + 1
        per_lib_labelled[lib] = hit

    DERIVED.mkdir(parents=True, exist_ok=True)
    (DERIVED / "attestation.json").write_text(json.dumps({
        "attestation": {k: sorted(v) for k, v in attestation.items()},
        "counts": counts,
        "per_library_total": per_lib_total,
        "per_library_labelled": per_lib_labelled,
    }, indent=1), encoding="utf-8")
    (DERIVED / "labelled_reports.json").write_text(
        json.dumps(labelled_reports, indent=1), encoding="utf-8")

    libs = sorted(per_lib_total)
    print(f"reports mined: {sum(per_lib_total.values())}   "
          f"labelled: {sum(per_lib_labelled.values())}\n")
    print(f"{'pattern':<30}{'class':<11}{'libs':>5}{'reports':>8}")
    print("-" * 54)
    for p in PATTERNS:
        n_lib = len(attestation.get(p.id, ()))
        n_rep = sum(counts.get(p.id, {}).values())
        print(f"{p.id:<30}{p.defect_class.value:<11}{n_lib:>5}{n_rep:>8}")
    print()
    print(f"{'library':<12}{'reports':>8}{'labelled':>10}")
    print("-" * 30)
    for lib in libs:
        print(f"{lib:<12}{per_lib_total[lib]:>8}{per_lib_labelled[lib]:>10}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
