"""Finding-level report diffing with normalized anchors and ambiguity detection."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from dataclasses import dataclass
from typing import Literal

from cncgate.reporters.provenance import valid_provenance

_PAREN_COMMENT_RE = re.compile(r"\([^)]*\)")
_LEADING_N_RE = re.compile(r"^\s*N\d+\b", re.IGNORECASE)

ChangeStatus = Literal["unchanged", "new", "resolved", "modified", "ambiguous"]


class ReportError(ValueError):
    """An input could not be read as a consistent CNC-Gate diagnostic report."""


@dataclass
class FindingChange:
    """Single finding-level comparison entry between baseline and candidate reports."""

    status: ChangeStatus
    rule_id: str
    anchor_key: str
    before: dict[str, object] | None
    after: dict[str, object] | None
    reason: str

    def to_dict(self) -> dict[str, object]:
        return {
            "status": self.status,
            "rule_id": self.rule_id,
            "anchor_key": self.anchor_key,
            "before": self.before,
            "after": self.after,
            "reason": self.reason,
        }


@dataclass
class FindingChangeSet:
    """Structured result of comparing individual findings across two full reports."""

    changes: list[FindingChange]
    compare_schema: int = 2
    match_mode: str = "findings"
    coverage_note: str | None = None
    provenance_note: str | None = None
    anchor_note: str | None = None

    @property
    def has_new(self) -> bool:
        return any(c.status == "new" for c in self.changes)

    @property
    def has_modified(self) -> bool:
        return any(c.status == "modified" for c in self.changes)

    @property
    def has_ambiguous(self) -> bool:
        return any(c.status == "ambiguous" for c in self.changes)

    @property
    def has_resolved(self) -> bool:
        return any(c.status == "resolved" for c in self.changes)

    @property
    def review_required(self) -> bool:
        return (
            self.has_ambiguous
            or self.coverage_note is not None
            or self.provenance_note is not None
            or self.anchor_note is not None
        )

    @property
    def summary_counts(self) -> dict[str, int]:
        counts = {
            "unchanged": 0,
            "new": 0,
            "resolved": 0,
            "modified": 0,
            "ambiguous": 0,
        }
        for c in self.changes:
            counts[c.status] += 1
        return counts

    @property
    def exit_code(self) -> int:
        if self.has_new or self.has_modified or self.has_ambiguous or self.review_required:
            return 1
        return 0

    def to_dict(self) -> dict[str, object]:
        return {
            "compare_schema": self.compare_schema,
            "match_mode": self.match_mode,
            "exit_code": self.exit_code,
            "review_required": self.review_required,
            "summary_counts": self.summary_counts,
            "coverage_note": self.coverage_note,
            "provenance_note": self.provenance_note,
            "anchor_note": self.anchor_note,
            "changes": [c.to_dict() for c in self.changes],
        }


def is_redacted_report(report: dict[str, object]) -> bool:
    redaction = report.get("redaction")
    return report.get("report_kind") == "redacted_summary" or (
        isinstance(redaction, dict) and redaction.get("mode") == "counts_only"
    )


def _require_full_report(report: dict[str, object]) -> None:
    if is_redacted_report(report):
        raise ReportError(
            "Finding-level comparison requires full reports with diagnostic anchors; "
            "use --match counts for redacted/counts-only reports."
        )
    diagnostics = report.get("diagnostics")
    if not isinstance(diagnostics, list):
        raise ReportError("Finding-level comparison requires a diagnostics list.")
    for item in diagnostics:
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("rule_id"), str)
            or not item["rule_id"].strip()
            or item.get("severity") not in ("ERROR", "WARNING")
        ):
            raise ReportError("Invalid diagnostic in finding-level comparison.")
        raw_line = str(item.get("raw_line") or "").strip()
        message = str(item.get("message") or "").strip()
        if not raw_line and not message:
            raise ReportError(
                "Finding-level comparison requires full reports with diagnostic anchors; "
                "use --match counts for redacted/counts-only reports."
            )
    # The file-based CLI already checks the summary. Direct dictionary callers
    # must not be able to hide findings by clearing diagnostics alone.
    summary = report.get("summary")
    if isinstance(summary, dict):
        counts = {
            "errors": sum(item["severity"] == "ERROR" for item in diagnostics),
            "warnings": sum(item["severity"] == "WARNING" for item in diagnostics),
        }
        for key, expected in counts.items():
            if key in summary and (type(summary[key]) is not int or summary[key] != expected):
                raise ReportError(f"Summary {key} disagrees with diagnostic count.")
        if "exit_code" in summary:
            expected_exit = 1 if counts["errors"] else (2 if counts["warnings"] else 0)
            if type(summary["exit_code"]) is not int or summary["exit_code"] != expected_exit:
                raise ReportError("Summary exit_code disagrees with diagnostic count.")


def _finding_anchor(diag: dict[str, object]) -> str:
    raw = str(diag.get("raw_line") or "")
    no_paren = _PAREN_COMMENT_RE.sub(" ", raw)
    no_semi = no_paren.split(";", 1)[0]
    no_n = _LEADING_N_RE.sub("", no_semi)
    norm_code = " ".join(no_n.upper().split())
    if not norm_code:
        norm_code = " ".join(str(diag.get("message") or "").upper().split())

    modal = diag.get("modal_snapshot")
    if isinstance(modal, dict):
        wcs = modal.get("wcs", "")
        motion = modal.get("motion_mode", "")
        plane = modal.get("plane", "")
        tool = modal.get("tool_number", "")
        return f"{norm_code} | wcs={wcs} motion={motion} plane={plane} tool={tool}"
    return norm_code


def _compact_diag(diag: dict[str, object]) -> dict[str, object]:
    return {
        "severity": diag.get("severity"),
        "line": diag.get("line"),
        "message": diag.get("message"),
        "raw_line": diag.get("raw_line"),
    }


def comparison_coverage_note(
    base_report: dict[str, object], cand_report: dict[str, object]
) -> str | None:
    """Return a review reason, not a claim of coverage parity across different programs."""
    notes: list[str] = []
    for label, rep in (("baseline", base_report), ("candidate", cand_report)):
        if rep.get("run_status") != "COMPLETED":
            notes.append(f"{label} does not record a COMPLETED run")
        summary = rep.get("summary")
        summary_fields = (
            ("errors", "warnings", "exit_code")
            if rep.get("report_schema") == 2
            else ("errors", "warnings")
        )
        if not isinstance(summary, dict) or any(
            type(summary.get(field)) is not int for field in summary_fields
        ):
            notes.append(f"{label} summary evidence missing/incomplete")
        cov = rep.get("coverage")
        if not isinstance(cov, dict) or cov.get("status") != "FULL":
            notes.append(f"{label} coverage not established as FULL")
            continue
        total = cov.get("total_lines")
        modeled = cov.get("modeled_lines")
        unmodeled = cov.get("unmodeled_blocks")
        # Comment/empty/post-end lines are not modeled blocks, so modeled <= total,
        # not modeled == total. The other fields must substantiate FULL.
        if (
            type(total) is not int
            or type(modeled) is not int
            or type(unmodeled) is not int
            or not 0 <= modeled <= total
            or unmodeled != 0
            or "first_unmodeled_line" not in cov
            or cov["first_unmodeled_line"] is not None
            or cov.get("envelope_is_estimate") is not False
            or cov.get("not_evaluable") != []
            or (
                isinstance(summary, dict)
                and rep.get("report_schema") == 2
                and (type(summary.get("total_lines")) is not int or summary["total_lines"] != total)
            )
        ):
            notes.append(f"{label} FULL coverage evidence is missing or inconsistent")
    return f"{'; '.join(notes)}; manual review required." if notes else None


def comparison_provenance_note(
    base_report: dict[str, object], cand_report: dict[str, object]
) -> str | None:
    """Reject conflicting identity; surface incomplete local-v2 provenance as review.

    Input hashes describe individual programs and are intentionally not compared.
    A matching package digest is a consistency check, not a signature or attestation.
    """
    notes: list[str] = []
    left = base_report.get("provenance")
    right = cand_report.get("provenance")
    for label, info in (("baseline", left), ("candidate", right)):
        if info is None:
            notes.append(f"{label} provenance missing")
        elif not valid_provenance(info):
            raise ReportError(f"Invalid {label} provenance.")
    if isinstance(left, dict) and isinstance(right, dict):
        differences = [
            key
            for key in ("checker_version", "dialect", "units", "config_sha256")
            if left.get(key) != right.get(key)
        ]
        if differences:
            raise ReportError(f"Report provenance differs: {', '.join(differences)}.")

    v2 = base_report.get("report_schema") == 2 or cand_report.get("report_schema") == 2
    if v2:
        required = ("ruleset_revision", "capability_revision", "package_source_sha256")
        for label, rep, info in (
            ("baseline", base_report, left),
            ("candidate", cand_report, right),
        ):
            if rep.get("report_schema") != 2 or rep.get("report_kind") != "local_full":
                notes.append(f"{label} local-full v2 evidence missing")
            if not isinstance(info, dict):
                continue
            profile = rep.get("effective_profile")
            if not isinstance(profile, dict):
                notes.append(f"{label} effective profile missing")
            else:
                for key in ("dialect", "units", "config_sha256"):
                    if key not in profile:
                        notes.append(f"{label} effective profile missing {key}")
                    elif profile[key] != info.get(key):
                        raise ReportError(f"{label} profile/provenance disagree on {key}.")
            for key in (*required, "input_text_sha256"):
                value = info.get(key)
                if value is None:
                    notes.append(f"{label} provenance missing {key}")
                elif (
                    not isinstance(value, str)
                    or (
                        key in ("package_source_sha256", "input_text_sha256")
                        and re.fullmatch(r"[0-9a-f]{64}", value) is None
                    )
                    or not value.strip()
                ):
                    raise ReportError(f"Invalid {label} provenance {key}.")
        if isinstance(left, dict) and isinstance(right, dict):
            differences = [
                key
                for key in required
                if left.get(key) is not None
                and right.get(key) is not None
                and left[key] != right[key]
            ]
            if differences:
                raise ReportError(f"Report provenance differs: {', '.join(differences)}.")
    return f"{'; '.join(notes)}; manual review required." if notes else None


def _anchor_evidence_note(
    base_report: dict[str, object], cand_report: dict[str, object]
) -> str | None:
    """Missing source/modal context is matching uncertainty, not evidence of equality."""
    notes: list[str] = []
    for label, rep in (("baseline", base_report), ("candidate", cand_report)):
        if rep.get("report_schema") != 2:
            continue  # legacy reports independently require coverage review
        diagnostics = rep["diagnostics"]
        assert isinstance(diagnostics, list)  # already validated by _require_full_report
        for index, diag in enumerate(diagnostics):
            raw_line = diag.get("raw_line")
            modal = diag.get("modal_snapshot")
            if (
                not isinstance(raw_line, str)
                or not raw_line.strip()
                or type(diag.get("line")) is not int
                or diag["line"] <= 0
                or not isinstance(modal, dict)
                or any(
                    not isinstance(modal.get(key), str) or not modal[key].strip()
                    for key in ("wcs", "motion_mode", "plane")
                )
                or type(modal.get("tool_number")) is not int
            ):
                notes.append(f"{label} finding {index + 1} anchor evidence incomplete")
                # One reason per side is sufficient; keep review output bounded.
                break
    return f"{'; '.join(notes)}; manual review required." if notes else None


def diff_findings(
    base_report: dict[str, object],
    cand_report: dict[str, object],
    *,
    provenance_note: str | None = None,
) -> FindingChangeSet:
    """Compare individual diagnostics in two full JSON reports by (rule_id, anchor_key)."""
    _require_full_report(base_report)
    _require_full_report(cand_report)
    evidence_note = comparison_provenance_note(base_report, cand_report)
    notes = "; ".join(dict.fromkeys(n for n in (provenance_note, evidence_note) if n)) or None

    base_buckets: dict[tuple[str, str], list[dict[str, object]]] = defaultdict(list)
    cand_buckets: dict[tuple[str, str], list[dict[str, object]]] = defaultdict(list)

    for diag in base_report.get("diagnostics", []):  # type: ignore[union-attr]
        if isinstance(diag, dict):
            base_buckets[str(diag["rule_id"]), _finding_anchor(diag)].append(diag)

    for diag in cand_report.get("diagnostics", []):  # type: ignore[union-attr]
        if isinstance(diag, dict):
            cand_buckets[str(diag["rule_id"]), _finding_anchor(diag)].append(diag)

    changes: list[FindingChange] = []
    for key in sorted(base_buckets.keys() | cand_buckets.keys()):
        rule_id, anchor_key = key
        b_items = base_buckets.get(key, [])
        c_items = cand_buckets.get(key, [])

        if len(b_items) > 1 or len(c_items) > 1:
            max_len = max(len(b_items), len(c_items))
            for idx in range(max_len):
                b_obj = _compact_diag(b_items[idx]) if idx < len(b_items) else None
                c_obj = _compact_diag(c_items[idx]) if idx < len(c_items) else None
                changes.append(
                    FindingChange(
                        status="ambiguous",
                        rule_id=rule_id,
                        anchor_key=anchor_key,
                        before=b_obj,
                        after=c_obj,
                        reason=(
                            f"Multiple findings share anchor ({len(b_items)} baseline, "
                            f"{len(c_items)} candidate); cannot uniquely match."
                        ),
                    )
                )
            continue

        if b_items and c_items:
            b_diag = b_items[0]
            c_diag = c_items[0]
            same_sev = b_diag.get("severity") == c_diag.get("severity")
            same_msg = b_diag.get("message") == c_diag.get("message")
            if same_sev and same_msg:
                changes.append(
                    FindingChange(
                        status="unchanged",
                        rule_id=rule_id,
                        anchor_key=anchor_key,
                        before=_compact_diag(b_diag),
                        after=_compact_diag(c_diag),
                        reason="Finding matches across baseline and candidate.",
                    )
                )
            else:
                changes.append(
                    FindingChange(
                        status="modified",
                        rule_id=rule_id,
                        anchor_key=anchor_key,
                        before=_compact_diag(b_diag),
                        after=_compact_diag(c_diag),
                        reason="Finding severity or message changed at matching anchor.",
                    )
                )
        elif c_items:
            changes.append(
                FindingChange(
                    status="new",
                    rule_id=rule_id,
                    anchor_key=anchor_key,
                    before=None,
                    after=_compact_diag(c_items[0]),
                    reason="New static finding introduced in candidate.",
                )
            )
        else:
            changes.append(
                FindingChange(
                    status="resolved",
                    rule_id=rule_id,
                    anchor_key=anchor_key,
                    before=_compact_diag(b_items[0]),
                    after=None,
                    reason="Static finding no longer appears in candidate.",
                )
            )

    return FindingChangeSet(
        changes=changes,
        coverage_note=comparison_coverage_note(base_report, cand_report),
        provenance_note=notes,
        anchor_note=_anchor_evidence_note(base_report, cand_report),
    )


def format_finding_changes(
    changeset: FindingChangeSet,
    output_format: str,
    *,
    increases_only: bool = False,
) -> str:
    """Format a FindingChangeSet as JSON or concise human-readable text."""
    if output_format == "json":
        payload = changeset.to_dict()
        if increases_only:
            payload["changes"] = [
                c for c in changeset.changes if c.status in ("new", "modified", "ambiguous")
            ]
            payload["changes"] = [c.to_dict() for c in payload["changes"]]  # type: ignore[union-attr]
        return json.dumps(payload, indent=2)

    selected = (
        [c for c in changeset.changes if c.status in ("new", "modified", "ambiguous")]
        if increases_only
        else changeset.changes
    )
    counts = changeset.summary_counts
    lines = [
        (
            f"Finding diff: new={counts['new']} modified={counts['modified']} "
            f"ambiguous={counts['ambiguous']} resolved={counts['resolved']} "
            f"unchanged={counts['unchanged']} review_required={changeset.review_required}"
        )
    ]
    if changeset.coverage_note:
        lines.append(f"Coverage: {changeset.coverage_note}")
    if changeset.provenance_note:
        lines.append(f"Provenance: {changeset.provenance_note}")
    if changeset.anchor_note:
        lines.append(f"Anchors: {changeset.anchor_note}")
    for c in selected:
        lines.append(f"[{c.status.upper()}] {c.rule_id} ({c.anchor_key}): {c.reason}")
    return "\n".join(lines)
