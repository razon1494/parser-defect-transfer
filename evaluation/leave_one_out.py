"""The headline experiment: hold out a library, use only patterns attested
elsewhere, and ask what that costs and what it buys.

THE COMPARISON
--------------
For each held-out target L, three pattern sets, each intersected with what is
instantiable in L's format:

  own          attested in L's OWN bug history -- what IssueMut, pointed at L
               alone, would have to work with
  transferred  attested in at least one library OTHER than L -- the
               leave-one-out set, which is the thing under test
  marginal     transferred minus own -- what borrowing actually ADDS

Two questions follow, and they are different:

  RETENTION  does leave-one-out LOSE anything? A pattern attested only by L
             vanishes when L is held out, and the method would be claiming
             credit for information it was handed.
  YIELD      do the marginal patterns FIND anything L's own history did not
             point at?

Reporting both matters because they can disagree: a method can retain
everything and still add nothing.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from harness import runner                                     # noqa: E402
from mining.taxonomy import BY_ID                              # noqa: E402
from mutators import formats as fmt                            # noqa: E402
from mutators.formats import MutatorUndefined                  # noqa: E402
from mutators.patterns import INTENSITIES, MUTATORS            # noqa: E402

TARGETS = {
    "parson":   "json", "cjson": "json", "jsmn": "json",
    "tomlc99":  "toml", "inih":  "ini",  "tinyxml2": "xml",
}
BUILD = ROOT / "build"
DERIVED = ROOT / "data" / "derived"


def instantiable(pid: str, spec) -> bool:
    try:
        MUTATORS[pid](spec, 8)
        return True
    except MutatorUndefined:
        return False
    except KeyError:
        return False


def exercise(binary: Path, spec, pids: set[str]) -> dict:
    """Run every instantiable pattern in the set; report crash signatures."""
    found, runs = {}, 0
    for pid in sorted(pids):
        make = MUTATORS[pid]
        for n in INTENSITIES:
            try:
                m = make(spec, n)
            except MutatorUndefined:
                break
            r = runner.run(binary, m.data, timeout_s=10.0)
            runs += 1
            if r.outcome.is_bug:
                found.setdefault(pid, set()).add(runner.signature(r) or "?")
    return {"runs": runs, "found": {k: sorted(v) for k, v in found.items()}}


def spearman(xs: list[float], ys: list[float]) -> float:
    """Rank correlation, written out because the study has no scipy dependency
    and n=6 does not justify adding one."""
    def rank(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
                j += 1
            avg = (i + j) / 2 + 1
            for k in range(i, j + 1):
                r[order[k]] = avg
            i = j + 1
        return r
    rx, ry = rank(xs), rank(ys)
    n = len(xs)
    mx, my = sum(rx) / n, sum(ry) / n
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    den = (sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry)) ** 0.5
    return num / den if den else 0.0


def main() -> int:
    att_data = json.loads((DERIVED / "attestation.json").read_text(encoding="utf-8"))
    att = {k: set(v) for k, v in att_data["attestation"].items()}
    totals = att_data["per_library_total"]

    report, rows = {}, []
    for tid, fname in TARGETS.items():
        binary = BUILD / tid
        if not binary.exists():
            continue
        spec = fmt.BY_NAME[fname]

        own = {p for p, libs in att.items() if tid in libs and instantiable(p, spec)}
        transferred = {p for p, libs in att.items()
                       if (libs - {tid}) and instantiable(p, spec)}
        marginal = transferred - own
        lost = own - transferred          # attested ONLY by the held-out library

        res_own = exercise(binary, spec, own)
        res_marg = exercise(binary, spec, marginal)

        report[tid] = dict(
            format=fname, reports=totals[tid],
            own=sorted(own), transferred=sorted(transferred),
            marginal=sorted(marginal), lost_to_holdout=sorted(lost),
            own_result=res_own, marginal_result=res_marg,
        )
        rows.append((tid, totals[tid], len(own), len(transferred), len(marginal),
                     len(lost), len(res_own["found"]), len(res_marg["found"])))

    print(f"{'target':<10}{'reports':>8}{'own':>5}{'transf':>7}{'marg':>6}"
          f"{'lost':>6}{'own-finds':>10}{'marg-finds':>11}")
    print("-" * 63)
    for r in rows:
        print(f"{r[0]:<10}{r[1]:>8}{r[2]:>5}{r[3]:>7}{r[4]:>6}{r[5]:>6}{r[6]:>10}{r[7]:>11}")

    hist = [float(r[1]) for r in rows]
    marg = [float(r[4]) for r in rows]
    rho = spearman(hist, marg)
    total_lost = sum(r[5] for r in rows)

    print(f"\nRETENTION  patterns lost to hold-out, summed over targets: {total_lost}")
    print(f"YIELD      Spearman rho(history size, marginal patterns) = {rho:+.3f}  (n={len(rows)})")

    print("\ncrashes, by which set contained the pattern:")
    for tid, d in report.items():
        o = d["own_result"]["found"]
        m = d["marginal_result"]["found"]
        if o or m:
            for pid, sigs in o.items():
                print(f"  {tid:<9} own       {pid:<28} {len(sigs)} sig(s)")
            for pid, sigs in m.items():
                print(f"  {tid:<9} marginal  {pid:<28} {len(sigs)} sig(s)")
        else:
            print(f"  {tid:<9} (no crashes from either set)")

    (DERIVED / "leave_one_out.json").write_text(
        json.dumps(dict(per_target=report, spearman_history_vs_marginal=rho,
                        patterns_lost_to_holdout=total_lost), indent=1),
        encoding="utf-8")
    print(f"\nwrote data/derived/leave_one_out.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
