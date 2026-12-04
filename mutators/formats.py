"""Surface syntax of each format, as the little a structural mutator needs.

THE POINT OF THIS FILE
----------------------
"Transfer" has to mean something mechanical or the study measures nothing. Here
it means this: a defect pattern is written ONCE, against the abstract surface
below, and instantiated for any format that supplies the pieces it asks for.

A pattern that needs only ``container_open`` and ``container_close`` can be
instantiated for all five formats, so it is capable of crossing format families.
A pattern that needs ``escape_prefix`` cannot be instantiated for INI, because
INI has no escape syntax to name -- and that is not a gap in this file, it is
the hypothesis showing up in the type system.

So ``MutatorUndefined`` is a RESULT, not an error. Counting which patterns are
undefined for which formats is half the finding.
"""

from __future__ import annotations

from dataclasses import dataclass


class MutatorUndefined(Exception):
    """This pattern cannot be expressed in this format.

    Raised when a mutator asks the format for a piece of vocabulary it does not
    have. Evidence for the transfer hypothesis, so callers record it rather than
    treating it as a failure.
    """


@dataclass(frozen=True)
class FormatSpec:
    """Everything a mutator may ask of a format.

    Optional fields are ``None`` where the format genuinely lacks the construct.
    Nothing here describes any particular parser -- only the format -- so the
    same spec drives mutation against every library that claims to read it.
    """

    name: str
    extension: str

    # --- structural vocabulary: every format in the corpus has these ---
    containers: tuple[tuple[str, str], ...]
    """Ordered (open, close) delimiter pairs. Two entries means two container
    kinds, which is what `alternating_container_depth` needs."""

    sibling_sep: str
    pair_sep: str
    sample_key: str
    sample_scalar: str

    # --- lexical vocabulary: frequently absent, hence Optional ---
    quote: str | None = None
    escape_prefix: str | None = None
    unicode_escape: str | None = None
    comment_prefix: str | None = None
    supports_numbers: bool = True

    # --- semantic vocabulary ---
    allows_duplicate_keys: bool = True
    scalar_and_container_share_namespace: bool = False

    # --- wrapping: some formats cannot express a bare nested value ---
    doc_prefix: str = ""
    doc_suffix: str = ""

    def require(self, field: str) -> str:
        """Fetch a lexical field or declare the pattern undefined here."""
        value = getattr(self, field, None)
        if value is None:
            raise MutatorUndefined(f"{self.name} has no {field}")
        return value


JSON = FormatSpec(
    name="json",
    extension=".json",
    containers=(("[", "]"), ("{\"k\":", "}")),
    sibling_sep=",",
    pair_sep=":",
    sample_key="\"k\"",
    sample_scalar="1",
    quote="\"",
    escape_prefix="\\",
    unicode_escape="\\u",
    comment_prefix=None,          # JSON has no comments
    supports_numbers=True,
    allows_duplicate_keys=True,
    scalar_and_container_share_namespace=False,
)

TOML = FormatSpec(
    name="toml",
    extension=".toml",
    containers=(("[", "]"), ("{k=", "}")),
    sibling_sep=",",
    pair_sep="=",
    sample_key="k",
    sample_scalar="1",
    quote="\"",
    escape_prefix="\\",
    unicode_escape="\\u",
    comment_prefix="#",
    supports_numbers=True,
    allows_duplicate_keys=False,  # TOML forbids it; the error path is the target
    scalar_and_container_share_namespace=True,
    doc_prefix="v = ",
)

INI = FormatSpec(
    name="ini",
    extension=".ini",
    containers=(("[", "]"),),     # sections only: no nesting in the grammar
    sibling_sep="\n",
    pair_sep="=",
    sample_key="k",
    sample_scalar="1",
    quote=None,                   # unquoted values are the norm
    escape_prefix=None,           # no escape syntax at all
    unicode_escape=None,
    comment_prefix=";",
    supports_numbers=False,       # everything is a string
    allows_duplicate_keys=True,
    scalar_and_container_share_namespace=False,
)

YAML = FormatSpec(
    name="yaml",
    extension=".yaml",
    containers=(("[", "]"), ("{k: ", "}")),
    sibling_sep=",",
    pair_sep=":",
    sample_key="k",
    sample_scalar="1",
    quote="\"",
    escape_prefix="\\",
    unicode_escape="\\u",
    comment_prefix="#",
    supports_numbers=True,
    allows_duplicate_keys=True,
    scalar_and_container_share_namespace=True,
)

XML = FormatSpec(
    name="xml",
    extension=".xml",
    containers=(("<a>", "</a>"), ("<b>", "</b>")),
    sibling_sep="",
    pair_sep="=",
    sample_key="k",
    sample_scalar="x",
    quote="\"",
    escape_prefix="&",            # entity references
    unicode_escape="&#x",
    comment_prefix="<!--",
    supports_numbers=False,
    allows_duplicate_keys=True,
    scalar_and_container_share_namespace=False,
)

ALL_FORMATS: tuple[FormatSpec, ...] = (JSON, TOML, INI, YAML, XML)
BY_NAME: dict[str, FormatSpec] = {f.name: f for f in ALL_FORMATS}
