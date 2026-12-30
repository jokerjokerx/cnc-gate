"""Fast unit tests for CG-403 policy evaluation and CG-404 benchmark harness."""

from __future__ import annotations

import csv
import hashlib
import io

import pytest

from cncgate.domain import AnalysisLimits
from cncgate.policy import (
    PolicyConfig,
    evaluate_batch_policy,
    evaluate_case_policy,
    load_policy,
)
from scripts.bench_v04 import (
    CSV_COLUMNS,
    benchmark_scale,
    format_csv,
    generate_synthetic_gcode,
)


def test_generate_synthetic_gcode_deterministic_sha256() -> None:
    g1 = generate_synthetic_gcode(1000, seed=20260401)
    g2 = generate_synthetic_gcode(1000, seed=20260401)
    assert g1 == g2
    assert len(g1.splitlines()) == 1000
    assert (
        hashlib.sha256(g1.encode("utf-8")).hexdigest()
        == hashlib.sha256(g2.encode("utf-8")).hexdigest()
    )


def test_benchmark_1k_row_structure_and_csv() -> None:
    row = benchmark_scale(1000, warm_runs=2)
    assert set(row) == set(CSV_COLUMNS)
    assert row["scale_lines"] == 1000
    assert row["run_status"] == "COMPLETED"
    assert row["gate_decision"] == "PASS_SCOPE_ONLY"
    assert float(row["cold_ms"]) >= 0.0
    assert float(row["warm_median_ms"]) >= 0.0
    assert float(row["peak_tracemalloc_kib"]) > 0.0

    csv_text = format_csv([row])
    parsed = list(csv.DictReader(io.StringIO(csv_text)))
    assert len(parsed) == 1
    assert tuple(parsed[0].keys()) == CSV_COLUMNS


def test_benchmark_bounded_budget_exhaustion() -> None:
    row = benchmark_scale(
        2000,
        warm_runs=1,
        limits=AnalysisLimits(max_lines=100),
        budget_note="budget_exhaustion_max_lines=100",
    )
    assert row["run_status"] == "BUDGET_EXHAUSTED"
    assert row["gate_decision"] == "ERROR"
    assert row["budget_policy_note"] == "budget_exhaustion_max_lines=100"


def test_load_policy_valid_and_rejections(tmp_path) -> None:
    default_pol = load_policy()
    assert default_pol == PolicyConfig()

    good = tmp_path / "policy.toml"
    good.write_text(
        '[policy]\npolicy_version = "v0.4-ci"\nallow_warnings = true\nfail_on_ambiguous = false\n',
        encoding="utf-8",
    )
    loaded = load_policy(good)
    assert loaded.policy_version == "v0.4-ci"
    assert loaded.allow_warnings is True
    assert loaded.fail_on_ambiguous is False

    bad_key = tmp_path / "bad_key.toml"
    bad_key.write_text("[policy]\nunknown_switch = true\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Unknown policy key"):
        load_policy(bad_key)

    bad_type = tmp_path / "bad_type.toml"
    bad_type.write_text('[policy]\nallow_warnings = "yes"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="must be a boolean"):
        load_policy(bad_type)


def test_policy_worst_case_fold_and_switches() -> None:
    c_pass = evaluate_case_policy(
        case_id="safe.nc",
        run_status="COMPLETED",
        coverage_status="FULL",
        error_count=0,
        warning_count=0,
    )
    assert c_pass.gate_decision == "PASS_SCOPE_ONLY"

    c_warn_allowed = evaluate_case_policy(
        case_id="warn.nc",
        run_status="COMPLETED",
        coverage_status="FULL",
        error_count=0,
        warning_count=1,
        policy=PolicyConfig(allow_warnings=True),
    )
    assert c_warn_allowed.gate_decision == "PASS_SCOPE_ONLY"

    c_ambig = evaluate_case_policy(
        case_id="diff.json",
        run_status="COMPLETED",
        coverage_status="FULL",
        error_count=0,
        warning_count=0,
        diff_summary={"ambiguous": 1},
        policy=PolicyConfig(fail_on_ambiguous=True),
    )
    assert c_ambig.gate_decision == "FAIL_FINDINGS"

    c_err = evaluate_case_policy(
        case_id="big.nc",
        run_status="BUDGET_EXHAUSTED",
        coverage_status="UNKNOWN",
        error_count=0,
        warning_count=0,
    )
    assert c_err.gate_decision == "ERROR"

    batch = evaluate_batch_policy([c_pass, c_ambig, c_err])
    assert batch.gate_decision == "ERROR"
    assert batch.execution_errors_present is True
    assert batch.ambiguity_present is True
    assert batch.human_review_record_template["physical_machine_approval"] is False

    empty_batch = evaluate_batch_policy([])
    assert empty_batch.gate_decision == "REVIEW_REQUIRED"
