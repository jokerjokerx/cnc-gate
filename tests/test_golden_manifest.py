"""Golden manifest schema, SHA-256 integrity, and v0.2.1 baseline/known-gap verification."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from cncgate.cli import main as cli_main
from cncgate.config import GateConfig
from cncgate.domain import CoverageStatus, RunStatus
from cncgate.mcp_server import cncgate_validate
from cncgate.reporters.compare import compare_findings_with_provenance, compare_with_provenance
from cncgate.reporters.report_v2 import format_v2_redacted_json
from cncgate.rules.engine import validate_gcode
from cncgate.service import analyze_gcode

GOLDEN_DIR = Path(__file__).parent / "fixtures" / "golden"
MANIFEST_PATH = GOLDEN_DIR / "manifest.json"

REQUIRED_FIELDS = {
    "case_id",
    "category",
    "evidence_source",
    "source_license",
    "expected_execution",
    "expected_coverage",
    "expected_findings",
    "expected_review",
    "tolerance",
    "reviewer_role",
    "fixture_sha256",
    "baseline_v021_status",
    "target_milestone",
}


def _load_manifest() -> dict:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def _cases_by_id() -> dict[str, dict]:
    return {case["case_id"]: case for case in _load_manifest()["cases"]}


def test_manifest_schema_and_all_16_categories() -> None:
    manifest = _load_manifest()
    cases = manifest["cases"]
    assert len(cases) == 16

    seen_categories: set[str] = set()
    for case in cases:
        missing = REQUIRED_FIELDS - set(case.keys())
        assert not missing, f"{case.get('case_id')} missing fields: {missing}"
        assert case["baseline_v021_status"] in ("SUPPORTED", "KNOWN_GAP")
        assert case["target_milestone"] in ("V0.2.1", "V0.3", "V0.4")
        assert isinstance(case["fixture_sha256"], dict) and case["fixture_sha256"]
        prefix = case["category"].split("_", 1)[0]
        seen_categories.add(prefix)

    expected_prefixes = {f"T{i:02d}" for i in range(1, 17)}
    assert seen_categories == expected_prefixes


def test_golden_fixture_sha256_integrity() -> None:
    manifest = _load_manifest()
    referenced_files: set[str] = set()
    for case in manifest["cases"]:
        for rel_name, expected_sha in case["fixture_sha256"].items():
            fixture_path = GOLDEN_DIR / rel_name
            assert fixture_path.is_file(), f"Missing fixture file: {rel_name}"
            actual_sha = hashlib.sha256(fixture_path.read_bytes()).hexdigest()
            assert actual_sha == expected_sha, (
                f"SHA-256 mismatch for {rel_name}: expected {expected_sha}, got {actual_sha}"
            )
            referenced_files.add(rel_name)

    disk_files = {p.name for p in GOLDEN_DIR.iterdir() if p.is_file() and p.name != "manifest.json"}
    assert disk_files == referenced_files, (
        f"Unreferenced files on disk: {disk_files - referenced_files}"
    )


@pytest.mark.parametrize(
    "case_id",
    [
        "CG-GOLD-T01",
        "CG-GOLD-T03",
        "CG-GOLD-T05",
        "CG-GOLD-T06",
        "CG-GOLD-T07",
        "CG-GOLD-T08",
        "CG-GOLD-T10",
    ],
)
def test_supported_gcode_golden_cases_exact_match(case_id: str) -> None:
    case = _cases_by_id()[case_id]
    assert case["baseline_v021_status"] == "SUPPORTED"

    rel_name = next(iter(case["fixture_sha256"]))
    gcode_text = (GOLDEN_DIR / rel_name).read_text(encoding="utf-8-sig")
    dialect = case["expected_execution"]["dialect"]
    result = validate_gcode(gcode_text, dialect=dialect, config=GateConfig())

    assert result.exit_code == case["expected_execution"]["exit_code"]
    assert result.error_count == case["expected_execution"]["error_count"]
    assert result.warning_count == case["expected_execution"]["warning_count"]

    actual_findings = [
        {"line": d.line, "severity": d.severity.value, "rule_id": d.rule_id}
        for d in result.diagnostics
    ]
    assert actual_findings == case["expected_findings"]


def test_supported_t11_malformed_toml_and_duplicate_json(tmp_path: Path) -> None:
    case = _cases_by_id()["CG-GOLD-T11"]
    assert case["baseline_v021_status"] == "SUPPORTED"

    bad_toml = GOLDEN_DIR / "T11_malformed_config.toml"
    dup_json = GOLDEN_DIR / "T11_duplicate_keys.json"
    baseline_json = tmp_path / "base.json"
    baseline_json.write_text(
        '{"summary":{"errors":0,"warnings":0},"diagnostics":[]}', encoding="utf-8"
    )

    assert (
        cli_main(["profile", "--config", str(bad_toml)])
        == case["expected_execution"]["profile_exit_code"]
    )
    assert (
        cli_main(["compare", str(baseline_json), str(dup_json)])
        == case["expected_execution"]["compare_exit_code"]
    )


def test_supported_t12_cli_exit_code_and_output_conflict() -> None:
    case = _cases_by_id()["CG-GOLD-T12"]
    assert case["baseline_v021_status"] == "SUPPORTED"

    target = GOLDEN_DIR / "T12_cli_warnings_only.nc"
    assert cli_main(["check", str(target)]) == case["expected_execution"]["exit_code"]
    assert (
        cli_main(["check", str(target), "--out", str(target)])
        == case["expected_execution"]["conflict_exit_code"]
    )


def test_supported_t15_utf8_bom_and_chinese_comments() -> None:
    case = _cases_by_id()["CG-GOLD-T15"]
    assert case["baseline_v021_status"] == "SUPPORTED"

    target = GOLDEN_DIR / "T15_utf8_bom_chinese.nc"
    assert target.read_bytes().startswith(b"\xef\xbb\xbf")
    assert cli_main(["check", str(target)]) == case["expected_execution"]["exit_code"]


def test_supported_t16_provenance_mismatch_rejected() -> None:
    case = _cases_by_id()["CG-GOLD-T16"]
    assert case["baseline_v021_status"] == "SUPPORTED"

    base = GOLDEN_DIR / "T16_provenance_baseline.json"
    mismatch = GOLDEN_DIR / "T16_provenance_mismatch.json"
    assert (
        cli_main(["compare", "--require-provenance", str(base), str(mismatch)])
        == case["expected_execution"]["exit_code"]
    )


def test_supported_t02_compare_detects_swapped_findings() -> None:
    case = _cases_by_id()["CG-GOLD-T02"]
    assert case["baseline_v021_status"] == "SUPPORTED"
    assert case["target_milestone"] == "V0.4"

    base = GOLDEN_DIR / "T02_compare_baseline.json"
    cand = GOLDEN_DIR / "T02_compare_candidate.json"
    # v0.2.1 --match counts contract remains intact (0 count changes)
    counts_changes, _ = compare_with_provenance(base, cand, require_provenance=True)
    assert counts_changes == []
    # V0.4 --match findings detects the swapped finding locations
    changeset = compare_findings_with_provenance(base, cand, require_provenance=True)
    assert changeset.summary_counts["new"] == 1
    assert changeset.summary_counts["resolved"] == 1
    assert changeset.exit_code == 1


def test_supported_t04_duplicate_block_number_detected() -> None:
    case = _cases_by_id()["CG-GOLD-T04"]
    assert case["baseline_v021_status"] == "SUPPORTED"
    assert case["target_milestone"] == "V0.4"

    gcode = (GOLDEN_DIR / "T04_duplicate_ambiguous_blocks.nc").read_text(encoding="utf-8")
    res = validate_gcode(gcode, config=GateConfig())
    assert res.exit_code == case["expected_execution"]["exit_code"]
    assert res.error_count == case["expected_execution"]["error_count"]
    assert [(d.line, d.rule_id) for d in res.diagnostics] == [
        (7, "ERR_DUPLICATE_BLOCK_NUMBER"),
        (9, "ERR_DUPLICATE_BLOCK_NUMBER"),
    ]


def test_supported_t09_post_error_unknown_propagation() -> None:
    case = _cases_by_id()["CG-GOLD-T09"]
    assert case["baseline_v021_status"] == "SUPPORTED"
    assert case["target_milestone"] == "V0.3"

    gcode = (GOLDEN_DIR / "T09_post_error_unknown_prop.nc").read_text(encoding="utf-8")
    res = validate_gcode(gcode, config=GateConfig())
    assert res.exit_code == case["expected_execution"]["exit_code"]
    assert [d.rule_id for d in res.diagnostics] == ["ERR_UNPARSED_TOKEN"]
    assert res.run_status == RunStatus.PARTIAL
    assert res.coverage.status == CoverageStatus.DEGRADED_POST_ERROR
    assert res.coverage.first_unmodeled_line == 7
    assert res.coverage.envelope_is_estimate is True


def test_supported_t13_v2_redaction_blocks_sensitive_sentinels() -> None:
    case = _cases_by_id()["CG-GOLD-T13"]
    assert case["baseline_v021_status"] == "SUPPORTED"
    assert case["target_milestone"] == "V0.3"

    gcode = (GOLDEN_DIR / "T13_sensitive_sentinels.nc").read_text(encoding="utf-8")
    report = analyze_gcode(gcode, config=GateConfig())
    redacted_json = format_v2_redacted_json(report)
    assert "FICTIONAL-CUSTOMER-ACME" not in redacted_json
    assert r"C:\FICTIONAL_SECRET_PATH\part.nc" not in redacted_json
    assert "FICTIONAL_SECRET_PATH" not in redacted_json


def test_supported_t14_mcp_blocks_out_of_scope_config_path() -> None:
    case = _cases_by_id()["CG-GOLD-T14"]
    assert case["baseline_v021_status"] == "SUPPORTED"
    assert case["target_milestone"] == "V0.3"

    out_of_scope_cfg = GOLDEN_DIR / "T14_mcp_out_of_scope_config.toml"
    out = cncgate_validate("G90 G21 G17\nG00 X500.0 Y0.0\nM30\n", config_path=str(out_of_scope_cfg))
    assert out["error_code"] == "ERR_MCP_CONFIG_PATH_FORBIDDEN"
    assert out["run_status"] == "ABORTED_CONFIG_ERROR"
    assert out["gate_decision"] == "ERROR"
