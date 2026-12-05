# Does bug-history guidance transfer to parsers with no bug history?

A study of whether defect patterns learned from projects that *have* a bug
history can steer a fuzzer against a project that has almost none.

## The question

IssueMut ([Liu, Qin, Legunsen & d'Amorim, MSR 2026][issuemut]) shows that
mutators mined from a project's bug history find compiler bugs a
state-of-the-art mutational fuzzer misses. It was evaluated on GCC and LLVM,
which between them carry two decades of reported bugs.

That is the unusual case. Most parsers deployed in production carry almost no
history at all. In the corpus here, libexpat has 919 fix commits and 95 crash
reports; **tomlc99 has 27 and 14**, and ships inside production software
regardless.

So the open question is not whether bug histories help. It is whether the help
**transfers** — whether patterns learned where history is abundant can be
pointed at a library that has none of its own.

## The hypothesis, pre-registered

Recorded in [`mining/taxonomy.py`](mining/taxonomy.py) and committed *before any
data was mined* (commit `38cf72e`), so the study cannot quietly become a story
about whatever the numbers turned out to be.

> Hand-written recursive-descent parsers share a **shape** but not a
> **vocabulary**. Structural defects come from the shape — recursion without a
> depth bound, containers left unclosed, counts that overflow — so they should
> cross even format families. Lexical defects come from the vocabulary —
> escapes, numeric literals, comment delimiters — so they should not.

Thirteen patterns, each carrying a prediction of `cross_format`,
`within_format` or `none`.

## Corpus

Ten hand-written C parsers across five formats, chosen to span a bug-history
gradient — the independent variable of the study.

| library | format | crash reports | fix commits | tier |
|---|---|---:|---:|---|
| libexpat | XML | 95 | 919 | rich |
| json-c | JSON | 133 | 382 | rich |
| jansson | JSON | 102 | 258 | rich |
| cJSON | JSON | 230 | 237 | rich |
| tinyxml2 | XML | 142 | 233 | rich |
| libyaml | YAML | 32 | 45 | mid |
| parson | JSON | 46 | 39 | poor |
| jsmn | JSON | 28 | 39 | poor |
| inih | INI | 21 | 37 | poor |
| **tomlc99** | **TOML** | **14** | **27** | **poor** |

## Method

1. **Mine** — 843 crash-related bug reports pulled from all ten histories
   (`mining/fetch_issues.py`).
2. **Label** — each report attributed to the pattern(s) it attests by
   conservative keyword rules kept visible in the source
   (`mining/label_reports.py`). Deliberately under-counts: a false positive
   would corrupt the leave-one-out split, a false negative only makes the
   result harder to obtain.
3. **Instantiate** — each pattern is written **once** against an abstract
   `FormatSpec` and instantiated per format (`mutators/`). This is what makes
   "transfer" mechanical: the pattern mined from JSON reports is the same code
   run against XML. A pattern that asks a format for vocabulary it lacks raises
   `MutatorUndefined`, which is recorded as a **result**, not an error.
4. **Probe** — targets are built under ASan + UBSan with
   `-fno-sanitize-recover=all` (`harness/`), then each is binary-searched for
   the largest nesting depth it accepts and classified by what happens past it
   (`evaluation/probe_limits.py`).

## Results

### Attestation: which histories evidence which pattern

`unbounded_nesting` is the only pattern attested in **all ten** libraries.
`declared_length_mismatch` is attested in none — and is also instantiable in no
format, since no text format here carries a length prefix. It is kept and
reported rather than deleted; dropping a pre-registered prediction that proved
inapplicable is how a pre-registration stops meaning anything.

| pattern | class | libraries | reports |
|---|---|---:|---:|
| unbounded_nesting | structural | **10** | 41 |
| unclosed_container_eof | structural | 9 | 27 |
| huge_sibling_count | structural | 8 | 27 |
| invalid_utf8_continuation | lexical | 9 | 43 |
| embedded_control_bytes | lexical | 9 | 32 |
| numeric_literal_edge | lexical | 8 | 44 |
| malformed_escape | lexical | 6 | 12 |
| alternating_container_depth | structural | 3 | 6 |
| empty_container_edge | structural | 3 | 7 |
| unterminated_string | lexical | 2 | 2 |
| type_redefinition | semantic | 2 | 2 |
| duplicate_key | semantic | 1 | 2 |
| declared_length_mismatch | semantic | **0** | 0 |

### Instantiability: which patterns can even be expressed per format

Structural patterns are instantiable in 24 of 25 format slots; lexical in 16 of
25. INI alone loses five lexical mutators, having no quote, no escape syntax and
no numeric type.

**This is the finding that complicates the hypothesis.** Lexical bugs are
widely *attested* — UTF-8 handling appears in nine of ten histories — but
narrowly *instantiable*. The barrier to transfer is therefore not that lexical
bugs are rare. It is that the format vocabulary needed to express them does not
exist everywhere. That distinction was not in the pre-registration.

### Defence profile: what the structural probe actually measures

Binary crash/no-crash throws away most of what a run knows. Five of six targets
did not crash on deep nesting, for three different reasons — and the reasons are
the result. Each target is binary-searched for the deepest input it accepts,
then classified by what happens one level past it.

| target | format | history | nesting | alternating | verdict |
|---|---|---|---:|---:|---|
| parson | JSON | poor | 2049 | 2048 | `GUARDED` |
| cJSON | JSON | rich | 1000 | 1000 | `GUARDED` |
| jsmn | JSON | poor | >65536 | >65536 | `NON_RECURSIVE` |
| **tomlc99** | **TOML** | **poor** | **23799** | **24923** | **`UNGUARDED`** |
| inih | INI | poor | 99\* | undefined | `GUARDED`\* |
| tinyxml2 | XML | rich | 498 | 498 | `GUARDED` |

**The headline.** One pattern, written once against an abstract format surface
and instantiated for four formats, correctly classified the defence posture of
every parser in the corpus and isolated the single unguarded one. It did not
need a bug history belonging to any of them. That is transfer, and it is the
thing the study set out to test.

**A negative result against my own prediction.** Every guarded parser guards
both the simple and the alternating form at an *identical* depth —
parson 2049/2048, cJSON 1000/1000, tinyxml2 498/498. The pre-registration
predicted `alternating_container_depth` could slip past a depth counter
maintained in only one of two mutually recursive functions. In this corpus no
such parser exists: the guards are on total depth. The pattern is instantiable
across formats and finds nothing the simpler pattern does not. Pre-registering
it is what makes that reportable instead of quietly dropped.

**\*inih's 99 is not a nesting defence.** INI has no nested containers, so the
probe's input is a long section name. `inih` defaults to `INI_MAX_LINE 200`,
and 99 brackets plus 99 closers is 198 characters — one step further exceeds
the line buffer. The number measures a line-length limit that happens to look
like a depth limit. It is reported because a transfer study that cannot tell
those apart would claim INI parsers are "guarded" against a defect their
grammar cannot express.

**`unclosed_container_eof` is not depth-probeable** and was removed from this
measurement. An unclosed container is invalid at every depth, so the acceptance
boundary is 0 for every target — a property of the pattern, not of the parser.
It needs a crash-based measurement instead.

### Leave-one-out: what borrowing costs, and what it buys

For each held-out target, three pattern sets intersected with what its format
can express: `own` (attested in its own history — what IssueMut pointed at that
library alone would have), `transferred` (attested in at least one *other*
library — the leave-one-out set), and `marginal` (what borrowing adds).

| target | reports | own | transferred | marginal | lost | own finds | marginal finds |
|---|---:|---:|---:|---:|---:|---:|---:|
| tomlc99 | 14 | 6 | 12 | 6 | **0** | **3** | 0 |
| inih | 21 | 2 | 5 | 3 | **0** | 0 | 0 |
| jsmn | 28 | 7 | 11 | 4 | **0** | 0 | 0 |
| parson | 46 | 6 | 11 | 5 | **0** | 0 | 0 |
| tinyxml2 | 142 | 8 | 10 | 2 | **0** | 0 | 0 |
| cJSON | 230 | 8 | 11 | 3 | **0** | 0 | 0 |

**Retention: transfer is free.** Zero patterns were lost to hold-out, summed
over all six targets. None of the six built targets was the sole attester of a
pattern it relied on, so every target's transferred set is a strict superset of
its own. (This is not a claim about the ten-library mining corpus as a whole:
`duplicate_key` is attested there by libexpat alone, and libexpat is not among
the six built targets. Retention is measured over the six.) A library with no
history of its own loses nothing by borrowing from the rest of this corpus.

**Breadth: the poorer the history, the more borrowing adds.**
Spearman rho(history size, marginal patterns) = **-0.609**, in the predicted
direction. With n=6 this cannot support a significance claim — it is a
direction, not a result.

**Yield: the marginal patterns found nothing.** Every crash in the corpus came
from `own`. tomlc99's three crash-producing patterns — `unbounded_nesting`,
`alternating_container_depth`, `unclosed_container_eof` — are all attested in
tomlc99's own fourteen-report history. Borrowing added six further patterns and
none of them crashed anything.

**So the honest summary is: cheap, broader, and in this corpus unproductive.**

Two readings, and the second is the more interesting one.

The deflationary reading is a power problem, and it is real: five of six
targets are correctly guarded, so *nothing* can crash them. The marginal-yield
metric had exactly one vulnerable target to work with. Zero finds out of one
opportunity is not evidence of anything, and this is the study's sharpest
limitation.

The substantive reading is about tomlc99 specifically. Its own history already
attested the defect class that breaks it. The information needed to predict
this bug was sitting in its own fourteen reports; what was missing was not
mining but a depth check. If that generalises, history-mined guidance is
limited less by how much history a project has than by whether anyone acted on
it — which is a different claim from the one this study set out to test, and
one it is not yet powered to make.

## What this does not claim

- **No new bugs are claimed.** The tomlc99 stack overflow reproduced here has
  been reported upstream before. The contribution is the transfer measurement,
  not the defect.
- **Labelling is keyword-based**, so attestation counts are a lower bound.
  LLM-assisted extraction, as IssueMut uses, is the obvious upgrade.
- **Six of ten libraries are built and probed** (the single-file ones).
  libexpat, libyaml, json-c and jansson need autotools or CMake builds and are
  mined but not yet fuzzed.
- The study measures **nesting defences** thoroughly and other patterns
  shallowly.
- **Only one target in the corpus is vulnerable**, so marginal yield is
  measured against a single opportunity. Building the four remaining libraries,
  and probing targets at historical pre-fix commits where bugs are known to
  have existed, is what would give this metric any power.

## Reproducing

```bash
python mining/fetch_issues.py      # 843 reports; needs an authenticated gh
python mining/label_reports.py     # attribution
bash harness/build_targets.sh      # clones + builds under ASan/UBSan (Linux)
python evaluation/probe_limits.py  # the defence profile
```

Target commits are not hardcoded: each clone records the SHA it resolved to in
`targets/<id>.sha`.

[issuemut]: https://arxiv.org/abs/2510.07834
