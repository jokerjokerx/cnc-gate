"""Tests for CG-401 finding-level diffing and duplicate N-block number detection."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cncgate.reporters.compare import ReportError, compare_findings_with_provenance
from cncgate.reporters.finding_diff import diff_findings, format_finding_changes
from cncgate.reporters.report_v2 import format_v2_json, format_v2_redacted_json
from cncgate.rules.engine import validate_gcode
from cncgate.service import analyze_gcode

REPO_ROOT = Path(__file__).resolve().parent.parent
T04_FIXTURE = REPO_ROOT / "tests" / "fixtures" / "golden" / "T04_duplicate_ambiguous_blocks.nc"


def _write_v2(tmp_path: Path, name: str, gcode: str) -> Path:
    report = analyze_gcode(gcode)
    path = tmp_path / name
    path.write_text(format_v2_json(report), encoding="utf-8")
    return path


def test_t04_duplicate_block_numbers_detected() -> None:
    gcode = T04_FIXTURE.read_text(encoding="utf-8")
    result = validate_gcode(gcode)
    dup_diags = [d for d in result.diagnostics if d.rule_id == "ERR_DUPLICATE_BLOCK_NUMBER"]
    assert [d.line for d in dup_diags] == [7, 9]
    assert "N10" in dup_diags[0].message


def test_t02_swapped_finding_detected(tmp_path: Path) -> None:
    base_gcode = "G90 G21 G17\nM03 S1000\nG00 X450.0 Z50.0\nM30\n"
    cand_gcode = "G90 G21 G17\nM03 S1000\nG00 Y300.0 Z50.0\nM30\n"
    base_path = _write_v2(tmp_path, "base.json", base_gcode)
    cand_path = _write_v2(tmp_path, "cand.json", cand_gcode)

    cs = compare_findings_with_provenance(base_path, cand_path, require_provenance=True)
    assert cs.summary_counts["new"] == 1
    assert cs.summary_counts["resolved"] == 1
    assert cs.exit_code == 1
    resolved = next(c for c in cs.changes if c.status == "resolved")
    assert "risk" not in resolved.reason.lower()


def test_line_shift_with_comments_and_blanks_is_unchanged(tmp_path: Path) -> None:
    base_gcode = "G90 G21 G17\nM03 S1000\nN10 G00 X450.0 Z50.0\nM30\n"
    cand_gcode = (
        "(added header comment)\n\n"
        "G90 G21 G17\nM03 S1000\n"
        "N99 G00 X450.0 Z50.0 ; trailing comment\nM30\n"
    )
    base_path = _write_v2(tmp_path, "base.json", base_gcode)
    cand_path = _write_v2(tmp_path, "cand.json", cand_gcode)

    cs = compare_findings_with_provenance(base_path, cand_path)
    assert cs.summary_counts["unchanged"] == 1
    assert cs.exit_code == 0


def test_duplicate_identical_blocks_marked_ambiguous_and_visible_with_increases_only(
    tmp_path: Path,
) -> None:
    gcode = "G90 G21 G17\nM03 S1000\nG00 X450.0 Z50.0\nG00 X450.0 Z50.0\nM30\n"
    base_path = _write_v2(tmp_path, "base.json", gcode)
    cand_path = _write_v2(tmp_path, "cand.json", gcode)

    cs = compare_findings_with_provenance(base_path, cand_path)
    assert cs.has_ambiguous is True
    assert cs.review_required is True
    assert cs.exit_code == 1

    inc_json = json.loads(format_finding_changes(cs, "json", increases_only=True))
    assert inc_json["review_required"] is True
    assert any(c["status"] == "ambiguous" for c in inc_json["changes"])


def test_severity_or_message_change_marked_modified() -> None:
    base = {
        "report_schema": 2,
        "summary": {"errors": 1, "warnings": 0},
        "diagnostics": [
            {
                "line": 3,
                "rule_id": "ERR_SOFT_LIMIT_EXCEEDED",
                "severity": "ERROR",
                "message": "Old message",
                "raw_line": "G00 X450.0",
                "modal_snapshot": {
                    "wcs": "G54",
                    "motion_mode": "G00",
                    "plane": "G17",
                    "tool_number": 0,
                },
            }
        ],
    }
    cand = {
        "report_schema": 2,
        "summary": {"errors": 0, "warnings": 1},
        "coverage": {"status": "PARTIAL_UNSUPPORTED"},
        "diagnostics": [
            {
                "line": 3,
                "rule_id": "ERR_SOFT_LIMIT_EXCEEDED",
                "severity": "WARNING",
                "message": "New message",
                "raw_line": "G00 X450.0",
                "modal_snapshot": {
                    "wcs": "G54",
                    "motion_mode": "G00",
                    "plane": "G17",
                    "tool_number": 0,
                },
            }
        ],
    }
    cs = diff_findings(base, cand)
    assert cs.has_modified is True
    assert cs.summary_counts["modified"] == 1
    assert cs.review_required is True
    assert cs.coverage_note is not None
    assert cs.exit_code == 1


def test_counts_only_and_schema_mismatch_rejected(tmp_path: Path) -> None:
    gcode = "G90 G21 G17\nG00 X450.0 Z50.0\nM30\n"
    rep = analyze_gcode(gcode)
    full_path = _write_v2(tmp_path, "full.json", gcode)
    redacted_path = tmp_path / "redacted.json"
    redacted_path.write_text(format_v2_redacted_json(rep), encoding="utf-8")

    with pytest.raises(ReportError, match="counts-only"):
        compare_findings_with_provenance(full_path, redacted_path)

    v1_path = tmp_path / "v1.json"
    v1_path.write_text(
        json.dumps(
            {
                "summary": {"errors": 0, "warnings": 0, "exit_code": 0},
                "diagnostics": [],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ReportError, match="different report schemas"):
        compare_findings_with_provenance(v1_path, full_path)
