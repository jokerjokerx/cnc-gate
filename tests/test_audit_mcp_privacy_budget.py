"""Independent MCP boundary regression coverage using synthetic offline inputs only."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest

from cncgate.config import GateConfig
from cncgate.domain import AnalysisLimits
from cncgate.mcp_server import (
    _input_budget,
    cncgate_simulate_trace,
    cncgate_suggest_fix,
    cncgate_validate,
)
from cncgate.rules import engine

CANARY = "FICTIONAL_CUSTOMER_MARKER"
FAKE_PATH = r"C:\FICTIONAL_CUSTOMER_MARKER\synthetic.nc"
TOOLS = ("validate", "simulate_trace", "suggest_fix")
GCODE = f"G90 G21\n?{FAKE_PATH}\nG00 X999 ({CANARY})\n"


def _direct(tool, text, **kwargs):
    if tool == "validate":
        return cncgate_validate(text, **kwargs)
    if tool == "simulate_trace":
        return cncgate_simulate_trace(text, **kwargs)
    return cncgate_suggest_fix(text, line_number=2, **kwargs)


def _assert_no_private_fields(payload):
    encoded = json.dumps(payload).lower()
    for forbidden in (
        CANARY.lower(),
        "raw_line",
        "modal_snapshot",
        "synthetic.nc",
        "config_sha256",
        "input_text_sha256",
        "package_source_sha256",
    ):
        assert forbidden not in encoded


@pytest.mark.parametrize("tool", TOOLS)
def test_default_local_views_omit_raw_text(tool):
    out = _direct(tool, GCODE)
    _assert_no_private_fields(out)
    assert out["gate_decision"] == "FAIL_FINDINGS"
    if tool == "validate":
        assert out["diagnostics"]
        assert all(
            set(d) == {"line", "rule_id", "severity", "message", "suggestion"}
            for d in out["diagnostics"]
        )
        assert out["summary"]["envelope"]["max"]["x"] == 999
    elif tool == "simulate_trace":
        assert out["envelope"]["max"]["x"] == 999
    else:
        assert out["suggestions"][0]["rule_id"] == "ERR_UNPARSED_TOKEN"
        assert set(out["suggestions"][0]) == {"rule_id", "severity", "message", "suggestion"}


@pytest.mark.parametrize("tool", TOOLS)
@pytest.mark.parametrize(
    "text,limits,expected_lines",
    [
        ("x" * 32, AnalysisLimits(max_bytes=31), 0),
        ("\u4e2d\u6587", AnalysisLimits(max_bytes=5), 0),
        ("a\r\nb\u2028c", AnalysisLimits(max_lines=2), 3),
        ("\n", AnalysisLimits(max_lines=0), 1),
    ],
)
def test_preflight_exhaustion_never_calls_parser(monkeypatch, tool, text, limits, expected_lines):
    def forbidden_parser(*args, **kwargs):
        raise AssertionError("MCP entered parser after a preflight budget failure")

    monkeypatch.setattr(engine, "parse_gcode", forbidden_parser)
    out = _direct(tool, text, limits=limits)
    assert out["run_status"] == "BUDGET_EXHAUSTED"
    assert out["gate_decision"] == "ERROR"
    assert out["error_code"] == "ERR_MCP_ANALYSIS_BUDGET_EXHAUSTED"
    assert out["coverage"]["status"] == "UNKNOWN"
    assert out["coverage"]["total_lines"] == expected_lines
    _assert_no_private_fields(out)
    if tool == "suggest_fix":
        assert out["suggestions"] == []
    if tool == "validate":
        assert out["diagnostics"] == []
        assert out["summary"]["envelope"] == {}
        assert out["summary"]["exit_code"] == 1
    if tool == "simulate_trace":
        assert out["envelope"] == {}


@pytest.mark.parametrize(
    "text",
    [
        "",
        "x",
        "\n",
        "\r\n",
        "\n\n",
        "x\r\nx",
        "x\v\x1cx\x1d\x1ex",
        "x\r",
        "\x85\u2028\u2029",
        "x\r\n\n",
        "\u4e2d\u6587\n",
    ],
)
def test_preflight_line_count_matches_parser_line_semantics(text):
    exact = len(text.splitlines())
    assert _input_budget(text, AnalysisLimits(max_lines=exact)) == (False, exact, None)
    if exact:
        assert _input_budget(text, AnalysisLimits(max_lines=exact - 1)) == (True, exact, exact)


def test_suggest_fix_uses_single_core_parser_and_no_second_parse_on_late_exhaustion(monkeypatch):
    calls = 0
    original = engine.parse_gcode

    def counted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(engine, "parse_gcode", counted)
    normal = cncgate_suggest_fix(GCODE, 2)
    assert normal["suggestions"]
    assert calls == 1
    calls = 0
    exhausted = cncgate_suggest_fix(GCODE, 2, limits=AnalysisLimits(max_diagnostics=0))
    assert exhausted["run_status"] == "BUDGET_EXHAUSTED"
    assert exhausted["suggestions"] == []
    assert calls == 1


@pytest.mark.parametrize("tool", TOOLS)
def test_last_block_multiple_findings_cannot_exceed_mcp_diagnostic_budget(tool):
    result = _direct(
        tool, "G90 G21\nG999 X1 X2 U1 ?" + CANARY, limits=AnalysisLimits(max_diagnostics=1)
    )
    assert result["run_status"] == "BUDGET_EXHAUSTED"
    assert result["gate_decision"] == "ERROR"
    _assert_no_private_fields(result)
    if tool == "validate":
        assert len(result["diagnostics"]) == 1
    elif tool == "suggest_fix":
        assert result["suggestions"] == []


@pytest.mark.parametrize("tool", TOOLS)
@pytest.mark.parametrize(
    "text,kwargs,error_code",
    [
        ("", {"dialect": CANARY}, "ERR_MCP_INVALID_ARGUMENT"),
        ("G90", {"dialect": ""}, "ERR_MCP_INVALID_ARGUMENT"),
        ("G90", {"dialect": 17}, "ERR_MCP_INVALID_ARGUMENT"),
        ("G90", {"profile_id": CANARY}, "ERR_MCP_UNKNOWN_PROFILE"),
        ("G90", {"profile_id": FAKE_PATH}, "ERR_MCP_INVALID_ARGUMENT"),
        ("G90", {"config_path": FAKE_PATH}, "ERR_MCP_CONFIG_PATH_FORBIDDEN"),
        ({CANARY: 1}, {}, "ERR_MCP_INVALID_ARGUMENT"),
        ("\ud800", {}, "ERR_MCP_INVALID_ARGUMENT"),
    ],
)
def test_invalid_tool_arguments_are_structured_without_caller_values(
    tool, text, kwargs, error_code
):
    result = _direct(tool, text, **kwargs)
    assert result["error_code"] == error_code
    assert result["gate_decision"] == "ERROR"
    assert result["run_status"] in {"ABORTED_INPUT_ERROR", "ABORTED_CONFIG_ERROR"}
    _assert_no_private_fields(result)


@pytest.mark.parametrize("line", [0, -1, True, False, 2.0, "2", CANARY, 100])
def test_invalid_line_is_not_coerced_or_echoed(line):
    result = cncgate_suggest_fix(GCODE, line)
    assert result["error_code"] == "ERR_MCP_INVALID_ARGUMENT"
    assert result["run_status"] == "ABORTED_INPUT_ERROR"
    assert result["gate_decision"] == "ERROR"
    _assert_no_private_fields(result)


def test_registered_profiles_and_valid_uppercase_dialect_are_still_supported():
    result = cncgate_validate(
        "G90", dialect="LINUXCNC", profile_id="small_mill", profiles={"small_mill": GateConfig()}
    )
    assert result["effective_profile"]["dialect"] == "linuxcnc"
    assert result["effective_profile"]["profile_id"] == "small_mill"
    assert result["gate_decision"] == "PASS_SCOPE_ONLY"


def test_real_sdk_stdio_entrypoint_and_tool_contract():
    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def run():
        # Exercise the installed module entry point in a real SDK subprocess,
        # not a unit stub. It uses only built-in synthetic profiles.
        # The module is a real stdio entry point. Pin the exported source tree
        # in this test: an executable from an unrelated editable installation
        # may otherwise launch older code because SDK child env is filtered.
        parameters = StdioServerParameters(
            command=sys.executable,
            args=["-m", "cncgate.mcp_server"],
            env={
                "PYTHONPATH": str(Path(__file__).resolve().parents[1]),
                "PYTHONDONTWRITEBYTECODE": "1",
            },
        )
        async with (
            stdio_client(parameters) as (read, write),
            ClientSession(read, write) as client,
        ):
            await client.initialize()
            tools = {t.name: t.model_dump(by_alias=True) for t in (await client.list_tools()).tools}
            assert set(tools) == set(TOOLS)
            for tool, info in tools.items():
                assert info["inputSchema"]["properties"]["gcode"]["type"] == "string"
                hints = info["annotations"]
                assert hints["readOnlyHint"] is True
                assert hints["destructiveHint"] is False
                assert hints["idempotentHint"] is True
                assert hints["openWorldHint"] is False
                if tool == "suggest_fix":
                    assert info["inputSchema"]["properties"]["line_number"]["type"] == "integer"
                args = {"gcode": GCODE}
                if tool == "suggest_fix":
                    args["line_number"] = 2

                async def call(one, tool_name=tool):
                    response = await client.call_tool(tool_name, one)
                    wire = response.model_dump(by_alias=True)
                    _assert_no_private_fields(wire)
                    assert len(response.content) == 1
                    payload = json.loads(response.content[0].text)
                    return payload

                payload = await call(args)
                assert payload["gate_decision"] == "FAIL_FINDINGS"
                for override, code in (
                    ({"gcode": {CANARY: FAKE_PATH}}, "ERR_MCP_INVALID_ARGUMENT"),
                    ({"dialect": CANARY}, "ERR_MCP_INVALID_ARGUMENT"),
                    ({"profile_id": CANARY}, "ERR_MCP_UNKNOWN_PROFILE"),
                    ({"config_path": FAKE_PATH}, "ERR_MCP_CONFIG_PATH_FORBIDDEN"),
                    ({CANARY: FAKE_PATH}, "ERR_MCP_INVALID_ARGUMENT"),
                ):
                    rejected = await call({**args, **override})
                    assert rejected["error_code"] == code
                    assert rejected["gate_decision"] == "ERROR"
                missing = await call({k: v for k, v in args.items() if k != "gcode"})
                assert missing["error_code"] == "ERR_MCP_INVALID_ARGUMENT"
                if tool == "suggest_fix":
                    for line in (True, 2.0, "2", CANARY, 0):
                        invalid_line = await call({**args, "line_number": line})
                        assert invalid_line["error_code"] == "ERR_MCP_INVALID_ARGUMENT"

    asyncio.run(run())


def test_real_sdk_budget_short_circuit():
    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def run():
        # Override the core parser in a child process: any parser call on the
        # exhausted requests will produce a different error, failing the test.
        command = (
            "from cncgate.rules import engine; "
            "from cncgate.domain import AnalysisLimits; "
            "from cncgate.mcp_server import create_mcp_server; "
            "engine.parse_gcode = lambda *a, **kw: (_ for _ in ()).throw(RuntimeError('UNEXPECTED_PARSE')); "
            "create_mcp_server(limits=AnalysisLimits(max_bytes=30, max_lines=1)).run()"
        )
        parameters = StdioServerParameters(
            command=sys.executable,
            args=["-c", command],
            env={
                "PYTHONPATH": str(Path(__file__).resolve().parents[1]),
                "PYTHONDONTWRITEBYTECODE": "1",
            },
        )
        async with (
            stdio_client(parameters) as (read, write),
            ClientSession(read, write) as client,
        ):
            await client.initialize()
            for tool in TOOLS:
                for gcode in ("G90\nG21", CANARY * 4, "\u4e2d" * 11):
                    args = {"gcode": gcode}
                    if tool == "suggest_fix":
                        args["line_number"] = 2
                    response = await client.call_tool(tool, args)
                    _assert_no_private_fields(response.model_dump(by_alias=True))
                    payload = json.loads(response.content[0].text)
                    assert payload["run_status"] == "BUDGET_EXHAUSTED"
                    assert payload["gate_decision"] == "ERROR"
                    if tool == "suggest_fix":
                        assert payload["suggestions"] == []

    asyncio.run(run())


def test_metadata_projection_ignores_extra_fields(monkeypatch):
    from cncgate import mcp_server
    from cncgate.service import analyze_gcode

    def synthetic_report(*args, **kwargs):
        report = analyze_gcode(*args, **kwargs)
        report.provenance["future_private_field"] = FAKE_PATH
        report.effective_profile.unknown_keys.append(CANARY)
        report.coverage.not_evaluable[0]["future_private_field"] = FAKE_PATH
        report.result.envelope["future_private_field"] = {"x": 1}
        report.result.envelope["min"]["future_private_field"] = 1
        report.result.diagnostics[0].suggestion = CANARY
        return report

    monkeypatch.setattr(mcp_server, "analyze_gcode", synthetic_report)
    for tool in TOOLS:
        result = _direct(tool, GCODE)
        _assert_no_private_fields(result)
        assert "future_private_field" not in json.dumps(result)


@pytest.mark.parametrize("tool", TOOLS)
def test_private_default_alias_and_fingerprints_are_not_reflected(tool):
    alias = "private-host-profile"
    profiles = {alias: GateConfig()}
    default = _direct(tool, GCODE, profiles=profiles, default_profile_id=alias)
    assert alias not in json.dumps(default)
    assert default["effective_profile"]["profile_id"] is None
    _assert_no_private_fields(default)
    selected = _direct(tool, GCODE, profiles=profiles, default_profile_id=alias, profile_id=alias)
    assert selected["effective_profile"]["profile_id"] == alias
    _assert_no_private_fields(selected)
    assert "provenance" not in selected
    assert (
        selected["public_context"]["checker_version"]
        == default["public_context"]["checker_version"]
    )
