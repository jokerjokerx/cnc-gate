"""Report v2 JSON formatters (full local and redacted shareable summary)."""

from __future__ import annotations

import json
from collections import Counter

from cncgate.service import RunReportV2


def _v2_provenance(report: RunReportV2) -> dict[str, object]:
    return {
        **report.provenance,
        "ruleset_revision": report.ruleset_revision,
        "capability_revision": report.capability_revision,
    }


def format_v2_json(report: RunReportV2) -> str:
    """Format RunReportV2 as full local JSON (non-redacted)."""
    result_dict = report.result.to_dict()
    payload: dict[str, object] = {
        "report_schema": 2,
        "report_kind": "local_full",
        "run_status": report.run_status.value,
        "gate_decision": report.gate_decision.value,
        "coverage": report.coverage.to_dict(),
        "effective_profile": report.effective_profile.to_dict(),
        "summary": result_dict["summary"],
        "diagnostics": result_dict["diagnostics"],
        "redaction": {"mode": "local_full", "shareable": False},
        "provenance": _v2_provenance(report),
    }
    return json.dumps(payload, indent=2, ensure_ascii=False)


def format_v2_redacted_json(report: RunReportV2) -> str:
    """Format RunReportV2 as a redacted, shareable JSON summary."""
    counts = Counter((d.severity.value, d.rule_id) for d in report.result.diagnostics)
    profile = report.effective_profile
    payload: dict[str, object] = {
        "report_schema": 2,
        "report_kind": "redacted_summary",
        "run_status": report.run_status.value,
        "gate_decision": report.gate_decision.value,
        "coverage": report.coverage.to_dict(),
        "effective_profile": {
            "source": profile.source,
            "strict_source": profile.strict_source,
            "dialect": profile.dialect,
            "units": profile.units,
            "config_sha256": profile.config_sha256,
            "profile_id": profile.profile_id,
        },
        "summary": {
            "errors": report.result.error_count,
            "warnings": report.result.warning_count,
            "exit_code": report.result.exit_code,
        },
        "diagnostics": [
            {"severity": severity, "rule_id": rule_id}
            for (severity, rule_id), count in sorted(counts.items())
            for _ in range(count)
        ],
        "redaction": {"mode": "counts_only", "shareable": True},
        "provenance": _v2_provenance(report),
    }
    return json.dumps(payload, indent=2, ensure_ascii=False)
