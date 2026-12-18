"""Multi-dialect G-code lexer and parser."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

SUPPORTED_DIALECTS = ("fanuc", "siemens840d", "haas", "linuxcnc", "grbl")

_WORD_RE = re.compile(r"([A-Za-z])\s*([-+]?(?:\d+\.?\d*|\.\d+))")
_PAREN_COMMENT_RE = re.compile(r"\([^)]*\)")


@dataclass
class GCodeWord:
    letter: str
    value: float
    raw: str

    @property
    def exact_int(self) -> int | None:
        """Return integer value only if the word has no fractional part."""
        if self.value.is_integer():
            return int(self.value)
        return None


@dataclass
class GCodeLine:
    line_number: int
    raw_text: str
    words: list[GCodeWord] = field(default_factory=list)
    block_number: int | None = None
    comment: str = ""
    is_program_delimiter: bool = False
    unparsed_tokens: list[str] = field(default_factory=list)

    def get_words(self, letter: str) -> list[GCodeWord]:
        target = letter.upper()
        return [w for w in self.words if w.letter == target]

    def get_value(self, letter: str) -> float | None:
        matches = self.get_words(letter)
        return matches[-1].value if matches else None

    def has_code(self, letter: str, value: float) -> bool:
        target = letter.upper()
        return any(w.letter == target and w.value == value for w in self.words)

    def to_dict(self) -> dict[str, object]:
        return {
            "line_number": self.line_number,
            "raw_text": self.raw_text,
            "block_number": self.block_number,
            "words": [{"letter": w.letter, "value": w.value} for w in self.words],
            "unparsed_tokens": self.unparsed_tokens,
        }


def _strip_comments(line: str) -> tuple[str, str]:
    comments: list[str] = []

    def _collect_paren(match: re.Match[str]) -> str:
        comments.append(match.group(0))
        return " "

    cleaned = _PAREN_COMMENT_RE.sub(_collect_paren, line)
    if ";" in cleaned:
        idx = cleaned.index(";")
        comments.append(cleaned[idx:])
        cleaned = cleaned[:idx]
    return cleaned.strip(), " ".join(comments).strip()


def parse_line(raw_line: str, line_number: int, dialect: str = "fanuc") -> GCodeLine:
    """Parse a single line of G-code into a GCodeLine AST node."""
    dialect = dialect.lower()
    if dialect not in SUPPORTED_DIALECTS:
        raise ValueError(f"Unsupported dialect '{dialect}'. Supported: {SUPPORTED_DIALECTS}")

    stripped = raw_line.strip()
    if stripped.startswith("%"):
        return GCodeLine(line_number=line_number, raw_text=raw_line, is_program_delimiter=True)

    code_part, comment = _strip_comments(stripped)
    if not code_part:
        return GCodeLine(line_number=line_number, raw_text=raw_line, comment=comment)

    words: list[GCodeWord] = []
    block_number: int | None = None

    # Normalize Siemens 840D assignments like X=10.0 -> X10.0
    if dialect == "siemens840d":
        code_part = re.sub(r"([A-Za-z])\s*=\s*", r"\1", code_part)

    matched_spans: list[tuple[int, int]] = []
    for match in _WORD_RE.finditer(code_part):
        letter = match.group(1).upper()
        val = float(match.group(2))
        if not math.isfinite(val) or abs(val) > 1e30:
            continue
        matched_spans.append((match.start(), match.end()))
        if letter == "N" and block_number is None and not words:
            block_number = int(val)
            continue
        words.append(GCodeWord(letter=letter, value=val, raw=match.group(0)))

    # Check for unparsed non-whitespace tokens (e.g., X[450+50], #100, O0001)
    unparsed: list[str] = []
    last_end = 0
    for start, end in matched_spans:
        gap = code_part[last_end:start].strip()
        if gap:
            unparsed.append(gap)
        last_end = end
    tail = code_part[last_end:].strip()
    if tail:
        unparsed.append(tail)

    # Ignore standard Fanuc/Haas program number O0001
    unparsed = [tok for tok in unparsed if not re.fullmatch(r"O\d+", tok, re.IGNORECASE)]

    return GCodeLine(
        line_number=line_number,
        raw_text=raw_line,
        words=words,
        block_number=block_number,
        comment=comment,
        unparsed_tokens=unparsed,
    )


def parse_gcode(text: str, dialect: str = "fanuc") -> list[GCodeLine]:
    """Parse multi-line G-code text into a list of GCodeLine objects."""
    lines = text.splitlines()
    return [parse_line(line, idx + 1, dialect=dialect) for idx, line in enumerate(lines)]
