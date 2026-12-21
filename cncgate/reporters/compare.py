"""Compare saved offline reports by severity and rule, not by source line."""

from __future__ import annotations

import codecs
import json
from collections import Counter
from pathlib import Path
from typing import NamedTuple

from cncgate.reporters.provenance import Provenance, valid_provenance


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


def _unique_object(entries: list[tuple[str, object]]) -> dict[str, object]:
    """Reject ambiguous member names instead of relying on last-value wins."""
    result: dict[str, object] = {}
    for key, value in entries:
        if key in result:
            raise ReportError("duplicate JSON object key")
        result[key] = value
    return result


def _decode_report(raw: bytes) -> str:
    # Some shells archive stdout as UTF-16. Without a signature, keep strict UTF-8.
    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return raw.decode("utf-16")
    return raw.decode("utf-8-sig")


def _read(path: Path, *, check_status: bool) -> tuple[Counter[tuple[str, str]], Provenance | None]:
    try:
        report = json.loads(_decode_report(path.read_bytes()), object_pairs_hook=_unique_object)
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
    if check_status and "exit_code" in report["summary"]:
        status = report["summary"]["exit_code"]
        expected = 1 if totals["ERROR"] else (2 if totals["WARNING"] else 0)
        if type(status) is not int or status != expected:
            raise ReportError(f"{path}: summary.exit_code must be {expected} for these diagnostics")
    if "provenance" in report and not valid_provenance(report["provenance"]):
        raise ReportError(f"{path}: invalid or unsupported report provenance")
    return counts, report.get("provenance")


def compare_with_provenance(
    baseline: Path, candidate: Path, *, require_provenance: bool = False
) -> tuple[list[RuleChange], str | None]:
    before, base_info = _read(baseline, check_status=require_provenance)
    after, candidate_info = _read(candidate, check_status=require_provenance)
    note = None
    if base_info is None or candidate_info is None:
        missing = " and ".join(
            name
            for name, info in (("baseline", base_info), ("candidate", candidate_info))
            if info is None
        )
        if require_provenance:
            raise ReportError(
                f"Provenance required but missing for {missing}. "
                "Regenerate the affected reports with the same checker and profile."
            )
        note = f"Provenance unknown for {missing}; comparing rule counts only."
    else:
        differences = [
            (
                key
                if key == "config_sha256"
                else f"{key} ({base_info[key]} vs {candidate_info[key]})"
            )
            for key in ("checker_version", "dialect", "units", "config_sha256")
            if base_info[key] != candidate_info[key]
        ]
        if differences:
            raise ReportError(
                f"Report provenance differs: {', '.join(differences)}. No comparison made."
            )
    changes = [
        RuleChange(severity, rule, before[severity, rule], after[severity, rule])
        for severity, rule in sorted(before.keys() | after.keys())
        if before[severity, rule] != after[severity, rule]
    ]
    return changes, note


def compare_reports(baseline: Path, candidate: Path) -> list[RuleChange]:
    """Compare counts (use compare_with_provenance to also surface legacy-report notes)."""
    return compare_with_provenance(baseline, candidate)[0]


def format_changes(
    changes: list[RuleChange], output_format: str, *, increases_only: bool = False
) -> str:
    if increases_only:
        changes = [change for change in changes if change.delta > 0]
    if output_format == "json":
        return json.dumps(
            {
                "has_increases": any(c.delta > 0 for c in changes),
                "changes": [dict(c._asdict(), delta=c.delta) for c in changes],
            },
            indent=2,
        )
    if not changes:
        return "No rule counts increased." if increases_only else "No rule counts changed."
    return "\n".join(
        f"{c.severity} {c.rule_id}: {c.before} -> {c.after} ({c.delta:+d})" for c in changes
    )
