"""Finding-level report diffing with normalized anchors and ambiguity detection."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from dataclasses import dataclass
from typing import Literal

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
        return self.has_ambiguous or self.coverage_note is not None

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
            "changes": [c.to_dict() for c in self.changes],
        }


def _require_full_report(report: dict[str, object]) -> None:
    redaction = report.get("redaction")
    is_redacted = report.get("report_kind") == "redacted_summary" or (
        isinstance(redaction, dict) and redaction.get("mode") == "counts_only"
    )
    if is_redacted:
        raise ReportError(
            "Finding-level comparison requires full reports with diagnostic anchors; "
            "use --match counts for redacted/counts-only reports."
        )
    diagnostics = report.get("diagnostics", [])
    if isinstance(diagnostics, list):
        for item in diagnostics:
            if not isinstance(item, dict):
                continue
            raw_line = str(item.get("raw_line") or "").strip()
            message = str(item.get("message") or "").strip()
            if not raw_line and not message:
                raise ReportError(
                    "Finding-level comparison requires full reports with diagnostic anchors; "
                    "use --match counts for redacted/counts-only reports."
                )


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


def _coverage_note(base_report: dict[str, object], cand_report: dict[str, object]) -> str | None:
    notes: list[str] = []
    for label, rep in (("baseline", base_report), ("candidate", cand_report)):
        cov = rep.get("coverage")
        if isinstance(cov, dict) and cov.get("status") not in (None, "FULL"):
            notes.append(f"{label} coverage={cov.get('status')}")
    if notes:
        return f"Non-full coverage detected ({', '.join(notes)}); manual review required."
    return None


def diff_findings(
    base_report: dict[str, object],
    cand_report: dict[str, object],
    *,
    provenance_note: str | None = None,
) -> FindingChangeSet:
    """Compare individual diagnostics in two full JSON reports by (rule_id, anchor_key)."""
    _require_full_report(base_report)
    _require_full_report(cand_report)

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
        coverage_note=_coverage_note(base_report, cand_report),
        provenance_note=provenance_note,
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
    for c in selected:
        lines.append(f"[{c.status.upper()}] {c.rule_id} ({c.anchor_key}): {c.reason}")
    return "\n".join(lines)
