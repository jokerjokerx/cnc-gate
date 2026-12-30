"""Compare saved offline reports by rule counts or individual findings."""

from __future__ import annotations

import codecs
import json
from collections import Counter
from pathlib import Path
from typing import NamedTuple

from cncgate.reporters.finding_diff import (
    FindingChangeSet,
    ReportError,
    comparison_coverage_note,
    comparison_provenance_note,
    diff_findings,
    is_redacted_report,
)
from cncgate.reporters.provenance import Provenance, valid_provenance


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


def _read_report(
    path: Path | dict[str, object], *, check_status: bool
) -> tuple[dict[str, object], Counter[tuple[str, str]], Provenance | None, int]:
    if isinstance(path, dict):
        # Batch creates this full local report in memory before any redaction.
        report = path
        path = "<in-memory candidate>"
    else:
        try:
            report = json.loads(_decode_report(path.read_bytes()), object_pairs_hook=_unique_object)
        except (OSError, ValueError, RecursionError) as exc:
            raise ReportError(f"{path}: cannot read report: {exc}") from exc
    if not isinstance(report, dict) or not isinstance(report.get("summary"), dict):
        raise ReportError(f"{path}: expected a CNC-Gate JSON report with a summary")
    report_schema = report.get("report_schema", 1)
    if type(report_schema) is not int or report_schema not in (1, 2):
        raise ReportError(f"{path}: unsupported report_schema {report_schema!r}")
    if report_schema == 2 and check_status:
        if is_redacted_report(report):
            raise ReportError(
                f"{path}: strict provenance requires full reports, not redacted/counts-only reports."
            )
        run_status = report.get("run_status")
        if run_status not in ("COMPLETED", "PARTIAL"):
            raise ReportError(
                f"{path}: cannot compare aborted or incomplete v2 report (run_status={run_status!r})"
            )
    diagnostics = report.get("diagnostics")
    if not isinstance(diagnostics, list):
        raise ReportError(f"{path}: expected a diagnostics list")

    counts: Counter[tuple[str, str]] = Counter()
    totals: Counter[str] = Counter()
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
    # Public v2 summaries, including older ones with embedded hashes, cannot
    # establish private profile/source identity. Legacy v1 contracts are unchanged.
    provenance = (
        None if report_schema == 2 and is_redacted_report(report) else report.get("provenance")
    )
    return report, counts, provenance, report_schema


def _load_and_validate_pair(
    baseline: Path,
    candidate: Path | dict[str, object],
    *,
    require_provenance: bool,
    finding_mode: bool = False,
) -> tuple[
    dict[str, object],
    dict[str, object],
    Counter[tuple[str, str]],
    Counter[tuple[str, str]],
    str | None,
]:
    base_report, before, base_info, base_schema = _read_report(
        baseline, check_status=require_provenance
    )
    cand_report, after, candidate_info, candidate_schema = _read_report(
        candidate, check_status=require_provenance
    )
    if base_schema != candidate_schema:
        raise ReportError(
            f"Cannot compare reports with different report schemas ({base_schema} vs {candidate_schema})."
        )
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
        note = (
            f"Provenance unknown for {missing}; manual review required."
            if finding_mode
            else f"Provenance unknown for {missing}; comparing rule counts only."
        )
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
        if (
            base_schema == 2
            and "ruleset_revision" in base_info
            and "ruleset_revision" in candidate_info
            and base_info["ruleset_revision"] != candidate_info["ruleset_revision"]
        ):
            differences.append(
                f"ruleset_revision ({base_info['ruleset_revision']} vs {candidate_info['ruleset_revision']})"
            )
        if differences:
            raise ReportError(
                f"Report provenance differs: {', '.join(differences)}. No comparison made."
            )
    if (
        base_schema == 2
        and not finding_mode
        and not (is_redacted_report(base_report) or is_redacted_report(cand_report))
    ):
        identity_note = comparison_provenance_note(base_report, cand_report)
        if require_provenance and identity_note:
            raise ReportError(identity_note)
        note = "; ".join(n for n in (note, identity_note) if n) or None
        coverage_note = comparison_coverage_note(base_report, cand_report)
        if require_provenance and coverage_note:
            raise ReportError(coverage_note)
        note = "; ".join(n for n in (note, coverage_note) if n) or None
    return base_report, cand_report, before, after, note


def compare_counts_with_evidence(
    baseline: Path, candidate: Path | dict[str, object], *, require_provenance: bool = False
) -> tuple[list[RuleChange], str | None, str | None]:
    """Counts plus evidence review notes for a policy consumer such as batch.

    The third value never changes the historic counts exit-code contract by itself.
    """
    base_report, cand_report, before, after, note = _load_and_validate_pair(
        baseline, candidate, require_provenance=require_provenance
    )
    changes = [
        RuleChange(severity, rule, before[severity, rule], after[severity, rule])
        for severity, rule in sorted(before.keys() | after.keys())
        if before[severity, rule] != after[severity, rule]
    ]
    coverage_note = comparison_coverage_note(base_report, cand_report)
    return changes, note, coverage_note


def compare_with_provenance(
    baseline: Path, candidate: Path, *, require_provenance: bool = False
) -> tuple[list[RuleChange], str | None]:
    # Counts-only output and default exit semantics remain backwards compatible.
    changes, note, _ = compare_counts_with_evidence(
        baseline, candidate, require_provenance=require_provenance
    )
    return changes, note


def compare_findings_with_provenance(
    baseline: Path, candidate: Path | dict[str, object], *, require_provenance: bool = False
) -> FindingChangeSet:
    base_report, cand_report, _, _, note = _load_and_validate_pair(
        baseline, candidate, require_provenance=require_provenance, finding_mode=True
    )
    return diff_findings(base_report, cand_report, provenance_note=note)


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
