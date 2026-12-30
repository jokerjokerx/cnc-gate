"""Bound input admission before G-code tokenization or line-list allocation."""

from __future__ import annotations

import re
from dataclasses import dataclass

from cncgate.domain import AnalysisLimits, RunStatus

_LINE_BREAK = re.compile(r"\r\n|[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]")
_UTF8_CHUNK_CHARS = 32768


@dataclass(frozen=True)
class InputAdmission:
    total_lines: int = 0
    rejection: RunStatus | None = None
    rejected_line: int | None = None
    reason_code: str | None = None


def inspect_input(text: str, limits: AnalysisLimits) -> InputAdmission:
    """Count bounded UTF-8 bytes and exact splitlines() rows without building an AST.

    The byte check may reject without knowing the total lines. An accepted-size
    string is scanned for every separator so reported line totals are exact.
    Explicit internal limits may be larger than defaults (e.g. offline benchmarks);
    public callers choose their own caps before passing them here.
    """
    if any(
        type(value) is not int or value < 0
        for value in (limits.max_bytes, limits.max_lines, limits.max_diagnostics)
    ):
        return InputAdmission(
            rejection=RunStatus.ABORTED_CONFIG_ERROR,
            reason_code="ERR_INVALID_ANALYSIS_LIMITS",
        )
    if not isinstance(text, str):
        return InputAdmission(
            rejection=RunStatus.ABORTED_INPUT_ERROR,
            reason_code="ERR_INVALID_INPUT_TYPE",
        )

    over_bytes = InputAdmission(
        rejection=RunStatus.BUDGET_EXHAUSTED,
        reason_code="BUDGET_EXHAUSTED",
    )
    # UTF-8 always consumes at least one byte per code point. This avoids an
    # unnecessary copy of any obviously oversized request.
    if len(text) > limits.max_bytes:
        return over_bytes
    byte_count = 0
    try:
        for start in range(0, len(text), _UTF8_CHUNK_CHARS):
            byte_count += len(text[start : start + _UTF8_CHUNK_CHARS].encode("utf-8"))
            if byte_count > limits.max_bytes:
                return over_bytes
    except UnicodeEncodeError:
        return InputAdmission(
            rejection=RunStatus.ABORTED_INPUT_ERROR,
            reason_code="ERR_INVALID_UTF8_TEXT",
        )

    total_lines = 0
    last_end = 0
    for match in _LINE_BREAK.finditer(text):
        total_lines += 1
        last_end = match.end()
    if last_end < len(text):
        total_lines += 1
    if total_lines > limits.max_lines:
        return InputAdmission(
            total_lines=total_lines,
            rejection=RunStatus.BUDGET_EXHAUSTED,
            rejected_line=limits.max_lines + 1,
            reason_code="BUDGET_EXHAUSTED",
        )
    return InputAdmission(total_lines=total_lines)
