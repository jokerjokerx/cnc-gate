"""Tests for Route B: G82/G83 canned cycles and cncgate evidence-index CLI."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from cncgate.cli import main as cli_main
from cncgate.rules.engine import validate_gcode


def test_g82_dwell_drilling_and_validation() -> None:
    # 10mm travel at F60 = 10/60 min; plus P3.0s dwell = 3/60 min => 13/60 = 0.2167 min
    ok_gcode = (
        "G21 G90 G17\nM03 S1200\nG00 Z50.0\nG99 G82 X10.0 Y10.0 Z-5.0 R5.0 P3.0 F60.0\nG80\nM30\n"
    )
    ok_res = validate_gcode(ok_gcode)
    assert ok_res.exit_code == 0
    assert ok_res.envelope["min"]["z"] == -5.0
    assert ok_res.estimated_cut_time_min == pytest.approx(13.0 / 60.0, abs=1e-4)

    neg_p = "G21 G90 G17\nM03 S1200\nG82 X10.0 Y10.0 Z-5.0 R5.0 P-1.0 F60.0\nM30\n"
    neg_res = validate_gcode(neg_p)
    assert neg_res.exit_code == 1
    assert any(d.rule_id == "ERR_INVALID_PARAMETER" for d in neg_res.diagnostics)

    over_z = "G21 G90 G17\nM03 S1200\nG82 X10.0 Y10.0 Z-350.0 R5.0 P1.0 F60.0\nM30\n"
    over_res = validate_gcode(over_z)
    assert over_res.exit_code == 1
    assert any(d.rule_id == "ERR_SOFT_LIMIT_EXCEEDED" for d in over_res.diagnostics)


def test_g83_peck_drilling_and_validation() -> None:
    ok_gcode = (
        "G21 G90 G17\n"
        "M03 S1200\n"
        "G00 Z50.0\n"
        "G98 G83 X10.0 Y10.0 Z-15.0 R2.0 Q3.0 F120.0\n"
        "X20.0 Y20.0\n"
        "G80\n"
        "M30\n"
    )
    ok_res = validate_gcode(ok_gcode)
    assert ok_res.exit_code == 0
    assert ok_res.envelope["min"]["z"] == -15.0

    missing_q = "G21 G90 G17\nM03 S1200\nG83 X10.0 Y10.0 Z-15.0 R2.0 F120.0\nM30\n"
    miss_res = validate_gcode(missing_q)
    assert miss_res.exit_code == 1
    assert any(d.rule_id == "ERR_INVALID_PARAMETER" for d in miss_res.diagnostics)

    bad_q = "G21 G90 G17\nM03 S1200\nG83 X10.0 Y10.0 Z-15.0 R2.0 Q0.0 F120.0\nM30\n"
    bad_res = validate_gcode(bad_q)
    assert bad_res.exit_code == 1
    assert any(d.rule_id == "ERR_INVALID_PARAMETER" for d in bad_res.diagnostics)

    over_z = "G21 G90 G17\nM03 S1200\nG83 X10.0 Y10.0 Z-350.0 R2.0 Q2.0 F120.0\nM30\n"
    over_res = validate_gcode(over_z)
    assert over_res.exit_code == 1
    assert any(d.rule_id == "ERR_SOFT_LIMIT_EXCEEDED" for d in over_res.diagnostics)


def test_g84_still_explicitly_rejected() -> None:
    res = validate_gcode("G21 G90 G17\nM03 S1200\nG84 X10.0 Y10.0 Z-10.0 R2.0 F100.0\nM30\n")
    assert res.exit_code == 1
    assert any(d.rule_id == "ERR_UNSUPPORTED_GCODE" for d in res.diagnostics)


def test_evidence_index_cli_build_and_validate_roundtrip(tmp_path: Path, capsys: object) -> None:
    art1 = tmp_path / "cncgate-v2.json"
    art1.write_text('{"report_schema": 2}\n', encoding="utf-8")
    art2 = tmp_path / "stepdiff.json"
    art2.write_text('{"diff": []}\n', encoding="utf-8")
    out_index = tmp_path / "shared-index.json"

    rc = cli_main(
        [
            "evidence-index",
            "build",
            "--work-order",
            "WO-ROUTE-B-1",
            "--entry",
            f"cnc-gate:0.2.1:static_gcode_lint:PASS_SCOPE_ONLY:{art1}",
            "--entry",
            f"stepdiff:0.1.0:cad_geometry_diff:DIFF_REVIEWED:{art2}",
            "--out",
            str(out_index),
        ]
    )
    assert rc == 0
    _ = capsys.readouterr()  # type: ignore[attr-defined]

    saved = json.loads(out_index.read_text(encoding="utf-8"))
    assert saved["work_order_id"] == "WO-ROUTE-B-1"
    refs = {e["tool_name"]: e for e in saved["entries"]}
    assert refs["cnc-gate"]["artifact_ref"] == "cncgate-v2.json"
    assert refs["cnc-gate"]["artifact_sha256"] == hashlib.sha256(art1.read_bytes()).hexdigest()
    assert refs["stepdiff"]["artifact_ref"] == "stepdiff.json"

    rc_val = cli_main(["evidence-index", "validate", str(out_index)])
    assert rc_val == 0
    val_out = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert val_out["valid"] is True
    assert val_out["entries"] == 2


def test_evidence_index_cli_rejects_unified_green_and_absolute_path(tmp_path: Path) -> None:
    bad_green = tmp_path / "bad_green.json"
    bad_green.write_text(
        json.dumps(
            {
                "index_schema": 1,
                "work_order_id": "WO-1",
                "non_certification_notice": "notice",
                "overall_green": True,
                "entries": [],
            }
        ),
        encoding="utf-8",
    )
    assert cli_main(["evidence-index", "validate", str(bad_green)]) == 2

    bad_abs = tmp_path / "bad_abs.json"
    bad_abs.write_text(
        json.dumps(
            {
                "index_schema": 1,
                "work_order_id": "WO-1",
                "non_certification_notice": "notice",
                "entries": [
                    {
                        "tool_name": "cnc-gate",
                        "tool_version": "0.2.1",
                        "declared_scope": "static",
                        "independent_status": "PASS_SCOPE_ONLY",
                        "artifact_ref": "C:\\secret\\report.json",
                        "artifact_sha256": "a" * 64,
                        "recorded_at_utc": "2026-12-30T12:00:00Z",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    assert cli_main(["evidence-index", "validate", str(bad_abs)]) == 2

    missing_rc = cli_main(
        [
            "evidence-index",
            "build",
            "--work-order",
            "WO-1",
            "--entry",
            f"cnc-gate:0.2.1:static:PASS:{tmp_path / 'missing.json'}",
            "--out",
            str(tmp_path / "out.json"),
        ]
    )
    assert missing_rc == 2
