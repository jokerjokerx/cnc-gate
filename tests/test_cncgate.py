"""Tests for CNC-Gate parser, state machine, safety rules, CLI, and MCP tools."""

from __future__ import annotations

import json
from pathlib import Path

from cncgate.cli import main as cli_main
from cncgate.config import GateConfig
from cncgate.dialects.parser import parse_gcode
from cncgate.mcp_server import cncgate_simulate_trace, cncgate_suggest_fix, cncgate_validate
from cncgate.reporters.formatter import format_sarif
from cncgate.rules.engine import validate_gcode


def test_safe_program_passes():
    gcode = """
    G90 G21 G17 G40 G49 G80
    T1 M06
    S8000 M03
    G00 X0 Y0 Z50
    G00 Z5
    G01 Z-2 F300
    G01 X20 Y20 F500
    G00 Z50
    M05
    M30
    """
    res = validate_gcode(gcode)
    assert res.error_count == 0
    assert res.warning_count == 0
    assert res.exit_code == 0
    assert res.tools_used == [1]


def test_cut_without_spindle():
    gcode = """
    G90 G21
    G00 X0 Y0 Z50
    G01 Z-5 F200
    """
    res = validate_gcode(gcode)
    assert any(d.rule_id == "ERR_CUT_WITHOUT_SPINDLE" for d in res.diagnostics)
    assert res.exit_code == 1


def test_cut_without_feed():
    gcode = """
    G90 G21
    S5000 M03
    G01 X10 Y10
    """
    res = validate_gcode(gcode)
    assert any(d.rule_id == "ERR_CUT_WITHOUT_FEED" for d in res.diagnostics)


def test_soft_limit_exceeded():
    gcode = """
    G90 G21
    G00 X450.0 Y0.0 Z50.0
    """
    res = validate_gcode(gcode)
    assert any(d.rule_id == "ERR_SOFT_LIMIT_EXCEEDED" for d in res.diagnostics)


def test_rapid_below_safe_z():
    gcode = """
    G90 G21
    G00 X0 Y0 Z10
    G00 X50 Y50
    """
    res = validate_gcode(gcode)
    assert any(d.rule_id == "WARN_RAPID_BELOW_SAFE_Z" for d in res.diagnostics)
    assert res.exit_code == 2


def test_cutter_comp_arc_entry_error():
    gcode = """
    G90 G21
    T1 M06
    S6000 M03
    G41 D1 G02 X20 Y20 R10 F300
    """
    res = validate_gcode(gcode)
    assert any(d.rule_id == "ERR_CUTTER_COMP_ARC_ENTRY_EXIT" for d in res.diagnostics)


def test_cutter_comp_interference_small_radius():
    gcode = """
    G90 G21
    T1 M06
    S6000 M03
    G41 D1 G01 X10 Y10 F300
    G03 X13 Y13 R3.0
    """
    res = validate_gcode(gcode)
    assert any(d.rule_id == "ERR_CUTTER_COMP_INTERFERENCE" for d in res.diagnostics)


def test_tool_change_spindle_on_and_low_z():
    gcode = """
    G90 G21
    S5000 M03
    G00 Z10
    T2 M06
    """
    res = validate_gcode(gcode)
    rule_ids = {d.rule_id for d in res.diagnostics}
    assert "ERR_TOOL_CHANGE_SPINDLE_ON" in rule_ids
    assert "ERR_TOOL_CHANGE_LOW_Z" in rule_ids


def test_g28_without_g91_warning():
    gcode = """
    G90 G21
    G28 Z0
    """
    res = validate_gcode(gcode)
    assert any(d.rule_id == "WARN_G28_WITHOUT_G91" for d in res.diagnostics)


def test_siemens840d_dialect_parsing():
    gcode = """
    G90 G21 ; comment
    X=10.5 Y=20.0
    """
    lines = parse_gcode(gcode, dialect="siemens840d")
    assert lines[2].get_value("X") == 10.5
    assert lines[2].get_value("Y") == 20.0


def test_coolant_required_rule():
    cfg = GateConfig()
    cfg.rules.require_coolant_on_cut = True
    gcode = """
    G90 G21
    S5000 M03
    G01 X10 F200
    """
    res = validate_gcode(gcode, config=cfg)
    assert any(d.rule_id == "WARN_CUT_WITHOUT_COOLANT" for d in res.diagnostics)


def test_sarif_output_format():
    res = validate_gcode("G01 X10")
    sarif_str = format_sarif(res, target_file="test.nc")
    sarif = json.loads(sarif_str)
    assert sarif["version"] == "2.1.0"
    assert len(sarif["runs"][0]["results"]) >= 1


def test_mcp_tools():
    gcode = "G90 G21\nG01 X10 F100"
    val = cncgate_validate(gcode)
    assert val["summary"]["errors"] >= 1
    sim = cncgate_simulate_trace(gcode)
    assert sim["total_lines"] == 2
    fix = cncgate_suggest_fix(gcode, line_number=2)
    assert len(fix["suggestions"]) >= 1


def test_clean_text_report_only_describes_the_configured_static_checks(tmp_path, capsys):
    path = tmp_path / "fixture.nc"
    path.write_text("(comment only)\n", encoding="utf-8")
    assert cli_main(["check", str(path)]) == 0
    report = capsys.readouterr().out
    assert report.splitlines()[-1] == "No diagnostics from the configured static checks."
    assert "Errors: 0 | Warnings: 0" in report


def test_cli_check_examples(tmp_path: Path):
    safe_file = Path("examples/safe_part.nc")
    out_file = tmp_path / "out.json"
    code = cli_main(["check", str(safe_file), "--format", "json", "--out", str(out_file)])
    assert code == 0
    data = json.loads(out_file.read_text(encoding="utf-8"))
    assert data["summary"]["errors"] == 0


def test_g28_then_tool_change_no_false_positives():
    gcode = """
    G90 G21 G17 G40 G49 G80
    T1 M06
    S6000 M03
    G00 X10 Y10 Z50
    G00 Z5
    G01 Z-5 F200
    M05
    G28 G91 Z0
    G90
    T2 M06
    """
    res = validate_gcode(gcode)
    assert res.error_count == 0
    assert res.warning_count == 0


def test_g20_inch_conversion_soft_limit():
    gcode = """
    G90 G20
    S5000 M03
    G01 X20.0 F10.0
    """
    res = validate_gcode(gcode)
    assert any(d.rule_id == "ERR_SOFT_LIMIT_EXCEEDED" for d in res.diagnostics)


def test_canned_cycle_g81_requires_spindle():
    gcode = """
    G90 G21
    G00 X0 Y0 Z50
    G81 X10 Y10 Z-10 R2 F100
    G80
    """
    res = validate_gcode(gcode)
    assert any(d.rule_id == "ERR_CUT_WITHOUT_SPINDLE" for d in res.diagnostics)


def test_create_mcp_server_works():
    from cncgate.mcp_server import create_mcp_server

    server = create_mcp_server()
    assert server is not None


def test_cli_missing_config_returns_1():
    code = cli_main(["check", "examples/safe_part.nc", "--config", "nonexistent.toml"])
    assert code == 1


def test_g20_inch_feed_and_cutter_comp_radius():
    gcode = """
    G90 G20
    T1 M06
    S5000 M03
    G00 X0.0 Y0.0 Z1.9
    G41 D1 G01 X1.0 Y1.0 F10.0
    G02 X1.5 Y1.5 R0.5
    G40 G01 X3.0 Y1.5
    M05
    """
    res = validate_gcode(gcode)
    assert res.error_count == 0
    # Total cut distance is ~2.414 in + 1.0 in = ~3.414 in at 10 ipm -> ~0.34 min (not 7+ min)
    assert res.estimated_cut_time_min < 1.0


def test_canned_cycle_cancelled_by_g00_and_reports_g81():
    gcode = """
    G90 G21
    G00 X0 Y0 Z50
    G81 X10 Y10 Z-10 R2 F100
    S5000 M03
    G00 X20 Y20 Z5
    """
    res = validate_gcode(gcode)
    spindle_errs = [d for d in res.diagnostics if d.rule_id == "ERR_CUT_WITHOUT_SPINDLE"]
    assert len(spindle_errs) == 1
    assert "(G81)" in spindle_errs[0].message
    assert any(d.rule_id == "WARN_RAPID_BELOW_SAFE_Z" for d in res.diagnostics)


def test_arc_midpoint_overtravel_detected():
    gcode = """
    G90 G21
    G00 X390 Y-20 Z50
    S1000 M03
    G03 X390 Y20 I0 J20 F100
    """
    res = validate_gcode(gcode)
    assert any(d.rule_id == "ERR_SOFT_LIMIT_EXCEEDED" for d in res.diagnostics)
    assert res.envelope["max"]["x"] > 400.0


def test_full_circle_without_spindle_detected():
    gcode = """
    G90 G21
    G02 I10 J0 F100
    """
    res = validate_gcode(gcode)
    assert any(d.rule_id == "ERR_CUT_WITHOUT_SPINDLE" for d in res.diagnostics)


def test_fractional_g_code_not_rounded():
    gcode = """
    G90 G00 X-200
    G91.1
    G00 X500
    """
    res = validate_gcode(gcode)
    assert any(d.rule_id == "ERR_SOFT_LIMIT_EXCEEDED" for d in res.diagnostics)


def test_unparsed_expression_detected():
    gcode = """
    G90 G21
    G00 X[450+50]
    """
    res = validate_gcode(gcode)
    assert any(d.rule_id == "ERR_UNPARSED_TOKEN" for d in res.diagnostics)


def test_g28_intermediate_overtravel_detected():
    gcode = """
    G91 G28 X500
    """
    res = validate_gcode(gcode)
    assert any(d.rule_id == "ERR_SOFT_LIMIT_EXCEEDED" for d in res.diagnostics)


def test_g92_offset_overtravel_detected():
    gcode = """
    G90 G21
    G00 X390
    G92 X0
    G00 X20
    """
    res = validate_gcode(gcode)
    assert any(d.rule_id == "ERR_SOFT_LIMIT_EXCEEDED" for d in res.diagnostics)


def test_canned_cycle_r_plane_overtravel_detected():
    gcode = """
    G90 G21
    M03 S1000
    G99 G81 X1 Z-5 R100 F100
    """
    res = validate_gcode(gcode)
    assert any(d.rule_id == "ERR_SOFT_LIMIT_EXCEEDED" for d in res.diagnostics)


def test_invalid_arc_geometry_detected():
    gcode = """
    G90 G21
    M03 S1000
    G02 X20 R2 F100
    """
    res = validate_gcode(gcode)
    assert any(d.rule_id == "ERR_INVALID_ARC_GEOMETRY" for d in res.diagnostics)


def test_program_end_stops_analysis():
    gcode = """
    G90 G21
    M30
    G00 X500
    """
    res = validate_gcode(gcode)
    assert res.error_count == 0


def test_cli_cannot_overwrite_input_file(tmp_path: Path):
    nc = tmp_path / "part.nc"
    nc.write_text("G90 G21\nG00 X0\n", encoding="utf-8")
    code = cli_main(["check", str(nc), "--out", str(nc)])
    assert code == 1
    assert "G90 G21" in nc.read_text(encoding="utf-8")


def test_arc_helical_z_and_ab_soft_limit_not_skipped():
    gcode = """
    G90 G21
    M03 S1000
    G17 G02 X10 Z60 R5 F100
    """
    res = validate_gcode(gcode)
    assert any(
        d.rule_id == "ERR_SOFT_LIMIT_EXCEEDED" and "Z-axis" in d.message for d in res.diagnostics
    )


def test_g90_1_absolute_arc_center_overtravel():
    gcode = """
    G90 G21
    G00 X390 Y0 Z50
    G90.1
    M03 S1000
    G02 I-10 J0 F100
    """
    res = validate_gcode(gcode)
    assert any(d.rule_id == "ERR_SOFT_LIMIT_EXCEEDED" for d in res.diagnostics)
    assert res.envelope["min"]["x"] < -400.0


def test_g92_1_cancels_offset():
    gcode = """
    G90 G21
    G00 X-200
    G92 X0
    G92.1
    G00 X500
    """
    res = validate_gcode(gcode)
    assert any(d.rule_id == "ERR_SOFT_LIMIT_EXCEEDED" for d in res.diagnostics)


def test_canned_cycle_l_repeats_and_incremental_r():
    gcode = """
    G90 G21
    M03 S1000
    G91 G99 G81 X150 Z-10 R-5 L3 F100
    """
    res = validate_gcode(gcode)
    assert res.envelope["max"]["x"] == 450.0
    assert any(d.rule_id == "ERR_SOFT_LIMIT_EXCEEDED" for d in res.diagnostics)


def test_multi_turn_arc_p_parameter():
    gcode = """
    G90 G21
    G00 X390 Y-20 Z50
    M03 S1000
    G02 X390 Y20 I0 J20 P2 F100
    """
    res = validate_gcode(gcode)
    assert res.envelope["max"]["x"] == 410.0
    assert any(d.rule_id == "ERR_SOFT_LIMIT_EXCEEDED" for d in res.diagnostics)


def test_non_motion_m05_m30_under_g02_no_false_arc_error():
    gcode = """
    G90 G21
    M03 S1000
    G02 X10 R5 F100
    M05
    M30
    """
    res = validate_gcode(gcode)
    assert not any(d.rule_id == "ERR_INVALID_ARC_GEOMETRY" for d in res.diagnostics)


def test_outer_cutter_comp_no_false_interference():
    gcode = """
    G90 G21
    T1 M06
    M03 S1000
    G41 D1 G01 X10 F100
    G02 X14 Y0 R3
    """
    res = validate_gcode(gcode)
    assert not any(d.rule_id == "ERR_CUTTER_COMP_INTERFERENCE" for d in res.diagnostics)


def test_unknown_d_register_flagged_on_enable():
    gcode = """
    G90 G21
    M03 S1000
    G41 D99 G01 X20 F100
    """
    res = validate_gcode(gcode)
    assert any(d.rule_id == "ERR_UNKNOWN_TOOL_OFFSET" for d in res.diagnostics)


def test_unknown_gcode_duplicate_axis_and_modal_conflict():
    gcode = """
    G999 X1
    G00 X500 X10
    G00 G01 X10 F100 M03 S1000
    """
    res = validate_gcode(gcode)
    rule_ids = {d.rule_id for d in res.diagnostics}
    assert "ERR_UNKNOWN_GCODE" in rule_ids
    assert "ERR_DUPLICATE_AXIS" in rule_ids
    assert "ERR_CONFLICTING_MODAL_CODES" in rule_ids
