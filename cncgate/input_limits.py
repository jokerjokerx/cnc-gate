"""Bounded UTF-8 program-file loading for local analysis entry points."""

from __future__ import annotations

import codecs
from pathlib import Path

from cncgate.domain import AnalysisLimits


class InputBudgetExceeded(ValueError):
    """A raw source file exceeds the local analysis input budget."""


def read_program_text(path: Path, *, max_bytes: int = AnalysisLimits().max_bytes) -> str:
    """Read at most the raw byte limit plus a possible UTF-8 BOM.

    Bounds file I/O before decoding; CRLF counts as two raw bytes. Preserve
    legacy UTF-8-sig and universal-newline behavior after the bounded read.
    Never treat a truncated file as a successfully read program.
    """
    if type(max_bytes) is not int or max_bytes < 0:
        raise ValueError("Invalid program byte limit.")
    if not path.is_file():
        raise OSError("Program input must be a regular file.")
    with path.open("rb") as source:
        # Read one byte beyond the largest permitted representation to detect
        # oversize inputs without loading their full contents.
        data = source.read(max_bytes + len(codecs.BOM_UTF8) + 1)
    data = data.removeprefix(codecs.BOM_UTF8)
    if len(data) > max_bytes:
        raise InputBudgetExceeded("Program exceeds the raw UTF-8 input byte budget.")
    text = data.decode("utf-8", errors="strict")
    return text.replace("\r\n", "\n").replace("\r", "\n")
