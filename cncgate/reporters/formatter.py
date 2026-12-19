"""Output formatters for CNC-Gate validation results."""

from __future__ import annotations

import json
from collections import Counter

from cncgate import __version__
from cncgate.reporters.provenance import Provenance
from cncgate.rules.engine import Severity, ValidationResult


def format_json(result: ValidationResult, *, provenance: Provenance | None = None) -> str:
    """Format ValidationResult as pretty-printed JSON."""
    report = result.to_dict()
    if provenance is not None:
        report["provenance"] = provenance
    return json.dumps(report, indent=2, ensure_ascii=False)


def format_counts_json(result: ValidationResult, *, provenance: Provenance) -> str:
    """Write only the data needed for strict comparison, in a stable order."""
    counts = Counter((d.severity.value, d.rule_id) for d in result.diagnostics)
    report = {
        "summary": {
            "errors": result.error_count,
            "warnings": result.warning_count,
            "exit_code": result.exit_code,
        },
        # Keep one minimal entry per finding for compatibility with saved-report readers.
        "diagnostics": [
            {"severity": severity, "rule_id": rule_id}
            for (severity, rule_id), count in sorted(counts.items())
            for _ in range(count)
        ],
        "provenance": provenance,
    }
    return json.dumps(report, indent=2, ensure_ascii=False)


def format_sarif(result: ValidationResult, target_file: str = "program.nc") -> str:
    """Format ValidationResult as SARIF v2.1.0 for GitHub Code Scanning / CI."""
    uri = target_file.replace("\\", "/")
    sarif_results = []
    for d in result.diagnostics:
        level = "error" if d.severity == Severity.ERROR else "warning"
        sarif_results.append(
            {
                "ruleId": d.rule_id,
                "level": level,
                "message": {"text": f"{d.message} Suggestion: {d.suggestion}".strip()},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": uri},
                            "region": {"startLine": d.line},
                        }
                    }
                ],
            }
        )

    sarif: dict[str, object] = {
        "$schema": "https://raw.githubusercontent.com/oasis-tcs/sarif-spec/master/Schemata/sarif-schema-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "CNC-Gate",
                        "version": __version__,
                        "informationUri": "https://github.com/jokerjokerx/cnc-gate",
                    }
                },
                "results": sarif_results,
            }
        ],
    }
    return json.dumps(sarif, indent=2, ensure_ascii=False)


def format_text(result: ValidationResult, target_file: str = "program.nc") -> str:
    """Format ValidationResult for human-readable terminal output."""
    lines = [
        f"CNC-Gate Report: {target_file}",
        f"Lines: {result.total_lines} | Errors: {result.error_count} | Warnings: {result.warning_count}",
    ]
    if result.tools_used:
        lines.append(f"Tools: {', '.join(f'T{t}' for t in result.tools_used)}")
    lines.append(f"Est. Cut Time: {result.estimated_cut_time_min:.2f} min")
    lines.append("-" * 60)

    if not result.diagnostics:
        lines.append("No diagnostics from the configured static checks.")
        return "\n".join(lines)

    for d in result.diagnostics:
        lines.append(f"[{d.severity.value}] Line {d.line} ({d.rule_id}): {d.message}")
        if d.raw_line.strip():
            lines.append(f"  Code: {d.raw_line.strip()}")
        if d.suggestion:
            lines.append(f"  Fix : {d.suggestion}")
    return "\n".join(lines)
