"""Lightweight MCP Server exposing CNC-Gate static linting & estimation tools."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from cncgate.config import GateConfig
from cncgate.dialects.parser import parse_gcode
from cncgate.domain import AnalysisLimits
from cncgate.service import RunReportV2, analyze_gcode

_FORBIDDEN_CONFIG_PATH_RESPONSE: dict[str, Any] = {
    "error_code": "ERR_MCP_CONFIG_PATH_FORBIDDEN",
    "run_status": "ABORTED_CONFIG_ERROR",
    "gate_decision": "ERROR",
    "message": "Direct config_path is disabled in MCP mode; select a pre-registered profile_id.",
}


@dataclass
class MCPProfileRegistry:
    """In-memory registry of pre-approved machine profiles for MCP tool calls."""

    profiles: dict[str, GateConfig] = field(
        default_factory=lambda: {"builtin_example": GateConfig()}
    )
    default_profile_id: str = "builtin_example"

    def resolve(self, profile_id: str | None = None) -> tuple[str, GateConfig] | dict[str, Any]:
        target_id = profile_id if profile_id is not None else self.default_profile_id
        if target_id not in self.profiles:
            return {
                "error_code": "ERR_MCP_UNKNOWN_PROFILE",
                "run_status": "ABORTED_CONFIG_ERROR",
                "gate_decision": "ERROR",
                "message": f"Unknown profile_id '{target_id}'.",
            }
        return target_id, self.profiles[target_id]


def _resolve_registry(
    profiles: dict[str, GateConfig] | None,
    default_profile_id: str,
) -> MCPProfileRegistry:
    if profiles is None:
        return MCPProfileRegistry(default_profile_id=default_profile_id)
    merged = dict(profiles)
    if "builtin_example" not in merged and default_profile_id == "builtin_example":
        merged["builtin_example"] = GateConfig()
    return MCPProfileRegistry(profiles=merged, default_profile_id=default_profile_id)


def _v2_metadata(report: RunReportV2) -> dict[str, Any]:
    return {
        "run_status": report.run_status.value,
        "gate_decision": report.gate_decision.value,
        "coverage": report.coverage.to_dict(),
        "effective_profile": report.effective_profile.to_dict(),
        "provenance": {
            **report.provenance,
            "ruleset_revision": report.ruleset_revision,
            "capability_revision": report.capability_revision,
        },
    }


def _run_analysis(
    gcode: str,
    dialect: str | None,
    config_path: str | None,
    profile_id: str | None,
    profiles: dict[str, GateConfig] | None,
    default_profile_id: str,
    limits: AnalysisLimits | None,
) -> tuple[str, GateConfig, RunReportV2] | dict[str, Any]:
    if config_path is not None:
        return dict(_FORBIDDEN_CONFIG_PATH_RESPONSE)

    registry = _resolve_registry(profiles, default_profile_id)
    resolved = registry.resolve(profile_id)
    if isinstance(resolved, dict):
        return resolved

    resolved_id, cfg = resolved
    is_builtin = resolved_id == "builtin_example"
    clamped_limits = AnalysisLimits.clamp(limits)
    report = analyze_gcode(
        gcode,
        dialect=dialect,
        config=cfg,
        profile_source="builtin_example" if is_builtin else "explicit",
        strict_source=not is_builtin,
        profile_id=resolved_id,
        limits=clamped_limits,
    )
    return resolved_id, cfg, report


def cncgate_validate(
    gcode: str,
    dialect: str | None = None,
    config_path: str | None = None,
    *,
    profile_id: str | None = None,
    profiles: dict[str, GateConfig] | None = None,
    default_profile_id: str = "builtin_example",
    limits: AnalysisLimits | None = None,
) -> dict[str, Any]:
    """Validate G-code and return structured diagnostics with Report v2 metadata."""
    outcome = _run_analysis(
        gcode, dialect, config_path, profile_id, profiles, default_profile_id, limits
    )
    if isinstance(outcome, dict):
        return outcome
    _, _, report = outcome
    payload = report.result.to_dict()
    payload.update(_v2_metadata(report))
    return payload


def cncgate_simulate_trace(
    gcode: str,
    dialect: str | None = None,
    config_path: str | None = None,
    *,
    profile_id: str | None = None,
    profiles: dict[str, GateConfig] | None = None,
    default_profile_id: str = "builtin_example",
    limits: AnalysisLimits | None = None,
) -> dict[str, Any]:
    """Compute static modeled axis envelope, cut time, tool list, and Report v2 metadata."""
    outcome = _run_analysis(
        gcode, dialect, config_path, profile_id, profiles, default_profile_id, limits
    )
    if isinstance(outcome, dict):
        return outcome
    _, _, report = outcome
    result = report.result
    payload: dict[str, Any] = {
        "total_lines": result.total_lines,
        "envelope": result.envelope,
        "tools_used": result.tools_used,
        "estimated_cut_time_min": round(result.estimated_cut_time_min, 3),
        "errors": result.error_count,
        "warnings": result.warning_count,
    }
    payload.update(_v2_metadata(report))
    return payload


def cncgate_suggest_fix(
    gcode: str,
    line_number: int,
    dialect: str | None = None,
    config_path: str | None = None,
    *,
    profile_id: str | None = None,
    profiles: dict[str, GateConfig] | None = None,
    default_profile_id: str = "builtin_example",
    limits: AnalysisLimits | None = None,
) -> dict[str, Any]:
    """Return deterministic review suggestions for diagnostics on a specific line."""
    outcome = _run_analysis(
        gcode, dialect, config_path, profile_id, profiles, default_profile_id, limits
    )
    if isinstance(outcome, dict):
        return outcome
    _, cfg, report = outcome
    active_dialect = (dialect or cfg.dialect).lower()
    raw_lines = gcode.splitlines()
    total_lines = report.result.total_lines or len(raw_lines)
    meta = _v2_metadata(report)

    if line_number < 1 or line_number > total_lines:
        return {
            "line": line_number,
            "error": f"Line number {line_number} is out of range (1..{total_lines}).",
            "suggestions": [],
            **meta,
        }

    line_diags = [d for d in report.result.diagnostics if d.line == line_number]
    parsed_lines = parse_gcode(gcode, dialect=active_dialect)
    raw_line = parsed_lines[line_number - 1].raw_text if line_number <= len(parsed_lines) else ""
    return {
        "line": line_number,
        "raw_line": raw_line.strip(),
        "suggestions": [
            {
                "rule_id": d.rule_id,
                "severity": d.severity.value,
                "message": d.message,
                "suggestion": d.suggestion,
            }
            for d in line_diags
        ],
        **meta,
    }


def create_mcp_server(
    profiles: dict[str, GateConfig] | None = None,
    default_profile_id: str = "builtin_example",
    limits: AnalysisLimits | None = None,
) -> Any:
    """Create and configure the MCP server instance (supports mcp 1.x and 2.x)."""
    server_cls: Any = None
    try:
        from mcp.server.fastmcp import FastMCP

        server_cls = FastMCP
    except ImportError:
        try:
            from mcp.server.mcpserver import MCPServer

            server_cls = MCPServer
        except ImportError as exc:
            raise RuntimeError(
                "The 'mcp' package is required to run cncgate-mcp. Install with: pip install cnc-gate[mcp]"
            ) from exc

    annotations: Any = None
    try:
        from mcp.types import ToolAnnotations

        annotations = ToolAnnotations.model_validate(
            {
                "readOnlyHint": True,
                "destructiveHint": False,
                "idempotentHint": True,
                "openWorldHint": False,
            }
        )
    except ImportError:
        annotations = None

    tool_kwargs: dict[str, Any] = {"annotations": annotations} if annotations is not None else {}
    server_limits = AnalysisLimits.clamp(limits)
    mcp = server_cls("cnc-gate")

    @mcp.tool(**tool_kwargs)
    def validate(
        gcode: str,
        dialect: str | None = None,
        profile_id: str | None = None,
        config_path: str | None = None,
    ) -> str:
        """Statically lint CNC G-code for travel limits, modal state, and selected cutter compensation rules within declared scope (no physical collision or machine-safety certification)."""
        return json.dumps(
            cncgate_validate(
                gcode,
                dialect,
                config_path,
                profile_id=profile_id,
                profiles=profiles,
                default_profile_id=default_profile_id,
                limits=server_limits,
            ),
            indent=2,
        )

    @mcp.tool(**tool_kwargs)
    def simulate_trace(
        gcode: str,
        dialect: str | None = None,
        profile_id: str | None = None,
        config_path: str | None = None,
    ) -> str:
        """Compute static modeled axis envelope, tools used, and estimated cut time (static estimation only, not physical machine simulation)."""
        return json.dumps(
            cncgate_simulate_trace(
                gcode,
                dialect,
                config_path,
                profile_id=profile_id,
                profiles=profiles,
                default_profile_id=default_profile_id,
                limits=server_limits,
            ),
            indent=2,
        )

    @mcp.tool(**tool_kwargs)
    def suggest_fix(
        gcode: str,
        line_number: int,
        dialect: str | None = None,
        profile_id: str | None = None,
        config_path: str | None = None,
    ) -> str:
        """Return deterministic review suggestions for diagnostics on a given G-code line (review guidance only; does not auto-apply edits or execute on machinery)."""
        return json.dumps(
            cncgate_suggest_fix(
                gcode,
                line_number,
                dialect,
                config_path,
                profile_id=profile_id,
                profiles=profiles,
                default_profile_id=default_profile_id,
                limits=server_limits,
            ),
            indent=2,
        )

    return mcp


def main() -> None:
    server = create_mcp_server()
    server.run()


if __name__ == "__main__":
    main()
