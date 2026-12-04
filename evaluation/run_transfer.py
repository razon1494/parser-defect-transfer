"""The experiment: do pre-registered defect patterns crash targets, and which?

Every (target, pattern, intensity) cell is run once. Each target is also run
against a BASELINE of well-formed documents at comparable sizes, because
"pathological input crashes parser" is not interesting if "any large input
crashes parser" is also true. The baseline is what makes a crash attributable
to the pattern rather than to the volume.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from harness import runner                                    # noqa: E402
from mining.taxonomy import BY_ID                              # noqa: E402
from mutators import formats as fmt                            # noqa: E402
from mutators.patterns import INTENSITIES, MUTATORS            # noqa: E402
from mutators.formats import MutatorUndefined                  # noqa: E402

# target id -> (format, history tier). Tier is from the probe counts in
# corpus/libraries.yaml and is the independent variable of the study.
TARGETS = {
    "parson":   ("json", "poor"),
    "cjson":    ("json", "rich"),
    "jsmn":     ("json", "poor"),
    "tomlc99":  ("toml", "poor"),
    "inih":     ("ini",  "poor"),
    "tinyxml2": ("xml",  "rich"),
}

BUILD = ROOT / "build"


def baseline_inputs(spec: fmt.FormatSpec) -> list[tuple[int, bytes]]:
    """Well-formed documents at sizes matching the mutants, to separate
    'this pattern is dangerous' from 'this parser dislikes large inputs'."""
    out = []
    open_d, close_d = spec.containers[0]
    for n in INTENSITIES:
        body = open_d + spec.sibling_sep.join([spec.sample_scalar] * n) + close_d
        text = spec.doc_prefix + body + spec.doc_suffix
        out.append((n, text.encode("utf-8")))
    return out


def main() -> int:
    results: list[dict] = []
    undefined: list[dict] = []

    for tid, (fname, tier) in TARGETS.items():
        binary = BUILD / tid
        if not binary.exists():
            print(f"!! {tid}: binary missing, skipped", file=sys.stderr)
            continue
        spec = fmt.BY_NAME[fname]
        print(f"\n=== {tid}  ({fname}, history={tier}) ===")

        # --- baseline ---
        base_bugs = 0
        for n, data in baseline_inputs(spec):
            r = runner.run(binary, data)
            if r.outcome.is_bug:
                base_bugs += 1
                results.append(dict(target=tid, format=fname, tier=tier,
                                    pattern="BASELINE", intensity=n,
                                    outcome=r.outcome.value,
                                    signature=runner.signature(r),
                                    bytes=len(data)))
        print(f"  baseline: {base_bugs}/{len(INTENSITIES)} crashed")

        # --- patterns ---
        for pid, make in MUTATORS.items():
            cls = BY_ID[pid].defect_class.value
            pred = BY_ID[pid].transfers.value
            hits, sigs = 0, set()
            try:
                make(spec, 8)
            except MutatorUndefined as exc:
                undefined.append(dict(target=tid, format=fname, pattern=pid,
                                      defect_class=cls, reason=str(exc)))
                print(f"  {pid:<30} {cls:<11} undefined ({exc})")
                continue

            for n in INTENSITIES:
                m = make(spec, n)
                r = runner.run(binary, m.data)
                rec = dict(target=tid, format=fname, tier=tier, pattern=pid,
                           defect_class=cls, predicted=pred, intensity=n,
                           outcome=r.outcome.value,
                           signature=runner.signature(r), bytes=len(m.data))
                results.append(rec)
                if r.outcome.is_bug:
                    hits += 1
                    if rec["signature"]:
                        sigs.add(rec["signature"])
            mark = "CRASH" if hits else "    -"
            extra = f"  sigs={len(sigs)}" if sigs else ""
            print(f"  {pid:<30} {cls:<11} {mark} {hits}/{len(INTENSITIES)}{extra}")

    out = ROOT / "data" / "derived"
    out.mkdir(parents=True, exist_ok=True)
    (out / "transfer_results.json").write_text(
        json.dumps({"results": results, "undefined": undefined}, indent=1),
        encoding="utf-8")
    print(f"\nwrote {len(results)} runs, {len(undefined)} undefined cells")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
