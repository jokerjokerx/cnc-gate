"""Synthetic offline coverage for admission and production-side diagnostic budgets."""

from __future__ import annotations

import json
import random
import subprocess
import sys
from pathlib import Path

import pytest

from cncgate.analysis_intake import inspect_input
from cncgate.domain import AnalysisLimits, CoverageStatus, GateDecision, RunStatus
from cncgate.rules import engine
from cncgate.rules.engine import ValidationResult
from cncgate.service import analyze_gcode


def _forbid_parser(*args, **kwargs):
    raise AssertionError("parser must not run for rejected input")


@pytest.mark.parametrize(
    "text,limits,run_status,total_lines,rejected_line,reason",
    [
        (
            "G90 G21",
            AnalysisLimits(max_bytes=1),
            RunStatus.BUDGET_EXHAUSTED,
            0,
            None,
            "BUDGET_EXHAUSTED",
        ),
        (
            "\u4e2d\u6587",
            AnalysisLimits(max_bytes=5),
            RunStatus.BUDGET_EXHAUSTED,
            0,
            None,
            "BUDGET_EXHAUSTED",
        ),
        (
            "G90\r\nG21\r\n",
            AnalysisLimits(max_lines=1),
            RunStatus.BUDGET_EXHAUSTED,
            2,
            2,
            "BUDGET_EXHAUSTED",
        ),
        (
            "G90\u2028G21\x85",
            AnalysisLimits(max_lines=1),
            RunStatus.BUDGET_EXHAUSTED,
            2,
            2,
            "BUDGET_EXHAUSTED",
        ),
        ("\n", AnalysisLimits(max_lines=0), RunStatus.BUDGET_EXHAUSTED, 1, 1, "BUDGET_EXHAUSTED"),
        (
            chr(0xD800),
            AnalysisLimits(),
            RunStatus.ABORTED_INPUT_ERROR,
            0,
            None,
            "ERR_INVALID_UTF8_TEXT",
        ),
        (
            chr(0xDFFF),
            AnalysisLimits(),
            RunStatus.ABORTED_INPUT_ERROR,
            0,
            None,
            "ERR_INVALID_UTF8_TEXT",
        ),
        (
            "G90",
            AnalysisLimits(max_bytes=-1),
            RunStatus.ABORTED_CONFIG_ERROR,
            0,
            None,
            "ERR_INVALID_ANALYSIS_LIMITS",
        ),
        (
            "G90",
            AnalysisLimits(max_lines=True),
            RunStatus.ABORTED_CONFIG_ERROR,
            0,
            None,
            "ERR_INVALID_ANALYSIS_LIMITS",
        ),
    ],
)
def test_rejected_input_never_enters_parser(
    monkeypatch, text, limits, run_status, total_lines, rejected_line, reason
):
    monkeypatch.setattr(engine, "parse_gcode", _forbid_parser)
    report = analyze_gcode(text, limits=limits)
    assert report.run_status == run_status
    assert report.gate_decision == GateDecision.ERROR
    result = report.result
    assert result.coverage.status == CoverageStatus.UNKNOWN
    assert result.exit_code == result.to_dict()["summary"]["exit_code"] == 1
    assert result.total_lines == result.coverage.total_lines == total_lines
    assert result.diagnostics == [] and result.envelope == {}
    assert result.coverage.envelope_is_estimate is True
    assert result.coverage.not_evaluable[0]["line"] == rejected_line
    assert result.coverage.not_evaluable[0]["reason_code"] == reason


def test_obviously_oversized_input_is_rejected_without_encoding_or_split(monkeypatch):
    class GuardedText(str):
        def encode(self, *args, **kwargs):
            raise AssertionError("oversized input must not be encoded")

        def splitlines(self, *args, **kwargs):
            raise AssertionError("oversized input must not be split")

        def __getitem__(self, item):
            raise AssertionError("oversized input must not be sliced")

    monkeypatch.setattr(engine, "parse_gcode", _forbid_parser)
    result = engine.validate_gcode(GuardedText("x" * 40), limits=AnalysisLimits(max_bytes=20))
    assert result.run_status == RunStatus.BUDGET_EXHAUSTED


@pytest.mark.parametrize(
    "text",
    [
        "",
        "x",
        "\n",
        "\r\n",
        "\r\n\n",
        "abc\r",
        "\v\f\x1c\x1d\x1e\x85\u2028\u2029",
        "x\r\nx\n",
        "\u4e2d\u6587\n",
        "a\r\n\r\nb",
    ],
)
def test_exact_line_and_byte_edges(text):
    line_count = len(text.splitlines())
    byte_count = len(text.encode("utf-8"))
    admitted = inspect_input(text, AnalysisLimits(max_bytes=byte_count, max_lines=line_count))
    assert admitted.rejection is None and admitted.total_lines == line_count
    if line_count:
        rejected = inspect_input(
            text, AnalysisLimits(max_bytes=byte_count, max_lines=line_count - 1)
        )
        assert rejected.rejection == RunStatus.BUDGET_EXHAUSTED
        assert rejected.total_lines == rejected.rejected_line == line_count
    if byte_count:
        rejected = inspect_input(text, AnalysisLimits(max_bytes=byte_count - 1))
        assert rejected.rejection == RunStatus.BUDGET_EXHAUSTED
        assert rejected.total_lines == 0


def test_streaming_intake_matches_independent_python_oracle():
    randomizer = random.Random(915062)
    alphabet = (
        "x",
        "\r",
        "\n",
        "\v",
        "\f",
        "\x1c",
        "\x1d",
        "\x1e",
        "\x85",
        "\u2028",
        "\u2029",
        "\u4e2d",
        "\U0001f600",
    )
    for _ in range(1000):
        text = "".join(randomizer.choice(alphabet) for _ in range(randomizer.randrange(60)))
        expected_bytes = len(text.encode("utf-8"))
        expected_lines = len(text.splitlines())
        admission = inspect_input(
            text, AnalysisLimits(max_bytes=expected_bytes, max_lines=expected_lines)
        )
        assert admission.rejection is None
        assert admission.total_lines == expected_lines
        if expected_lines:
            over = inspect_input(
                text, AnalysisLimits(max_bytes=expected_bytes, max_lines=expected_lines - 1)
            )
            assert over.rejection == RunStatus.BUDGET_EXHAUSTED
            assert over.total_lines == expected_lines


@pytest.mark.parametrize("cap", [0, 1, 3])
def test_many_diagnostics_in_last_line_bounded_before_creation(monkeypatch, cap):
    diagnostic_calls = 0
    snapshot_calls = 0
    real_diag = engine.Diagnostic
    real_snapshot = engine.ModalState.snapshot

    def counted_diag(*args, **kwargs):
        nonlocal diagnostic_calls
        diagnostic_calls += 1
        return real_diag(*args, **kwargs)

    def counted_snapshot(*args, **kwargs):
        nonlocal snapshot_calls
        snapshot_calls += 1
        return real_snapshot(*args, **kwargs)

    monkeypatch.setattr(engine, "Diagnostic", counted_diag)
    monkeypatch.setattr(engine.ModalState, "snapshot", counted_snapshot)
    # Every token is unsupported and intentionally repeated on a single final
    # synthetic line; the guard must interrupt the producer, not truncate later.
    text = "G90 G21\n" + "G999 " * 400
    result = analyze_gcode(text, limits=AnalysisLimits(max_diagnostics=cap))
    assert result.run_status == RunStatus.BUDGET_EXHAUSTED
    assert result.gate_decision == GateDecision.ERROR
    assert result.result.exit_code == 1
    assert result.coverage.status == CoverageStatus.UNKNOWN
    assert result.coverage.envelope_is_estimate is True
    assert result.coverage.first_unmodeled_line == 2
    assert result.coverage.unmodeled_blocks == 1
    assert len(result.result.diagnostics) == diagnostic_calls == snapshot_calls == cap
    assert result.coverage.not_evaluable[-1] == {
        "line": 2,
        "scope": "analysis_budget",
        "reason_code": "BUDGET_EXHAUSTED",
    }


@pytest.mark.parametrize(
    "text",
    [
        "G01 X1",  # two post-step static state findings
        "G00 X999 Y999",  # two static travel findings
        "N10 G90\nN10 G999",  # duplicate block + syntax finding
        "G999\nG999",
    ],
)
def test_all_producers_share_same_diagnostic_budget(text):
    report = analyze_gcode(text, limits=AnalysisLimits(max_diagnostics=1))
    assert report.run_status == RunStatus.BUDGET_EXHAUSTED
    assert len(report.result.diagnostics) == 1
    assert report.result.exit_code == 1
    assert report.gate_decision == GateDecision.ERROR


def test_exact_diagnostic_budget_not_false_exhaustion():
    # A clean program can be fully evaluated with zero diagnostic slots.
    clean = analyze_gcode("G90 G21\nM30", limits=AnalysisLimits(max_diagnostics=0))
    assert clean.run_status == RunStatus.COMPLETED
    assert clean.result.exit_code == 0
    assert clean.gate_decision == GateDecision.PASS_SCOPE_ONLY
    # Exactly one recorded finding, then no more findings. The whole modeled
    # prefix is evaluated; exhaustion occurs only if a further finding exists.
    found = analyze_gcode("G999\nG90\nM30", limits=AnalysisLimits(max_diagnostics=1))
    assert found.run_status == RunStatus.PARTIAL
    assert len(found.result.diagnostics) == 1
    assert found.result.exit_code == 1
    assert found.gate_decision == GateDecision.FAIL_FINDINGS


@pytest.mark.parametrize(
    "run_status",
    [
        RunStatus.BUDGET_EXHAUSTED,
        RunStatus.ABORTED_INPUT_ERROR,
        RunStatus.ABORTED_CONFIG_ERROR,
        RunStatus.ABORTED_OUTPUT_ERROR,
    ],
)
def test_aborted_or_budget_exit_never_zero_even_without_findings(run_status):
    result = ValidationResult(run_status=run_status)
    assert result.exit_code == result.to_dict()["summary"]["exit_code"] == 1


def test_partial_without_errors_returns_review_exit():
    result = ValidationResult(run_status=RunStatus.PARTIAL)
    assert result.exit_code == result.to_dict()["summary"]["exit_code"] == 2


@pytest.mark.parametrize("kind", ["line_budget", "byte_budget", "diagnostic_budget"])
def test_installed_cli_default_budget_exit_and_json(tmp_path, kind):
    # Actual console entry point (or module fallback in source-only test
    # environments). Synthetic local data only. No machine execution.
    source = tmp_path / "synthetic.nc"
    if kind == "line_budget":
        source.write_bytes(b"\n" * 100001)
    elif kind == "byte_budget":
        source.write_bytes(b" " * 2000001)
    else:
        source.write_text("G999\n" * 5001, encoding="utf-8")
    launcher = Path(sys.executable).with_name(
        "cncgate.exe" if sys.platform == "win32" else "cncgate"
    )
    command = [str(launcher)] if launcher.is_file() else [sys.executable, "-m", "cncgate.cli"]
    result = subprocess.run(
        [
            *command,
            "check",
            str(source),
            "--format",
            "json",
            "--counts-only",
            "--report-version",
            "2",
        ],
        cwd=tmp_path,
        capture_output=True,
        check=False,
        encoding="utf-8",
        timeout=30,
    )
    assert result.returncode == 1, result.stderr
    if kind == "byte_budget":
        # The file-entry admission cap rejects before reading/decoding the
        # source; like an unreadable input, it writes no new analysis report.
        assert not result.stdout
        assert "input byte budget" in result.stderr
        return
    report = json.loads(result.stdout)
    assert report["run_status"] == "BUDGET_EXHAUSTED"
    assert report["gate_decision"] == "ERROR"
    assert report["coverage"]["status"] == "UNKNOWN"
    assert report["summary"]["exit_code"] == 1
    assert report["summary"]["errors"] == (5000 if kind == "diagnostic_budget" else 0)


def _diagnostic_literal_bytes(diagnostic):
    # Independent oracle over full diagnostic fields, not JSON or RSS.
    return sum(
        len(value.encode("utf-8"))
        for value in (
            diagnostic.rule_id,
            diagnostic.severity.value,
            diagnostic.message,
            diagnostic.raw_line,
            diagnostic.suggestion,
        )
    )


@pytest.mark.parametrize("comment", ["fictional marker", "\u4e2d\u6587\U0001f600" * 3])
def test_repeated_raw_text_is_charged_per_diagnostic(monkeypatch, comment):
    text = "G999 G999 G999 (" + comment + ")"
    reference = engine.validate_gcode(text)
    assert len(reference.diagnostics) == 3
    first_cost = _diagnostic_literal_bytes(reference.diagnostics[0])
    second_cost = _diagnostic_literal_bytes(reference.diagnostics[1])
    monkeypatch.setattr(engine, "_MAX_DIAGNOSTIC_TEXT_BYTES", first_cost + second_cost - 1)
    created = 0
    snapshots = 0
    real_diag = engine.Diagnostic
    real_snapshot = engine.ModalState.snapshot

    def counted_diag(*args, **kwargs):
        nonlocal created
        created += 1
        return real_diag(*args, **kwargs)

    def counted_snapshot(*args, **kwargs):
        nonlocal snapshots
        snapshots += 1
        return real_snapshot(*args, **kwargs)

    monkeypatch.setattr(engine, "Diagnostic", counted_diag)
    monkeypatch.setattr(engine.ModalState, "snapshot", counted_snapshot)
    report = analyze_gcode(text)
    assert report.run_status == RunStatus.BUDGET_EXHAUSTED
    assert report.gate_decision == GateDecision.ERROR
    assert report.coverage.status == CoverageStatus.UNKNOWN
    assert report.result.exit_code == 1
    assert len(report.result.diagnostics) == created == snapshots == 1
    assert report.coverage.not_evaluable[-1] == {
        "line": 1,
        "scope": "analysis_budget",
        "reason_code": "BUDGET_EXHAUSTED",
        "budget_kind": "diagnostic_text_bytes",
    }


def test_text_budget_exact_boundary_and_zero_budget(monkeypatch):
    text = "G999 (\u4e2d\u6587)"
    original = engine.validate_gcode(text)
    cost = _diagnostic_literal_bytes(original.diagnostics[0])
    monkeypatch.setattr(engine, "_MAX_DIAGNOSTIC_TEXT_BYTES", cost)
    exact = engine.validate_gcode(text)
    assert exact.run_status == RunStatus.PARTIAL
    assert exact.diagnostics == original.diagnostics
    monkeypatch.setattr(engine, "_MAX_DIAGNOSTIC_TEXT_BYTES", cost - 1)
    over = engine.validate_gcode(text)
    assert over.run_status == RunStatus.BUDGET_EXHAUSTED
    assert over.exit_code == 1 and over.diagnostics == []
    monkeypatch.setattr(engine, "_MAX_DIAGNOSTIC_TEXT_BYTES", 0)
    clean = engine.validate_gcode("G90\nM30")
    assert clean.run_status == RunStatus.COMPLETED and clean.exit_code == 0
