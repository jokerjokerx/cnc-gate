"""Report v2 JSON formatters (full local and redacted shareable summary)."""

from __future__ import annotations

import json
from collections import Counter

from cncgate import __version__
from cncgate.dialects.parser import SUPPORTED_DIALECTS
from cncgate.service import CAPABILITY_REVISION, RULESET_REVISION, RunReportV2


def _v2_provenance(report: RunReportV2) -> dict[str, object]:
    return {
        **report.provenance,
        "ruleset_revision": report.ruleset_revision,
        "capability_revision": report.capability_revision,
        "input_text_sha256": report.input_text_sha256,
        "package_source_sha256": report.package_source_sha256,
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
    """Project onto public aggregate fields; no local identities or detailed coverage.

    The counts and classifications can still disclose business context. A shareable
    summary is not anonymization, nor does it establish comparable profile/input/build
    identities. In particular, an opaque-looking hash can be correlated or guessed.
    """
    counts = Counter((d.severity.value, d.rule_id) for d in report.result.diagnostics)
    profile = report.effective_profile
    coverage = report.coverage
    payload: dict[str, object] = {
        "report_schema": 2,
        "report_kind": "redacted_summary",
        "run_status": report.run_status.value,
        "gate_decision": report.gate_decision.value,
        "coverage": {
            "status": coverage.status.value,
            "total_lines": coverage.total_lines,
            "modeled_lines": coverage.modeled_lines,
            "unmodeled_blocks": coverage.unmodeled_blocks,
            "envelope_is_estimate": coverage.envelope_is_estimate,
        },
        "effective_profile": {
            "source": (
                profile.source
                if profile.source in ("explicit", "working_directory", "builtin_example")
                else "unknown"
            ),
            "strict_source": profile.strict_source,
            "dialect": profile.dialect if profile.dialect in SUPPORTED_DIALECTS else "unknown",
            "units": profile.units if profile.units in ("mm", "inch") else "unknown",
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
        # Public labels only, deliberately not accepted as strict provenance.
        "public_context": {
            "checker_version": __version__,
            "ruleset_revision": RULESET_REVISION,
            "capability_revision": CAPABILITY_REVISION,
        },
    }
    return json.dumps(payload, indent=2, ensure_ascii=False)
