"""Tests for CG-303 domain types, coverage tracking, analysis limits, and strict profile loading."""

from __future__ import annotations

from pathlib import Path

import pytest

from cncgate.config import (
    ProfileSourceError,
    load_config_with_details,
    load_config_with_source,
)
from cncgate.domain import (
    AnalysisLimits,
    CoverageReport,
    CoverageStatus,
    EffectiveProfile,
    GateDecision,
    RunStatus,
    evaluate_gate_decision,
)
from cncgate.rules.engine import validate_gcode


def test_t09_post_error_degraded_coverage() -> None:
    gcode = (
        "%\n"
        "G21 G90 G17\n"
        "M03 S1000\n"
        "G00 Z50.0\n"
        "G01 X10.0 F200.0\n"
        "G01 Y10.0\n"
        "G01 X[450+50] Y20.0\n"
        "G01 X30.0\n"
        "M30"
    )
    result = validate_gcode(gcode)
    assert result.run_status == RunStatus.PARTIAL
    assert result.coverage.status == CoverageStatus.DEGRADED_POST_ERROR
    assert result.coverage.first_unmodeled_line == 7
    assert result.coverage.unmodeled_blocks == 1
    assert result.coverage.envelope_is_estimate is True
    assert result.coverage.not_evaluable == [
        {"line": 7, "scope": "block", "reason_code": "ERR_UNPARSED_TOKEN"}
    ]
    assert set(result.to_dict().keys()) == {"summary", "diagnostics"}


@pytest.mark.parametrize("unsupported_line", ["G43 H1 Z10.0", "G83 X10.0 Y10.0 Z-5.0 R2.0 Q1.0"])
def test_partial_unsupported_coverage(unsupported_line: str) -> None:
    gcode = f"G21 G90 G17\nM03 S1000\n{unsupported_line}\nG01 X10.0 F200.0\nM30"
    result = validate_gcode(gcode)
    assert result.run_status == RunStatus.PARTIAL
    assert result.coverage.status == CoverageStatus.PARTIAL_UNSUPPORTED
    assert result.coverage.first_unmodeled_line == 3
    assert result.coverage.unmodeled_blocks == 1
    assert result.coverage.envelope_is_estimate is True


def test_budget_exhausted_max_bytes() -> None:
    result = validate_gcode("G00 X10.0\nG00 X20.0\n", limits=AnalysisLimits(max_bytes=5))
    assert result.run_status == RunStatus.BUDGET_EXHAUSTED
    assert result.coverage.status == CoverageStatus.UNKNOWN
    assert result.coverage.envelope_is_estimate is True
    assert result.coverage.not_evaluable[0]["reason_code"] == "BUDGET_EXHAUSTED"


def test_budget_exhausted_max_lines() -> None:
    result = validate_gcode("G00 X10.0\nG00 X20.0\nG00 X30.0\n", limits=AnalysisLimits(max_lines=2))
    assert result.run_status == RunStatus.BUDGET_EXHAUSTED
    assert result.coverage.status == CoverageStatus.UNKNOWN
    assert result.coverage.envelope_is_estimate is True
    assert result.coverage.not_evaluable[0]["reason_code"] == "BUDGET_EXHAUSTED"


def test_budget_exhausted_max_diagnostics() -> None:
    gcode = "G01 X10.0\nG01 X20.0\nG01 X30.0\n"
    result = validate_gcode(gcode, limits=AnalysisLimits(max_diagnostics=2))
    assert result.run_status == RunStatus.BUDGET_EXHAUSTED
    assert result.coverage.status == CoverageStatus.UNKNOWN
    assert len(result.diagnostics) == 2
    assert result.coverage.envelope_is_estimate is True
    assert any(item["reason_code"] == "BUDGET_EXHAUSTED" for item in result.coverage.not_evaluable)


def test_analysis_limits_clamp_never_widens() -> None:
    cap = AnalysisLimits(max_bytes=1024, max_lines=50, max_diagnostics=10)
    widened = AnalysisLimits.clamp(
        AnalysisLimits(max_bytes=999_999, max_lines=10_000, max_diagnostics=500),
        cap=cap,
    )
    assert widened == cap

    narrowed = AnalysisLimits.clamp(
        AnalysisLimits(max_bytes=256, max_lines=20, max_diagnostics=5),
        cap=cap,
    )
    assert narrowed == AnalysisLimits(max_bytes=256, max_lines=20, max_diagnostics=5)
    assert AnalysisLimits.clamp(None, cap=cap) == cap


def test_require_profile_and_unknown_keys(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ProfileSourceError):
        load_config_with_source(None, require_profile=True)

    cfg_path = tmp_path / "custom.toml"
    cfg_path.write_text(
        '[machine]\ndialect = "fanuc"\nextra_flag = true\n\n[unknown_section]\na = 1\n',
        encoding="utf-8",
    )
    cfg, source, unknown = load_config_with_details(cfg_path, require_profile=True)
    assert source == "explicit"
    assert cfg.dialect == "fanuc"
    assert unknown == ["unknown_section", "machine.extra_flag"]

    with pytest.raises(ValueError, match="Unknown configuration key"):
        load_config_with_source(cfg_path, require_profile=True, reject_unknown_keys=True)


def test_evaluate_gate_decision_and_effective_profile() -> None:
    full_cov = CoverageReport(status=CoverageStatus.FULL)
    partial_cov = CoverageReport(status=CoverageStatus.PARTIAL_UNSUPPORTED)

    assert evaluate_gate_decision(RunStatus.BUDGET_EXHAUSTED, full_cov, 0, 0) == GateDecision.ERROR
    assert (
        evaluate_gate_decision(RunStatus.ABORTED_CONFIG_ERROR, full_cov, 0, 0) == GateDecision.ERROR
    )
    assert evaluate_gate_decision(RunStatus.COMPLETED, full_cov, 1, 0) == GateDecision.FAIL_FINDINGS
    assert (
        evaluate_gate_decision(RunStatus.PARTIAL, partial_cov, 0, 0) == GateDecision.REVIEW_REQUIRED
    )
    assert (
        evaluate_gate_decision(RunStatus.COMPLETED, full_cov, 0, 1) == GateDecision.REVIEW_REQUIRED
    )
    assert (
        evaluate_gate_decision(RunStatus.COMPLETED, full_cov, 0, 0) == GateDecision.PASS_SCOPE_ONLY
    )

    prof = EffectiveProfile(
        source="explicit",
        strict_source=True,
        dialect="fanuc",
        units="mm",
        config_sha256="abc123",
    )
    assert prof.to_dict()["strict_source"] is True
