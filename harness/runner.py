"""Run one input through a sanitizer-built target and classify how it ended.

Target-independent: any binary honouring the exit-code contract in
drivers/contract.h works.
"""

from __future__ import annotations

import os
import re
import subprocess
import time
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

DEFAULT_TIMEOUT_S = 10.0
REJECT_EXIT_CODE = 1

SANITIZER_ENV = {
    # Turn findings into SIGABRT. Without this ASan exits 1, which is exactly
    # the "cleanly rejected" code -- every memory bug would be misfiled as the
    # parser politely saying no.
    "ASAN_OPTIONS": ":".join([
        "abort_on_error=1", "symbolize=1",
        "detect_leaks=0",          # an allocating parser leaks on most inputs
        "allocator_may_return_null=1",
        "handle_segv=1",           # stack exhaustion arrives as SEGV
        "detect_stack_use_after_return=1",
    ]),
    "UBSAN_OPTIONS": ":".join([
        "halt_on_error=1", "print_stacktrace=1", "abort_on_error=1",
    ]),
}

SANITIZER_MARKERS = (
    "ERROR: AddressSanitizer", "ERROR: LeakSanitizer",
    "runtime error:", "SEGV on unknown address",
    "stack-overflow", "SUMMARY: UndefinedBehaviorSanitizer",
)


class Outcome(Enum):
    PARSED = "parsed"
    REJECTED = "rejected"
    CRASH = "crash"
    TIMEOUT = "timeout"
    HARNESS_ERROR = "harness_error"

    @property
    def is_bug(self) -> bool:
        return self in (Outcome.CRASH, Outcome.TIMEOUT)


@dataclass(frozen=True)
class RunResult:
    outcome: Outcome
    exit_code: int | None
    signal: int | None
    stderr: str
    duration_s: float


# Source paths in sanitizer frames contain spaces on this machine -- the project
# lives under "Spring 27 Applications". A \S+ path pattern silently produced
# empty frame lists and collapsed distinct bugs into one signature in an earlier
# project, so the path group is non-greedy and space-tolerant on purpose.
_FRAME = re.compile(r"#\d+\s+0x[0-9a-f]+\s+in\s+(?P<fn>[^\s]+)\s+(?P<src>.+?):\d+", re.M)
_VOLATILE = re.compile(r"\b\d+\b")


def run(binary: Path, data: bytes, timeout_s: float = DEFAULT_TIMEOUT_S) -> RunResult:
    env = {**os.environ, **SANITIZER_ENV}
    t0 = time.monotonic()
    try:
        p = subprocess.run([str(binary)], input=data, capture_output=True,
                           timeout=timeout_s, env=env, check=False)
    except subprocess.TimeoutExpired:
        return RunResult(Outcome.TIMEOUT, None, None, "", time.monotonic() - t0)

    dur = time.monotonic() - t0
    err = (p.stderr or b"").decode("utf-8", errors="replace")
    code, sig = (None, -p.returncode) if p.returncode < 0 else (p.returncode, None)

    # Sanitizer output outranks the exit code: a UB report that exited 0 is
    # still a bug and must not be scored as a successful parse.
    if any(m in err for m in SANITIZER_MARKERS) or sig is not None:
        out = Outcome.CRASH
    elif code == 0:
        out = Outcome.PARSED
    elif code == REJECT_EXIT_CODE:
        out = Outcome.REJECTED
    else:
        out = Outcome.HARNESS_ERROR
    return RunResult(out, code, sig, err, dur)


def signature(result: RunResult, depth: int = 5) -> str | None:
    """Stable identity for a crash: top frames with volatile numbers removed."""
    if not result.outcome.is_bug:
        return None
    if result.outcome is Outcome.TIMEOUT:
        return "timeout"
    frames = [m.group("fn") for m in _FRAME.finditer(result.stderr)][:depth]
    kind = "stack-overflow" if "stack-overflow" in result.stderr else "sanitizer"
    if not frames:
        return f"{kind}:unsymbolized"
    return kind + ":" + "|".join(_VOLATILE.sub("N", f) for f in frames)
