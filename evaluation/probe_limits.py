"""Locate each parser's nesting defence, rather than asking only "did it crash".

WHY THIS REPLACED THE BINARY MEASUREMENT
----------------------------------------
Asking "does pattern P crash target T" throws away almost everything the run
knows. Five of six targets did not crash on deep nesting -- but for three
different reasons, and the reasons are the result:

  GUARDED       parses to a limit, then REJECTS cleanly      (a real defence)
  UNGUARDED     parses past every limit, then CRASHES        (tomlc99)
  NON_RECURSIVE never refuses: no recursion, no stack to blow (jsmn)

So this probe binary-searches the largest depth each target accepts, then
classifies what happens immediately past it. Every target yields a number and a
verdict, including the ones that never crash, which is what makes the structural
pattern a usable PROBE rather than a lottery ticket.

Each boundary observation is repeated to catch flakiness: an earlier run scored
the same byte-identical input as both clean and timed-out, because tomlc99 sits
right on the timeout boundary for wide documents.
"""

from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from harness import runner                      # noqa: E402
from mutators import formats as fmt             # noqa: E402
from mutators.patterns import MUTATORS          # noqa: E402

TARGETS = {
    "parson":   ("json", "poor"),
    "cjson":    ("json", "rich"),
    "jsmn":     ("json", "poor"),
    "tomlc99":  ("toml", "poor"),
    "inih":     ("ini",  "poor"),
    "tinyxml2": ("xml",  "rich"),
}

BUILD = ROOT / "build"
HI_CAP = 262144      # bounds runtime; a parser accepting this deep is unguarded
REPEATS = 3          # flakiness detection at the boundary
TIMEOUT_S = 20.0     # generous: we are measuring defences, not speed


def classify(outcomes: list[str]) -> str:
    """Majority verdict, with disagreement surfaced rather than hidden."""
    uniq = set(outcomes)
    if len(uniq) == 1:
        return outcomes[0]
    return "FLAKY:" + "/".join(sorted(uniq))


def observe(binary: Path, make, spec, n: int) -> tuple[str, float]:
    outs, durs = [], []
    for _ in range(REPEATS):
        m = make(spec, n)
        r = runner.run(binary, m.data, timeout_s=TIMEOUT_S)
        outs.append(r.outcome.value)
        durs.append(r.duration_s)
    return classify(outs), statistics.median(durs)


def probe(binary: Path, make, spec) -> dict:
    """Binary-search the largest depth accepted, then classify just past it."""
    lo, hi = 1, HI_CAP
    if observe(binary, make, spec, lo)[0] != "parsed":
        return dict(limit=0, verdict="REJECTS_EVERYTHING", beyond=None)
    if observe(binary, make, spec, hi)[0] == "parsed":
        return dict(limit=None, verdict="NON_RECURSIVE", beyond="parsed",
                    note=f"accepted depth {hi} without complaint")

    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if observe(binary, make, spec, mid)[0] == "parsed":
            lo = mid
        else:
            hi = mid

    beyond, dur = observe(binary, make, spec, hi)
    if beyond == "rejected":
        verdict = "GUARDED"
    elif beyond.startswith("crash") or "crash" in beyond:
        verdict = "UNGUARDED"
    elif "timeout" in beyond:
        verdict = "TIMEOUT_BOUND"
    else:
        verdict = beyond.upper()
    return dict(limit=lo, verdict=verdict, beyond=beyond, beyond_s=round(dur, 2))


def main() -> int:
    structural = ["unbounded_nesting", "alternating_container_depth",
                  "unclosed_container_eof"]
    report: dict = {}
    print(f"{'target':<10}{'format':<7}{'pattern':<29}{'limit':>8}  verdict")
    print("-" * 78)
    for tid, (fname, tier) in TARGETS.items():
        binary = BUILD / tid
        if not binary.exists():
            continue
        spec = fmt.BY_NAME[fname]
        report[tid] = dict(format=fname, history_tier=tier, probes={})
        for pid in structural:
            try:
                make = MUTATORS[pid]
                make(spec, 8)
            except Exception as exc:                       # MutatorUndefined
                report[tid]["probes"][pid] = dict(verdict="UNDEFINED", reason=str(exc))
                print(f"{tid:<10}{fname:<7}{pid:<29}{'-':>8}  UNDEFINED")
                continue
            res = probe(binary, make, spec)
            report[tid]["probes"][pid] = res
            lim = res["limit"] if res["limit"] is not None else ">%d" % HI_CAP
            print(f"{tid:<10}{fname:<7}{pid:<29}{str(lim):>8}  {res['verdict']}"
                  + (f"  (beyond: {res['beyond']})" if res.get("beyond") else ""))
        print()

    out = ROOT / "data" / "derived" / "defence_profile.json"
    out.write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(f"wrote {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
