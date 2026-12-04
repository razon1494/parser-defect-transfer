"""One mutator per pre-registered defect pattern, written against FormatSpec.

Each mutator is written ONCE and instantiated per format. A mutator that asks
the format for vocabulary it lacks raises MutatorUndefined, which the evaluation
records as a result rather than an error -- see mutators/formats.py.

Inputs are produced as BYTES, not text. Some patterns (invalid UTF-8, interior
NULs) have no text representation, and every target reads bytes from stdin
anyway, so bytes is the honest type for the whole pipeline.

INTENSITY
---------
Structural patterns need a magnitude: how deep, how wide. Rather than guess one
value, each is generated at every level of INTENSITIES, so a target that caps
nesting at 2048 is distinguished from one with no cap at all -- which is exactly
the parson/tomlc99 difference this study started from.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from .formats import FormatSpec, MutatorUndefined

INTENSITIES: tuple[int, ...] = (8, 64, 512, 4096, 32768)
"""Spans realistic documents through to clearly pathological ones. The top end
is bounded by the harness's per-input timeout, not by politeness."""


@dataclass(frozen=True)
class Mutant:
    """One generated input, carrying the provenance needed to attribute a find."""

    pattern_id: str
    format_name: str
    data: bytes
    intensity: int | None = None
    params: dict = field(default_factory=dict)

    def __len__(self) -> int:
        return len(self.data)


def _enc(text: str) -> bytes:
    return text.encode("utf-8", errors="surrogateescape")


def _wrap(spec: FormatSpec, body: str) -> bytes:
    """Some formats cannot express a bare nested value at top level."""
    return _enc(spec.doc_prefix + body + spec.doc_suffix)


# --------------------------------------------------------------------------
# STRUCTURAL -- predicted to cross format families
# --------------------------------------------------------------------------

def unbounded_nesting(spec: FormatSpec, n: int) -> Mutant:
    """Depth far past anything real. The pattern that killed tomlc99."""
    open_d, close_d = spec.containers[0]
    body = open_d * n + close_d * n
    return Mutant("unbounded_nesting", spec.name, _wrap(spec, body), n)


def alternating_container_depth(spec: FormatSpec, n: int) -> Mutant:
    """Alternate container kinds so a guard on only one of two mutually
    recursive functions is bypassed. Undefined where the format has one kind."""
    if len(spec.containers) < 2:
        raise MutatorUndefined(f"{spec.name} has one container kind")
    a, b = spec.containers[0], spec.containers[1]
    opens = "".join((a[0] if i % 2 == 0 else b[0]) for i in range(n))
    closes = "".join((a[1] if i % 2 == 0 else b[1]) for i in reversed(range(n)))
    # A scalar at the innermost level is REQUIRED, not decorative. The second
    # container of a keyed format opens with a pair separator ({"k": in JSON,
    # {k= in TOML), so closing it immediately yields a key with no value --
    # invalid at depth 2 in every such format. An earlier version omitted this
    # and measured a nesting limit of 1 for parson, cJSON and tomlc99 alike,
    # which was the mutator being rejected, not a parser defence being found.
    # XML needs no scalar, which is why XML alone produced a plausible number
    # and the bug looked like a finding.
    return Mutant("alternating_container_depth", spec.name,
                  _wrap(spec, opens + spec.sample_scalar + closes), n)


def unclosed_container_eof(spec: FormatSpec, n: int) -> Mutant:
    """Input stops at maximum depth: drives the least-tested path, error
    recovery, at the deepest point on the stack."""
    open_d, _ = spec.containers[0]
    return Mutant("unclosed_container_eof", spec.name,
                  _wrap(spec, open_d * n), n)


def huge_sibling_count(spec: FormatSpec, n: int) -> Mutant:
    """Width rather than depth: exercises growth strategies and counters."""
    open_d, close_d = spec.containers[0]
    body = open_d + spec.sibling_sep.join([spec.sample_scalar] * n) + close_d
    return Mutant("huge_sibling_count", spec.name, _wrap(spec, body), n)


def empty_container_edge(spec: FormatSpec, n: int) -> Mutant:
    """Nested nothing. The degenerate case hand-written loops get wrong."""
    open_d, close_d = spec.containers[0]
    body = (open_d + close_d) * max(1, n // 8)
    return Mutant("empty_container_edge", spec.name, _wrap(spec, body), n)


# --------------------------------------------------------------------------
# LEXICAL -- predicted NOT to transfer
# --------------------------------------------------------------------------

def malformed_escape(spec: FormatSpec, n: int) -> Mutant:
    """Escape truncated at end of input, where the scanner reads past it."""
    quote = spec.require("quote")
    esc = spec.require("escape_prefix")
    uesc = spec.require("unicode_escape")
    body = quote + (esc * n) + uesc + "00"
    return Mutant("malformed_escape", spec.name, _enc(body), n)


def invalid_utf8_continuation(spec: FormatSpec, n: int) -> Mutant:
    """Lone continuation bytes and truncated runes inside a literal."""
    quote = spec.require("quote")
    raw = bytes([0x80, 0xBF]) * max(1, n // 4) + bytes([0xE2, 0x82])
    return Mutant("invalid_utf8_continuation", spec.name,
                  _enc(quote) + raw + _enc(quote), n)


def numeric_literal_edge(spec: FormatSpec, n: int) -> Mutant:
    """Digit runs and exponents past every fixed-width conversion."""
    if not spec.supports_numbers:
        raise MutatorUndefined(f"{spec.name} has no numeric type")
    body = "9" * n + "e" + "9" * min(n, 64)
    return Mutant("numeric_literal_edge", spec.name, _wrap(spec, body), n)


def unterminated_string(spec: FormatSpec, n: int) -> Mutant:
    """Opening quote, never closed."""
    quote = spec.require("quote")
    return Mutant("unterminated_string", spec.name,
                  _enc(quote + "a" * n), n)


def embedded_control_bytes(spec: FormatSpec, n: int) -> Mutant:
    """Interior NUL and C0 controls inside an otherwise valid literal."""
    quote = spec.require("quote")
    raw = bytes([0x00, 0x01, 0x07, 0x1B]) * max(1, n // 4)
    return Mutant("embedded_control_bytes", spec.name,
                  _enc(quote) + raw + _enc(quote), n)


# --------------------------------------------------------------------------
# SEMANTIC -- predicted to transfer within a format family only
# --------------------------------------------------------------------------

def duplicate_key(spec: FormatSpec, n: int) -> Mutant:
    """The same key repeated. Not gated on allows_duplicate_keys: where the
    format FORBIDS it (TOML) the error path is precisely what we want to hit."""
    open_d, close_d = spec.containers[-1]
    pair = spec.sample_key + spec.pair_sep + spec.sample_scalar
    body = open_d + spec.sibling_sep.join([pair] * max(2, n // 4)) + close_d
    return Mutant("duplicate_key", spec.name, _wrap(spec, body), n)


def type_redefinition(spec: FormatSpec, n: int) -> Mutant:
    """A name used as a scalar, then as a container."""
    if not spec.scalar_and_container_share_namespace:
        raise MutatorUndefined(f"{spec.name} separates the namespaces")
    open_d, close_d = spec.containers[0]
    k = spec.sample_key
    lines = []
    for _ in range(max(2, n // 8)):
        lines.append(k + spec.pair_sep + spec.sample_scalar)
        lines.append(k + spec.pair_sep + open_d + close_d)
    return Mutant("type_redefinition", spec.name, _enc("\n".join(lines)), n)


def declared_length_mismatch(spec: FormatSpec, n: int) -> Mutant:
    """A declared count disagreeing with the bytes that follow.

    No format in this corpus carries an explicit length prefix, so this is
    undefined everywhere. That is kept rather than deleted: the pattern was
    pre-registered, and silently dropping a prediction that turned out to be
    inapplicable is how a pre-registration stops meaning anything. It is
    reported as undefined-for-all, which is an honest finding about the
    taxonomy's fit to text formats.
    """
    raise MutatorUndefined(f"{spec.name} carries no explicit length prefix")


MUTATORS: dict[str, Callable[[FormatSpec, int], Mutant]] = {
    "unbounded_nesting": unbounded_nesting,
    "alternating_container_depth": alternating_container_depth,
    "unclosed_container_eof": unclosed_container_eof,
    "huge_sibling_count": huge_sibling_count,
    "empty_container_edge": empty_container_edge,
    "malformed_escape": malformed_escape,
    "invalid_utf8_continuation": invalid_utf8_continuation,
    "numeric_literal_edge": numeric_literal_edge,
    "unterminated_string": unterminated_string,
    "embedded_control_bytes": embedded_control_bytes,
    "duplicate_key": duplicate_key,
    "type_redefinition": type_redefinition,
    "declared_length_mismatch": declared_length_mismatch,
}


def applicability(spec: FormatSpec) -> dict[str, str | None]:
    """Which patterns can be expressed in this format, and why not when not."""
    out: dict[str, str | None] = {}
    for pid, fn in MUTATORS.items():
        try:
            fn(spec, 8)
            out[pid] = None
        except MutatorUndefined as exc:
            out[pid] = str(exc)
    return out
