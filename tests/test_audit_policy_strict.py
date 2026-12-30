"""Fail-closed regressions for static comparison evidence, not machining approval."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest

from cncgate.cli import main
from cncgate.domain import CoverageReport, GateDecision, RunStatus, evaluate_gate_decision
from cncgate.policy import CaseEvaluation, PolicyConfig, evaluate_batch_policy, evaluate_case_policy
from cncgate.reporters.finding_diff import ReportError, diff_findings
from cncgate.reporters.report_v2 import format_v2_json, format_v2_redacted_json
from cncgate.service import analyze_gcode


def _full_report() -> dict:
    return json.loads(format_v2_json(analyze_gcode("(synthetic test)\nM30\n")))


@pytest.mark.parametrize(
    ("run_status", "coverage_status", "expected"),
    [
        ("COMPLETED", "UNKNOWN", "REVIEW_REQUIRED"),
        ("COMPLETED", "PARTIAL_UNSUPPORTED", "REVIEW_REQUIRED"),
        ("COMPLETED", "DEGRADED_POST_ERROR", "REVIEW_REQUIRED"),
        ("PARTIAL", "FULL", "REVIEW_REQUIRED"),
        ("unrecognized", "FULL", "ERROR"),
        ("BUDGET_EXHAUSTED", "FULL", "ERROR"),
        ("COMPLETED", "FULL", "PASS_SCOPE_ONLY"),
    ],
)
def test_incomplete_evidence_cannot_pass_policy(
    run_status: str, coverage_status: str, expected: str
) -> None:
    result = evaluate_case_policy(
        case_id="synthetic",
        run_status=run_status,
        coverage_status=coverage_status,
        error_count=0,
        warning_count=0,
        policy=PolicyConfig(require_full_coverage=False),
    )
    assert result.gate_decision == expected


@pytest.mark.parametrize("status", [RunStatus.PARTIAL, "unrecognized"])
def test_domain_gate_only_completed_can_pass(status: RunStatus | str) -> None:
    assert evaluate_gate_decision(status, CoverageReport(), 0, 0) != GateDecision.PASS_SCOPE_ONLY


@pytest.mark.parametrize(
    "mutation",
    [
        "missing_provenance",
        "provenance_revision_missing",
        "missing_input_hash",
        "missing_coverage",
        "missing_coverage_status",
        "coverage_status_unknown",
        "coverage_inconsistent",
        "missing_run_status",
        "partial_run",
    ],
)
def test_direct_findings_diff_review_when_evidence_missing_or_incomplete(mutation: str) -> None:
    baseline = _full_report()
    candidate = deepcopy(baseline)
    if mutation == "missing_provenance":
        del candidate["provenance"]
    elif mutation == "provenance_revision_missing":
        del candidate["provenance"]["capability_revision"]
    elif mutation == "missing_input_hash":
        candidate["provenance"].pop("input_text_sha256", None)
    elif mutation == "missing_coverage":
        del candidate["coverage"]
    elif mutation == "missing_coverage_status":
        del candidate["coverage"]["status"]
    elif mutation == "coverage_status_unknown":
        candidate["coverage"]["status"] = "UNKNOWN"
    elif mutation == "coverage_inconsistent":
        candidate["coverage"]["unmodeled_blocks"] = 1
    elif mutation == "missing_run_status":
        del candidate["run_status"]
    elif mutation == "partial_run":
        candidate["run_status"] = "PARTIAL"
    changes = diff_findings(baseline, candidate)
    assert not changes.changes
    assert changes.review_required
    assert changes.exit_code == 1
    assert changes.provenance_note or changes.coverage_note


@pytest.mark.parametrize(
    "key", ["dialect", "config_sha256", "capability_revision", "ruleset_revision"]
)
def test_direct_findings_diff_rejects_conflicting_provenance(key: str) -> None:
    baseline = _full_report()
    candidate = deepcopy(baseline)
    candidate["provenance"][key] = "f" * 64 if key == "config_sha256" else "other"
    with pytest.raises(ReportError):
        diff_findings(baseline, candidate)


def _write_report(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data), encoding="utf-8")


@pytest.mark.parametrize("mutation", ["missing_coverage", "missing_provenance", "partial_run"])
def test_compare_cli_does_not_report_green_for_unknown_evidence(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], mutation: str
) -> None:
    baseline = _full_report()
    candidate = deepcopy(baseline)
    if mutation == "partial_run":
        candidate["run_status"] = "PARTIAL"
    else:
        del candidate[mutation.removeprefix("missing_")]
    base = tmp_path / "baseline.json"
    cand = tmp_path / "candidate.json"
    _write_report(base, baseline)
    _write_report(cand, candidate)
    args = ["compare", str(base), str(cand), "--format", "json"]
    assert main(args + ["--match", "counts"]) == 0
    capsys.readouterr()
    assert main(args + ["--match", "findings"]) == 1
    assert json.loads(capsys.readouterr().out)["review_required"]


def _batch_project(tmp_path: Path, baseline: dict, program: str) -> Path:
    _write_report(tmp_path / "baseline.json", baseline)
    (tmp_path / "candidate.nc").write_text(program, encoding="utf-8")
    manifest = tmp_path / "project.toml"
    manifest.write_text(
        '[project]\nschema=1\nname="synthetic-static-review"\n'
        '[[cases]]\ncase_id="single"\ncandidate="candidate.nc"\n'
        'baseline_report="baseline.json"\n',
        encoding="utf-8",
    )
    return manifest


def test_batch_must_propagate_baseline_coverage_review(tmp_path: Path) -> None:
    baseline = _full_report()
    baseline["coverage"]["status"] = "UNKNOWN"
    manifest = _batch_project(tmp_path, baseline, "(test)\nM30\n")
    policy = tmp_path / "policy.toml"
    policy.write_text("[policy]\nrequire_full_coverage=false\n", encoding="utf-8")
    out = tmp_path / "out"
    assert main(["batch", str(manifest), "--out-dir", str(out), "--policy", str(policy)]) == 1
    idx = json.loads((out / "batch-index.json").read_text(encoding="utf-8"))
    assert idx["gate_decision"] == "REVIEW_REQUIRED"
    assert idx["coverage_gaps_present"] is True
    assert idx["cases"][0]["diff_summary"]["new"] == 0
    assert idx["human_review_record_template"]["physical_machine_approval"] is False


def test_redacted_batch_compares_locally_without_exposing_raw_diff(tmp_path: Path) -> None:
    program = "(A_FICTIONAL_SECRET)\nM30\n"
    manifest = _batch_project(tmp_path, _full_report(), program)
    out = tmp_path / "out"
    assert main(["batch", str(manifest), "--out-dir", str(out), "--redacted"]) == 0
    idx = json.loads((out / "batch-index.json").read_text(encoding="utf-8"))
    assert idx["gate_decision"] == "PASS_SCOPE_ONLY"
    diff = json.loads((out / "diffs" / "CASE-0001.json").read_text(encoding="utf-8"))
    assert diff["review_required"] is False
    assert not diff.get("changes")
    assert "A_FICTIONAL_SECRET" not in json.dumps(diff)


def test_legacy_counts_cli_preserves_exit_codes_but_finding_mode_requires_review(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    v2 = _full_report()
    legacy = {"summary": v2["summary"], "diagnostics": [], "provenance": v2["provenance"]}
    path = tmp_path / "legacy.json"
    _write_report(path, legacy)
    args = ["compare", str(path), str(path), "--require-provenance", "--format", "json"]
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out) == {"has_increases": False, "changes": []}
    assert main(args + ["--match", "findings"]) == 1
    assert json.loads(capsys.readouterr().out)["review_required"] is True


@pytest.mark.parametrize("legacy_redacted", [False, True])
def test_strict_cli_redacted_rejected_even_if_it_has_legacy_provenance(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    legacy_redacted: bool,
) -> None:
    report = analyze_gcode("(offline fixture)\nM30\n")
    payload = json.loads(format_v2_redacted_json(report))
    if legacy_redacted:
        payload["provenance"] = _full_report()["provenance"]
    path = tmp_path / "shared.json"
    _write_report(path, payload)
    args = ["compare", str(path), str(path), "--format", "json"]
    assert main(args + ["--require-provenance"]) == 2
    assert "redacted/counts-only" in capsys.readouterr().err
    assert main(args) == 0
    cap = capsys.readouterr()
    assert "Provenance unknown" in cap.err
    assert main(args + ["--match", "findings"]) == 2


@pytest.mark.parametrize("mutation", ["missing_hash", "mismatched_hash", "malformed_hash"])
def test_strict_v2_package_identity(tmp_path: Path, mutation: str) -> None:
    baseline = _full_report()
    candidate = deepcopy(baseline)
    if mutation == "missing_hash":
        baseline["provenance"].pop("package_source_sha256", None)
        candidate["provenance"].pop("package_source_sha256", None)
    else:
        baseline["provenance"]["package_source_sha256"] = "a" * 64
        candidate["provenance"]["package_source_sha256"] = (
            "b" * 64 if mutation == "mismatched_hash" else "not-a-digest"
        )
    base = tmp_path / "base.json"
    cand = tmp_path / "cand.json"
    _write_report(base, baseline)
    _write_report(cand, candidate)
    args = ["compare", str(base), str(cand), "--require-provenance"]
    assert main(args + ["--match", "counts"]) == 2
    assert main(args + ["--match", "findings"]) == (1 if mutation == "missing_hash" else 2)


def test_strict_v2_counts_reject_inconsistent_coverage_even_if_counts_match(
    tmp_path: Path,
) -> None:
    base = _full_report()
    cand = deepcopy(base)
    # Ensure the test exercises coverage rather than a missing source-identity field.
    for item in (base, cand):
        item["provenance"]["package_source_sha256"] = "a" * 64
        item["provenance"]["input_text_sha256"] = "b" * 64
    cand["coverage"]["not_evaluable"] = [{"reason_code": "SYNTHETIC_UNKNOWN"}]
    _write_report(tmp_path / "base.json", base)
    _write_report(tmp_path / "cand.json", cand)
    args = ["compare", str(tmp_path / "base.json"), str(tmp_path / "cand.json")]
    assert main(args) == 0
    assert main(args + ["--require-provenance"]) == 2
    assert main(args + ["--match", "findings", "--require-provenance"]) == 1


def test_redacted_batch_removes_free_text_and_uses_safe_names(tmp_path: Path) -> None:
    baseline = _full_report()
    program = "(fictional customer)\n?SECRET_DIAG_TEXT\nM30\n"
    manifest = _batch_project(tmp_path, baseline, program)
    contents = manifest.read_text("utf-8").replace("synthetic-static-review", "SECRET_PROJECT")
    manifest.write_text(contents.replace('case_id="single"', 'case_id="SECRET_CASE"'), "utf-8")
    policy = tmp_path / "policy.toml"
    policy.write_text('[policy]\npolicy_version="SECRET_POLICY"\n', "utf-8")
    out = tmp_path / "shared"
    assert (
        main(["batch", str(manifest), "--policy", str(policy), "--out-dir", str(out), "--redacted"])
        == 1
    )
    assert (out / "reports" / "CASE-0001.json").is_file()
    for path in out.rglob("*"):
        assert "SECRET_" not in path.name
        if path.is_file():
            content = path.read_text("utf-8")
            for secret in ("SECRET_PROJECT", "SECRET_CASE", "SECRET_POLICY", "SECRET_DIAG_TEXT"):
                assert secret not in content
    assert main(["batch", str(manifest), "--out-dir", str(out), "--redacted"]) == 2
    assert (
        main(
            [
                "batch",
                str(manifest),
                "--out-dir",
                str(tmp_path / "other"),
                "--redacted",
                "--sarif-dir",
                str(tmp_path / "sarif"),
            ]
        )
        == 2
    )


def test_large_batch_candidate_fails_budget_without_report(tmp_path: Path) -> None:
    manifest = _batch_project(tmp_path, _full_report(), "")
    (tmp_path / "candidate.nc").write_bytes(b";" * 2_000_001)
    out = tmp_path / "out"
    assert main(["batch", str(manifest), "--out-dir", str(out)]) == 2
    idx = json.loads((out / "batch-index.json").read_text("utf-8"))
    case = idx["cases"][0]
    assert case["run_status"] == "BUDGET_EXHAUSTED"
    assert case["coverage_status"] == "UNKNOWN"
    assert case["gate_decision"] == "ERROR"
    assert not (out / "reports" / "single.json").exists()


def test_direct_batch_fold_cannot_average_away_or_trust_stale_pass() -> None:
    stale = CaseEvaluation("old", "PARTIAL", "UNKNOWN", 0, 0, "PASS_SCOPE_ONLY")
    good = CaseEvaluation("good", "COMPLETED", "FULL", 0, 0, "PASS_SCOPE_ONLY")
    result = evaluate_batch_policy([good, stale], PolicyConfig(require_full_coverage=False))
    assert result.gate_decision == "REVIEW_REQUIRED"
    assert result.decision_counts["PASS_SCOPE_ONLY"] == 1
    assert result.decision_counts["REVIEW_REQUIRED"] == 1
    assert result.cases[1].gate_decision == "REVIEW_REQUIRED"
    assert result.coverage_gaps_present is True


def test_different_input_digests_are_expected_in_valid_strict_comparison() -> None:
    baseline = json.loads(format_v2_json(analyze_gcode("(baseline comment)\nM30\n")))
    candidate = json.loads(format_v2_json(analyze_gcode("(new comment)\nM30\n")))
    assert (
        baseline["provenance"]["input_text_sha256"] != candidate["provenance"]["input_text_sha256"]
    )
    assert (
        baseline["provenance"]["package_source_sha256"]
        == candidate["provenance"]["package_source_sha256"]
    )
    diff = diff_findings(baseline, candidate)
    assert not diff.review_required and diff.exit_code == 0


@pytest.mark.parametrize("field", ["errors", "warnings", "exit_code"])
def test_direct_finding_diff_cannot_hide_diagnostics_with_summary_mismatch(field: str) -> None:
    baseline = _full_report()
    candidate = deepcopy(baseline)
    candidate["summary"][field] = 1
    with pytest.raises(ReportError, match="Summary"):
        diff_findings(baseline, candidate)


def test_direct_finding_diff_incomplete_summary_requires_review() -> None:
    baseline = _full_report()
    candidate = deepcopy(baseline)
    del candidate["summary"]["errors"]
    diff = diff_findings(baseline, candidate)
    assert diff.review_required and diff.exit_code == 1


@pytest.mark.parametrize(
    "mutation", ["raw_missing", "raw_nontext", "modal_missing", "tool_noninteger", "line_missing"]
)
def test_direct_v2_missing_anchor_evidence_requires_review(mutation: str) -> None:
    baseline = _full_report()
    baseline["diagnostics"] = [
        {
            "line": 1,
            "severity": "WARNING",
            "rule_id": "SYNTHETIC_DIAGNOSTIC",
            "message": "Synthetic finding",
            "raw_line": "SYNTHETIC_ANCHOR",
            "modal_snapshot": {
                "wcs": "G54",
                "motion_mode": "G00",
                "plane": "G17",
                "tool_number": 0,
            },
        }
    ]
    baseline["summary"]["warnings"] = 1
    baseline["summary"]["exit_code"] = 2
    candidate = deepcopy(baseline)
    diag = candidate["diagnostics"][0]
    if mutation == "raw_missing":
        del diag["raw_line"]
    elif mutation == "raw_nontext":
        diag["raw_line"] = ["not text"]
    elif mutation == "modal_missing":
        del diag["modal_snapshot"]
    elif mutation == "tool_noninteger":
        diag["modal_snapshot"]["tool_number"] = "0"
    else:
        del diag["line"]
    diff = diff_findings(baseline, candidate)
    assert diff.review_required and diff.exit_code == 1
    assert diff.anchor_note is not None


@pytest.mark.parametrize("field", ["total_lines", "exit_code"])
def test_direct_v2_missing_summary_evidence_not_green(field: str) -> None:
    baseline = _full_report()
    candidate = deepcopy(baseline)
    del candidate["summary"][field]
    assert diff_findings(baseline, candidate).review_required


@pytest.mark.parametrize("bad", [-1, True, False, 0.5, "0", None, float("nan")])
@pytest.mark.parametrize("field", ["error_count", "warning_count"])
def test_policy_and_domain_reject_invalid_finding_counts(field: str, bad: object) -> None:
    counts = {"error_count": 0, "warning_count": 0}
    counts[field] = bad
    with pytest.raises(ValueError, match="count"):
        evaluate_case_policy(
            case_id="invalid", run_status="COMPLETED", coverage_status="FULL", **counts
        )
    assert (
        evaluate_gate_decision(RunStatus.COMPLETED, CoverageReport(), **counts)
        == GateDecision.ERROR
    )


@pytest.mark.parametrize("bad", [-1, True, False, 0.5, "0", None, float("nan")])
@pytest.mark.parametrize("key", ["new", "resolved", "unchanged", "modified", "ambiguous"])
def test_policy_rejects_invalid_diff_counts(key: str, bad: object) -> None:
    with pytest.raises(ValueError, match="diff"):
        evaluate_case_policy(
            case_id="invalid",
            run_status="COMPLETED",
            coverage_status="FULL",
            error_count=0,
            warning_count=0,
            diff_summary={key: bad},
        )


@pytest.mark.parametrize("malformed", [[], [("new", 0)], {"typo": 0}, False, ""])
def test_policy_rejects_invalid_diff_shape(malformed: object) -> None:
    with pytest.raises(ValueError, match="diff"):
        evaluate_case_policy(
            case_id="invalid",
            run_status="COMPLETED",
            coverage_status="FULL",
            error_count=0,
            warning_count=0,
            diff_summary=malformed,
        )


@pytest.mark.parametrize(
    "fields",
    [
        {"total_lines": -1},
        {"total_lines": True},
        {"modeled_lines": 0.5},
        {"unmodeled_blocks": False},
        {"total_lines": 1, "modeled_lines": 2},
        {"total_lines": 1, "modeled_lines": 1, "unmodeled_blocks": 1, "first_unmodeled_line": 1},
        {"total_lines": 1, "unmodeled_blocks": 1, "first_unmodeled_line": 2},
        {"total_lines": 1, "first_unmodeled_line": 1},
        {"total_lines": 1, "unmodeled_blocks": 1},
        {"first_unmodeled_line": True},
        {"envelope_is_estimate": 0},
        {"envelope_is_estimate": True},
        {"not_evaluable": {}},
        {"not_evaluable": ["invalid"]},
        {"not_evaluable": [{"reason_code": "SYNTHETIC"}]},
        {"status": "NOT_A_STATUS"},
    ],
)
def test_domain_rejects_contradictory_coverage(fields: dict) -> None:
    assert (
        evaluate_gate_decision(RunStatus.COMPLETED, CoverageReport(**fields), 0, 0)
        == GateDecision.ERROR
    )


@pytest.mark.parametrize("bad", [None, True, "", "NOT_A_STATUS"])
def test_policy_invalid_coverage_status_rejected(bad: object) -> None:
    with pytest.raises(ValueError, match="coverage_status"):
        evaluate_case_policy(
            case_id="invalid",
            run_status="COMPLETED",
            coverage_status=bad,
            error_count=0,
            warning_count=0,
        )


def test_policy_valid_counts_and_warning_switch_preserved() -> None:
    diff = {"new": 0, "modified": 0, "ambiguous": 0, "resolved": 2, "unchanged": 1}
    result = evaluate_case_policy(
        case_id="valid",
        run_status="COMPLETED",
        coverage_status="FULL",
        error_count=0,
        warning_count=1,
        diff_summary=diff,
        policy=PolicyConfig(allow_warnings=True),
    )
    assert result.gate_decision == "PASS_SCOPE_ONLY"
    assert result.diff_summary == diff


def test_batch_policy_rejects_manually_constructed_invalid_counts() -> None:
    stale = CaseEvaluation("bad", "COMPLETED", "FULL", 0, -1, "PASS_SCOPE_ONLY")
    with pytest.raises(ValueError, match="warning_count"):
        evaluate_batch_policy([stale])
