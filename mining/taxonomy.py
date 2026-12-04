"""Defect patterns mined from parser bug histories, and the transfer hypothesis.

WHY THIS FILE EXISTS
--------------------
IssueMut (Liu, Qin, Legunsen & d'Amorim, MSR 2026) shows that mutators mined
from a project's bug history find bugs a state-of-the-art mutational fuzzer
misses. It was evaluated on GCC and LLVM, which have two decades of reported
bugs. Most deployed parsers do not: tomlc99 has 27 fix commits to libexpat's
919, and is shipped in production software all the same.

So the open question is not whether bug histories help. It is whether the help
TRANSFERS -- whether patterns learned from projects that have a history can
steer a fuzzer against a project that has none.

THE HYPOTHESIS, PRE-REGISTERED
------------------------------
Every pattern below carries a ``transfers`` prediction, recorded BEFORE any
mining or fuzzing was run, so the study cannot quietly become a story about
whatever the numbers turned out to be. Git history is the timestamp.

The prediction rests on one claim: hand-written recursive-descent parsers share
a SHAPE but not a VOCABULARY.

  * STRUCTURAL defects come from the shape -- recursion without a depth bound,
    containers that can be left unclosed, counts that can overflow. Every parser
    in the corpus is a hand-written descent parser, so these should cross even
    format families (JSON -> XML).

  * LEXICAL defects come from the vocabulary -- escape sequences, numeric
    literal syntax, comment delimiters. These are defined by the format, so a
    pattern mined from JSON should be close to useless against INI.

  * SEMANTIC defects sit between the two: the rules are format-specific, but the
    failure modes (redefinition, aliasing, declared-vs-actual length) recur.
    Prediction is partial transfer, within a format family only.

A result in EITHER direction is reportable. If structural patterns do not
transfer, history-mined guidance is a rich-project luxury and the method's reach
is narrower than it looks. If they do, a history-poor library can borrow one.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class DefectClass(Enum):
    STRUCTURAL = "structural"
    LEXICAL = "lexical"
    SEMANTIC = "semantic"


class Transfer(Enum):
    """Pre-registered prediction for how far a pattern should carry."""

    CROSS_FORMAT = "cross_format"    # JSON-mined pattern should work on XML
    WITHIN_FORMAT = "within_format"  # should work on another JSON parser only
    NONE = "none"                    # should not transfer at all


@dataclass(frozen=True)
class DefectPattern:
    """One recurring way a hand-written parser gets input wrong.

    ``input_property`` is deliberately written as a property of the INPUT, not
    of the code. That is what makes a pattern mutator-able: a generator can be
    asked to produce inputs with the property without knowing anything about the
    target's source.
    """

    id: str
    defect_class: DefectClass
    summary: str
    input_property: str
    transfers: Transfer
    rationale: str


PATTERNS: tuple[DefectPattern, ...] = (
    # ---------------- STRUCTURAL: predicted to cross format families --------
    DefectPattern(
        id="unbounded_nesting",
        defect_class=DefectClass.STRUCTURAL,
        summary="Recursive descent with no depth cap exhausts the call stack.",
        input_property="nesting depth far beyond any realistic document",
        transfers=Transfer.CROSS_FORMAT,
        rationale=(
            "Observed directly: tomlc99 has no depth bound and dies on a few "
            "hundred nested brackets, while parson caps nesting at 2048 and "
            "survives. Same format family, opposite outcome, and the difference "
            "is one guard. Nothing about it is TOML-specific."
        ),
    ),
    DefectPattern(
        id="alternating_container_depth",
        defect_class=DefectClass.STRUCTURAL,
        summary="Mutually recursive container rules bypass a single-type depth guard.",
        input_property="deep nesting that alternates container kinds at each level",
        transfers=Transfer.CROSS_FORMAT,
        rationale=(
            "A depth counter incremented in only one of two mutually recursive "
            "functions is a guard that looks present and is not. Any format with "
            "two container kinds can express this."
        ),
    ),
    DefectPattern(
        id="unclosed_container_eof",
        defect_class=DefectClass.STRUCTURAL,
        summary="Input ends mid-structure; error path reads past the buffer.",
        input_property="truncation at maximum nesting depth, no closing delimiters",
        transfers=Transfer.CROSS_FORMAT,
        rationale=(
            "Error recovery is the least-tested path in every parser, and EOF "
            "mid-descent reaches it at maximum stack depth."
        ),
    ),
    DefectPattern(
        id="huge_sibling_count",
        defect_class=DefectClass.STRUCTURAL,
        summary="Element counts overflow or force pathological reallocation.",
        input_property="very wide containers: tens of thousands of siblings",
        transfers=Transfer.CROSS_FORMAT,
        rationale=(
            "Width is handled by growth strategies and counters, which are "
            "written in C the same way regardless of what is being counted."
        ),
    ),
    DefectPattern(
        id="empty_container_edge",
        defect_class=DefectClass.STRUCTURAL,
        summary="Empty or whitespace-only documents and containers.",
        input_property="empty document, empty container, container of empties",
        transfers=Transfer.CROSS_FORMAT,
        rationale=(
            "The degenerate case is the one hand-written loops get wrong, and "
            "'nothing here' exists in every format."
        ),
    ),

    # ---------------- LEXICAL: predicted NOT to transfer --------------------
    DefectPattern(
        id="malformed_escape",
        defect_class=DefectClass.LEXICAL,
        summary="Incomplete or invalid escape sequence at a buffer boundary.",
        input_property="truncated escape immediately before end of input",
        transfers=Transfer.NONE,
        rationale=(
            "Escape grammars are per-format and some formats in the corpus have "
            "none at all. A JSON \\u pattern says nothing about INI."
        ),
    ),
    DefectPattern(
        id="invalid_utf8_continuation",
        defect_class=DefectClass.LEXICAL,
        summary="Malformed multibyte sequences mishandled by byte-wise scanning.",
        input_property="lone continuation bytes, overlong encodings, truncated runes",
        transfers=Transfer.NONE,
        rationale=(
            "Depends on whether the parser decodes UTF-8 at all, which varies "
            "per library rather than per format."
        ),
    ),
    DefectPattern(
        id="numeric_literal_edge",
        defect_class=DefectClass.LEXICAL,
        summary="Numeric conversion overflows or misreads an extreme literal.",
        input_property="huge exponents, long digit runs, leading zeros, signs",
        transfers=Transfer.NONE,
        rationale=(
            "Number syntax differs sharply across the corpus; INI has no numeric "
            "type at all."
        ),
    ),
    DefectPattern(
        id="unterminated_string",
        defect_class=DefectClass.LEXICAL,
        summary="Quoted literal never closed before end of input.",
        input_property="opening quote with no matching close",
        transfers=Transfer.NONE,
        rationale=(
            "Quoting rules are format-defined; TOML alone has four string forms."
        ),
    ),
    DefectPattern(
        id="embedded_control_bytes",
        defect_class=DefectClass.LEXICAL,
        summary="NUL and control characters inside otherwise valid tokens.",
        input_property="interior NUL bytes and C0 controls within literals",
        transfers=Transfer.NONE,
        rationale=(
            "Whether an interior NUL is legal is a per-format decision, and it "
            "interacts with each library's own string representation."
        ),
    ),

    # ---------------- SEMANTIC: predicted to transfer within a format -------
    DefectPattern(
        id="duplicate_key",
        defect_class=DefectClass.SEMANTIC,
        summary="Same key defined twice; the loser is freed or leaked.",
        input_property="repeated keys at the same level, including at depth",
        transfers=Transfer.WITHIN_FORMAT,
        rationale=(
            "Every keyed format must decide what a redefinition means, but the "
            "decision and its cleanup path are per-format."
        ),
    ),
    DefectPattern(
        id="type_redefinition",
        defect_class=DefectClass.SEMANTIC,
        summary="A name used first as a scalar and then as a container.",
        input_property="key reused with a conflicting kind in the same document",
        transfers=Transfer.WITHIN_FORMAT,
        rationale=(
            "Requires a format where a name can denote either, which rules out "
            "most of the corpus outside TOML and YAML."
        ),
    ),
    DefectPattern(
        id="declared_length_mismatch",
        defect_class=DefectClass.SEMANTIC,
        summary="A declared size disagrees with the bytes that follow.",
        input_property="length or count prefix inconsistent with actual content",
        transfers=Transfer.WITHIN_FORMAT,
        rationale=(
            "Only some formats carry explicit counts, but where they do the "
            "trust-the-header bug is the same bug."
        ),
    ),
)

BY_ID: dict[str, DefectPattern] = {p.id: p for p in PATTERNS}


def patterns_for(defect_class: DefectClass) -> tuple[DefectPattern, ...]:
    return tuple(p for p in PATTERNS if p.defect_class is defect_class)


def prediction_table() -> str:
    """The pre-registered hypothesis, printable for the report."""
    rows = [f"{'pattern':<30} {'class':<11} {'predicted transfer':<14}"]
    rows.append("-" * 57)
    for p in PATTERNS:
        rows.append(f"{p.id:<30} {p.defect_class.value:<11} {p.transfers.value:<14}")
    return "\n".join(rows)


if __name__ == "__main__":
    print(prediction_table())
    print()
    for cls in DefectClass:
        print(f"{cls.value}: {len(patterns_for(cls))} patterns")
