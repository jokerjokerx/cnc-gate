"""Lightweight MCP Server exposing CNC-Gate static linting & estimation tools."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from cncgate.analysis_intake import inspect_input
from cncgate.config import GateConfig
from cncgate.dialects.parser import SUPPORTED_DIALECTS
from cncgate.domain import (
    AnalysisLimits,
    CoverageReport,
    CoverageStatus,
    EffectiveProfile,
    GateDecision,
    RunStatus,
)
from cncgate.mcp_redaction import diagnostic_view, envelope_view
from cncgate.reporters.provenance import make_provenance
from cncgate.rules.engine import ValidationResult
from cncgate.service import CAPABILITY_REVISION, RULESET_REVISION, RunReportV2, analyze_gcode

_FORBIDDEN_CONFIG_PATH_RESPONSE: dict[str, Any] = {
    "error_code": "ERR_MCP_CONFIG_PATH_FORBIDDEN",
    "run_status": "ABORTED_CONFIG_ERROR",
    "gate_decision": "ERROR",
    "message": "Direct config_path is disabled in MCP mode; select a pre-registered profile_id.",
}


# Local results contain computed geometry and profile metadata. They are not
# anonymized handoff reports. Never echo values supplied in failed requests.
def _argument_error(message: str) -> dict[str, Any]:
    return {
        "error_code": "ERR_MCP_INVALID_ARGUMENT",
        "run_status": "ABORTED_INPUT_ERROR",
        "gate_decision": "ERROR",
        "message": message,
    }


def _config_error(message: str) -> dict[str, Any]:
    return {
        "error_code": "ERR_MCP_INVALID_PROFILE",
        "run_status": "ABORTED_CONFIG_ERROR",
        "gate_decision": "ERROR",
        "message": message,
    }


def _is_profile_id(value: object) -> bool:
    return (
        isinstance(value, str)
        and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", value) is not None
    )


def _validate_arguments(
    gcode: object, dialect: object, config_path: object, profile_id: object
) -> dict[str, Any] | None:
    if config_path is not None:
        return dict(_FORBIDDEN_CONFIG_PATH_RESPONSE)
    if not isinstance(gcode, str):
        return _argument_error("gcode must be a string.")
    if dialect is not None and (
        not isinstance(dialect, str) or dialect.lower() not in SUPPORTED_DIALECTS
    ):
        return _argument_error("dialect must be one of the supported dialect identifiers.")
    if profile_id is not None and not _is_profile_id(profile_id):
        return _argument_error("profile_id must be a logical profile identifier.")
    return None


def _validate_line(line_number: object) -> dict[str, Any] | None:
    if type(line_number) is not int or line_number < 1:
        return _argument_error("line_number must be a positive integer.")
    return None


def _validate_tool_arguments(name: str, arguments: dict[str, Any]) -> dict[str, Any] | None:
    # Reject invalid values before the SDK can coerce them or echo them in
    # validation messages. Keep the SDK's documented typed schema unchanged.
    allowed = {"gcode", "dialect", "profile_id", "config_path"}
    if name == "suggest_fix":
        allowed.add("line_number")
    if arguments.keys() - allowed:
        return _argument_error("Unexpected tool argument.")
    error = _validate_arguments(
        arguments.get("gcode"),
        arguments.get("dialect"),
        arguments.get("config_path"),
        arguments.get("profile_id"),
    )
    if error is None and name == "suggest_fix":
        return _validate_line(arguments.get("line_number"))
    return error


def _summary_view(report: RunReportV2) -> dict[str, Any]:
    result = report.result
    return {
        "total_lines": result.total_lines,
        "errors": result.error_count,
        "warnings": result.warning_count,
        "exit_code": 1 if report.gate_decision == GateDecision.ERROR else result.exit_code,
        "tools_used": result.tools_used,
        "estimated_cut_time_min": round(result.estimated_cut_time_min, 3),
        "envelope": envelope_view(result.envelope),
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
        if not _is_profile_id(target_id):
            return _argument_error("profile_id must be a logical profile identifier.")
        if target_id not in self.profiles:
            return {
                "error_code": "ERR_MCP_UNKNOWN_PROFILE",
                "run_status": "ABORTED_CONFIG_ERROR",
                "gate_decision": "ERROR",
                "message": "Unknown profile_id. Select a pre-registered profile.",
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


def _v2_metadata(report: RunReportV2, *, requested_profile_id: str | None) -> dict[str, Any]:
    coverage = report.coverage
    profile = report.effective_profile
    provenance = report.provenance
    return {
        "run_status": report.run_status.value,
        "gate_decision": report.gate_decision.value,
        "coverage": {
            "status": coverage.status.value,
            "total_lines": coverage.total_lines,
            "modeled_lines": coverage.modeled_lines,
            "unmodeled_blocks": coverage.unmodeled_blocks,
            "first_unmodeled_line": coverage.first_unmodeled_line,
            "envelope_is_estimate": coverage.envelope_is_estimate,
            "not_evaluable": [
                {key: entry[key] for key in ("line", "scope", "reason_code") if key in entry}
                for entry in coverage.not_evaluable
            ],
        },
        "effective_profile": {
            "source": profile.source,
            "strict_source": profile.strict_source,
            "dialect": profile.dialect,
            "units": profile.units,
            # Only echo identifiers the caller explicitly selected or the
            # public built-in example; a host's private default alias is not
            # needed by the client for the static calculation.
            "profile_id": (
                profile.profile_id
                if requested_profile_id is not None or profile.profile_id == "builtin_example"
                else None
            ),
            "unknown_keys": [],
        },
        # Display labels are not strict report provenance. Configuration,
        # input and package digests remain in the full local v2 report only.
        "public_context": {
            **{key: provenance[key] for key in ("checker_version", "dialect", "units")},
            "ruleset_revision": report.ruleset_revision,
            "capability_revision": report.capability_revision,
        },
    }


def _input_budget(text: str, limits: AnalysisLimits) -> tuple[bool, int, int | None]:
    """Project the same core input admission into the MCP preflight contract."""
    admission = inspect_input(text, limits)
    if admission.rejection == RunStatus.ABORTED_INPUT_ERROR:
        raise UnicodeError("Invalid UTF-8 input text.")
    if admission.rejection == RunStatus.ABORTED_CONFIG_ERROR:
        raise ValueError("Invalid analysis limits.")
    return (
        admission.rejection == RunStatus.BUDGET_EXHAUSTED,
        admission.total_lines,
        admission.rejected_line,
    )


def _budget_report(
    cfg: GateConfig,
    dialect: str | None,
    profile_id: str,
    total_lines: int,
    rejected_line: int | None,
) -> RunReportV2:
    # No core parser has run; the empty envelope is deliberately not a
    # computed trace or a default-position estimate.
    coverage = CoverageReport(
        status=CoverageStatus.UNKNOWN,
        total_lines=total_lines,
        envelope_is_estimate=True,
        not_evaluable=[
            {"line": rejected_line, "scope": "analysis_budget", "reason_code": "BUDGET_EXHAUSTED"}
        ],
    )
    result = ValidationResult(
        total_lines=total_lines,
        run_status=RunStatus.BUDGET_EXHAUSTED,
        coverage=coverage,
    )
    provenance = make_provenance(cfg, dialect)
    builtin = profile_id == "builtin_example"
    return RunReportV2(
        result=result,
        run_status=RunStatus.BUDGET_EXHAUSTED,
        gate_decision=GateDecision.ERROR,
        coverage=coverage,
        effective_profile=EffectiveProfile(
            source="builtin_example" if builtin else "explicit",
            strict_source=not builtin,
            dialect=provenance["dialect"],
            units=provenance["units"],
            config_sha256=provenance["config_sha256"],
            profile_id=profile_id,
        ),
        provenance=provenance,
        ruleset_revision=RULESET_REVISION,
        capability_revision=CAPABILITY_REVISION,
    )


def _run_analysis(
    gcode: str,
    dialect: str | None,
    config_path: str | None,
    profile_id: str | None,
    profiles: dict[str, GateConfig] | None,
    default_profile_id: str,
    limits: AnalysisLimits | None,
) -> tuple[str, GateConfig, RunReportV2] | dict[str, Any]:
    argument_error = _validate_arguments(gcode, dialect, config_path, profile_id)
    if argument_error is not None:
        return argument_error

    registry = _resolve_registry(profiles, default_profile_id)
    resolved = registry.resolve(profile_id)
    if isinstance(resolved, dict):
        return resolved

    resolved_id, cfg = resolved
    if (
        not isinstance(cfg, GateConfig)
        or cfg.units not in ("mm", "inch")
        or not isinstance(cfg.dialect, str)
        or cfg.dialect.lower() not in SUPPORTED_DIALECTS
    ):
        return _config_error("Registered profile has invalid settings.")
    is_builtin = resolved_id == "builtin_example"
    clamped_limits = AnalysisLimits.clamp(limits)
    try:
        exhausted, total_lines, rejected_line = _input_budget(gcode, clamped_limits)
        if exhausted:
            report = _budget_report(cfg, dialect, resolved_id, total_lines, rejected_line)
            return resolved_id, cfg, report
        report = analyze_gcode(
            gcode,
            dialect=dialect,
            config=cfg,
            profile_source="builtin_example" if is_builtin else "explicit",
            strict_source=not is_builtin,
            profile_id=resolved_id,
            limits=clamped_limits,
        )
    except UnicodeError:
        return _argument_error("gcode must be valid UTF-8 text.")
    except (ValueError, TypeError, OverflowError):
        # Do not copy arbitrary exception text into the client result.
        return _argument_error("Unable to analyze the supplied input and settings.")
    # The core may emit several findings on its last parsed block. Enforce
    # the MCP response cap even if that core run did not mark exhaustion.
    if len(report.result.diagnostics) > clamped_limits.max_diagnostics:
        first_omitted = report.result.diagnostics[clamped_limits.max_diagnostics].line
        report.result.diagnostics = report.result.diagnostics[: clamped_limits.max_diagnostics]
        report.run_status = report.result.run_status = RunStatus.BUDGET_EXHAUSTED
        report.gate_decision = GateDecision.ERROR
        report.coverage.status = CoverageStatus.UNKNOWN
        report.coverage.envelope_is_estimate = True
        report.coverage.not_evaluable.append(
            {"line": first_omitted, "scope": "analysis_budget", "reason_code": "BUDGET_EXHAUSTED"}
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
    payload = {
        "summary": _summary_view(report),
        "diagnostics": [diagnostic_view(d) for d in report.result.diagnostics],
    }
    if report.run_status == RunStatus.BUDGET_EXHAUSTED:
        payload["error_code"] = "ERR_MCP_ANALYSIS_BUDGET_EXHAUSTED"
    payload.update(_v2_metadata(report, requested_profile_id=profile_id))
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
        "envelope": envelope_view(result.envelope),
        "tools_used": result.tools_used,
        "estimated_cut_time_min": round(result.estimated_cut_time_min, 3),
        "errors": result.error_count,
        "warnings": result.warning_count,
    }
    if report.run_status == RunStatus.BUDGET_EXHAUSTED:
        payload["error_code"] = "ERR_MCP_ANALYSIS_BUDGET_EXHAUSTED"
    payload.update(_v2_metadata(report, requested_profile_id=profile_id))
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
    argument_error = _validate_arguments(gcode, dialect, config_path, profile_id)
    if argument_error is None:
        argument_error = _validate_line(line_number)
    if argument_error is not None:
        return argument_error
    outcome = _run_analysis(
        gcode, dialect, config_path, profile_id, profiles, default_profile_id, limits
    )
    if isinstance(outcome, dict):
        return outcome
    _, _, report = outcome
    meta = _v2_metadata(report, requested_profile_id=profile_id)
    # The service is the only parser. If the budget was exhausted, do not
    # scan, split, parse again, or offer partial advice as a completed result.
    if report.run_status == RunStatus.BUDGET_EXHAUSTED:
        return {
            "error_code": "ERR_MCP_ANALYSIS_BUDGET_EXHAUSTED",
            "message": "Analysis budget exhausted; no suggestions are available.",
            "suggestions": [],
            **meta,
        }
    if report.gate_decision.value == "ERROR":
        return {
            "error_code": "ERR_MCP_ANALYSIS_ABORTED",
            "message": "Analysis did not complete; no suggestions are available.",
            "suggestions": [],
            **meta,
        }
    if line_number > report.result.total_lines:
        return _argument_error("line_number is outside the analyzed input.")

    suggestions = []
    for diagnostic in report.result.diagnostics:
        if diagnostic.line == line_number:
            view = diagnostic_view(diagnostic)
            del view["line"]
            suggestions.append(view)
    return {"line": line_number, "suggestions": suggestions, **meta}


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
    from mcp.types import CallToolResult, TextContent

    class CNCGateServer(server_cls):  # type: ignore[misc, valid-type]
        async def call_tool(self, name, arguments, *args, **kwargs):
            if name in {"validate", "simulate_trace", "suggest_fix"}:
                error = _validate_tool_arguments(name, arguments)
                if error is not None:
                    result = json.dumps(error, indent=2)
                    # Both supported SDK families accept the protocol aliases.
                    return CallToolResult(
                        content=[TextContent(type="text", text=result)],
                        structuredContent={"result": result},
                    )
                try:
                    return await super().call_tool(name, arguments, *args, **kwargs)
                except Exception:  # noqa: BLE001
                    # Known tool failures can contain program/profile details in
                    # exception text or validation errors. Return a fixed failure.
                    result = json.dumps(
                        {
                            "error_code": "ERR_MCP_ANALYSIS_FAILED",
                            "run_status": "ABORTED_INPUT_ERROR",
                            "gate_decision": "ERROR",
                            "message": "Static analysis failed; review the local input and configuration.",
                        },
                        indent=2,
                    )
                    return CallToolResult(
                        content=[TextContent(type="text", text=result)],
                        structuredContent={"result": result},
                    )
            return await super().call_tool(name, arguments, *args, **kwargs)

    mcp = CNCGateServer("cnc-gate")

    @mcp.tool(**tool_kwargs)
    def validate(
        gcode: str,
        dialect: str | None = None,
        profile_id: str | None = None,
        config_path: str | None = None,
    ) -> str:
        """Statically lint CNC G-code for travel limits, modal state, and selected cutter compensation rules within declared scope (no physical collision or machine-safety certification). Results are local static findings, not anonymized handoff data; computed geometry and explicitly chosen profile labels may be sensitive. No private fingerprints are returned."""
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
        """Compute static modeled axis envelope, tools used, and estimated cut time (static estimation only, not physical machine simulation). Computed geometry and tool IDs may be sensitive."""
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
        """Return deterministic review suggestions for diagnostics on a given G-code line (review guidance only; does not auto-apply edits or execute on machinery). Raw program lines and free-form diagnostic text are not returned; review the full report locally."""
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
