"""Contract tests for CG-305 MCP server security boundary, annotations, and service parity."""

from __future__ import annotations

import asyncio

import pytest

from cncgate.config import GateConfig, MachineLimits
from cncgate.domain import AnalysisLimits
from cncgate.mcp_server import (
    cncgate_simulate_trace,
    cncgate_suggest_fix,
    cncgate_validate,
    create_mcp_server,
)
from cncgate.service import analyze_gcode


def test_mcp_list_tools_schema_and_annotations() -> None:
    server = create_mcp_server()
    tools = asyncio.run(server.list_tools())
    by_name = {t.name: t for t in tools}
    assert set(by_name) == {"validate", "simulate_trace", "suggest_fix"}

    for name, tool in by_name.items():
        dumped = tool.model_dump(by_alias=True)
        props = dumped["inputSchema"].get("properties", {})
        assert "gcode" in props, f"{name} missing gcode param"
        assert "profile_id" in props, f"{name} missing profile_id param"
        assert "config_path" in props, f"{name} missing config_path param"

        ann = dumped.get("annotations")
        assert ann is not None, f"{name} missing ToolAnnotations"
        assert ann["readOnlyHint"] is True
        assert ann["destructiveHint"] is False
        assert ann["idempotentHint"] is True
        assert ann["openWorldHint"] is False


@pytest.mark.parametrize(
    "bad_path",
    [
        "/etc/passwd",
        "../secret/.cncgate.toml",
        "C:\\FICTIONAL_SECRET_PATH\\part.toml",
        "\\\\server\\share\\config.toml",
        "symlink_config.toml",
    ],
)
def test_mcp_fail_closed_config_path_all_tools(bad_path: str) -> None:
    gcode = "G90 G21\nG00 X10.0\n"
    for res in (
        cncgate_validate(gcode, config_path=bad_path),
        cncgate_simulate_trace(gcode, config_path=bad_path),
        cncgate_suggest_fix(gcode, line_number=2, config_path=bad_path),
    ):
        assert res["error_code"] == "ERR_MCP_CONFIG_PATH_FORBIDDEN"
        assert res["run_status"] == "ABORTED_CONFIG_ERROR"
        assert res["gate_decision"] == "ERROR"


def test_mcp_unknown_and_custom_profile_id() -> None:
    gcode = "G90 G21\nG00 X150.0\n"
    err = cncgate_validate(gcode, profile_id="nonexistent_machine")
    assert err["error_code"] == "ERR_MCP_UNKNOWN_PROFILE"
    assert err["run_status"] == "ABORTED_CONFIG_ERROR"
    assert err["gate_decision"] == "ERROR"

    custom_cfg = GateConfig(limits=MachineLimits(x=(-100.0, 100.0)))
    ok = cncgate_validate(
        gcode,
        profile_id="small_mill",
        profiles={"small_mill": custom_cfg},
    )
    assert ok["summary"]["errors"] == 1
    assert ok["diagnostics"][0]["rule_id"] == "ERR_SOFT_LIMIT_EXCEEDED"
    assert ok["effective_profile"]["profile_id"] == "small_mill"
    assert ok["effective_profile"]["strict_source"] is True


def test_mcp_budget_exhausted_over_limit() -> None:
    gcode = "G90 G21\nG00 X10.0\nG00 X20.0\n"
    res = cncgate_validate(gcode, limits=AnalysisLimits(max_lines=1))
    assert res["run_status"] == "BUDGET_EXHAUSTED"
    assert res["gate_decision"] == "ERROR"
    assert res["coverage"]["status"] == "UNKNOWN"


def test_mcp_validate_matches_service_analyze_gcode() -> None:
    gcode = "G90 G21 G17\nM03 S1000\nG01 X10.0 F200.0\nM30\n"
    mcp_res = cncgate_validate(gcode, dialect="linuxcnc")
    svc_res = analyze_gcode(gcode, dialect="linuxcnc", profile_id="builtin_example")

    assert mcp_res["summary"] == svc_res.result.to_dict()["summary"]
    assert mcp_res["diagnostics"] == svc_res.result.to_dict()["diagnostics"]
    assert mcp_res["run_status"] == svc_res.run_status.value
    assert mcp_res["gate_decision"] == svc_res.gate_decision.value
    assert mcp_res["coverage"] == svc_res.coverage.to_dict()
    expected_profile = svc_res.effective_profile.to_dict()
    del expected_profile["config_sha256"]
    assert mcp_res["effective_profile"] == expected_profile
    assert "provenance" not in mcp_res
    assert mcp_res["public_context"]["checker_version"] == svc_res.provenance["checker_version"]
    assert "config_sha256" not in mcp_res["public_context"]
