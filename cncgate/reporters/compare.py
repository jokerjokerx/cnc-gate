"""Compare saved offline reports by severity and rule, not by source line."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import NamedTuple


class ReportError(ValueError):
    """An input could not be read as a consistent CNC-Gate diagnostic report."""


class RuleChange(NamedTuple):
    severity: str
    rule_id: str
    before: int
    after: int

    @property
    def delta(self) -> int:
        return self.after - self.before


def _counts(path: Path) -> Counter[tuple[str, str]]:
    try:
        report = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RecursionError) as exc:
        raise ReportError(f"{path}: cannot read report: {exc}") from exc
    if not isinstance(report, dict) or not isinstance(report.get("summary"), dict):
        raise ReportError(f"{path}: expected a CNC-Gate JSON report with a summary")
    diagnostics = report.get("diagnostics")
    if not isinstance(diagnostics, list):
        raise ReportError(f"{path}: expected a diagnostics list")

    counts = Counter()
    totals = Counter()
    for index, item in enumerate(diagnostics):
        if not isinstance(item, dict):
            raise ReportError(f"{path}: diagnostics[{index}] must be an object")
        severity, rule = item.get("severity"), item.get("rule_id")
        if severity not in ("ERROR", "WARNING"):
            raise ReportError(f"{path}: diagnostics[{index}] has an invalid severity")
        if not isinstance(rule, str) or not rule.strip() or not rule.isprintable():
            raise ReportError(f"{path}: diagnostics[{index}] has an invalid rule_id")
        counts[severity, rule] += 1
        totals[severity] += 1

    for severity, field in (("ERROR", "errors"), ("WARNING", "warnings")):
        reported = report["summary"].get(field)
        if type(reported) is not int or reported != totals[severity]:
            raise ReportError(f"{path}: summary.{field} must match the diagnostics count")
    return counts


def compare_reports(baseline: Path, candidate: Path) -> list[RuleChange]:
    before, after = _counts(baseline), _counts(candidate)
    return [
        RuleChange(severity, rule, before[severity, rule], after[severity, rule])
        for severity, rule in sorted(before.keys() | after.keys())
        if before[severity, rule] != after[severity, rule]
    ]


def format_changes(changes: list[RuleChange], output_format: str) -> str:
    if output_format == "json":
        return json.dumps(
            {
                "has_increases": any(c.delta > 0 for c in changes),
                "changes": [dict(c._asdict(), delta=c.delta) for c in changes],
            },
            indent=2,
        )
    if not changes:
        return "No rule counts changed."
    return "\n".join(
        f"{c.severity} {c.rule_id}: {c.before} -> {c.after} ({c.delta:+d})" for c in changes
    )
