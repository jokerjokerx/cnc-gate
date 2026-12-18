"""Integration checks for offsets, validation boundaries and cycle state."""

import pytest

from cncgate.cli import main
from cncgate.config import GateConfig, load_config
from cncgate.dialects.parser import parse_gcode
from cncgate.rules.engine import validate_gcode
from cncgate.state_machine.modal import ModalStateMachine


def simulate(text, cfg=None):
    sm = ModalStateMachine(cfg)
    for block in parse_gcode(text, "linuxcnc"):
        sm.step(block)
    return sm.state


@pytest.mark.parametrize(
    ("command", "rule"),
    [
        ("G54.1 P2", "ERR_UNSUPPORTED_GCODE"),
        ("G43 H2", "ERR_UNSUPPORTED_GCODE"),
        ("G95", "ERR_UNSUPPORTED_GCODE"),
        ("G59.2", "ERR_MISSING_WORK_OFFSET"),
        ("G54 G55", "ERR_CONFLICTING_MODAL_CODES"),
        ("G90.1 G91.1", "ERR_CONFLICTING_MODAL_CODES"),
        ("G98 G99", "ERR_CONFLICTING_MODAL_CODES"),
        ("G1 G81 Z-2 R5", "ERR_CONFLICTING_MODAL_CODES"),
        ("G1 X10 G41 D1.5", "ERR_INVALID_PARAMETER"),
        ("G81 Z-10 R2 L1.1", "ERR_INVALID_PARAMETER"),
        ("G2 X10 R5 P0", "ERR_INVALID_PARAMETER"),
        ("G2 X10 R5 P-1", "ERR_INVALID_PARAMETER"),
        ("G2 X10 R5 P1.0000000001", "ERR_INVALID_PARAMETER"),
        ("G81 R2 X10", "ERR_INVALID_PARAMETER"),
        ("G81 Z5 R2", "ERR_INVALID_PARAMETER"),
        ("G90.1 G18 G2 X10 I5", "ERR_INVALID_PARAMETER"),
        ("G90.1 G19 G2 Y10 J5", "ERR_INVALID_PARAMETER"),
        ("G80\nX10", "ERR_INVALID_PARAMETER"),
        ("G92", "ERR_INVALID_PARAMETER"),
        ("G999", "ERR_UNKNOWN_GCODE"),
        ("G0 X" + "9" * 400, "ERR_UNPARSED_TOKEN"),
    ],
)
def test_validation(command, rule):
    result = validate_gcode("M3 S1000 F100\n" + command)
    assert result.exit_code == 1
    assert rule in {d.rule_id for d in result.diagnostics}


def test_dynamic_compensation_and_cancel():
    text = "G43.1 Z10\nG0 Z45"
    assert simulate("G43.1 Z10").pos_z == 50
    assert simulate(text).pos_z == 55
    assert validate_gcode(text).error_count == 1
    assert simulate(text + "\nG49\nG0 Z45").pos_z == 45


def test_g92_restore_and_clear():
    text = "G0 B170\nG92 B0\nG92.2\nG92.2\nG92.3\nG0 B20"
    assert simulate(text).pos_b == 190
    assert validate_gcode(text).error_count == 1
    assert simulate(text + "\nG92.1\nG92.3\nG0 B20").pos_b == 20


def test_extended_wcs_reference(tmp_path):
    cfgfile = tmp_path / "machine.toml"
    cfgfile.write_text('[reference]\nx=30\nz=20\n[work_offsets]\n"G59.2"=[390,0,0]\n')
    cfg = load_config(cfgfile)
    text = "G59.2\nG28 X20"
    r = validate_gcode(text, config=cfg)
    assert r.envelope["max"]["x"] == 410
    assert r.error_count == 1
    assert simulate(text, cfg).pos_x == 30
    assert simulate(text, cfg).pos_z == 50
    assert simulate("G28", cfg).pos_z == 20


def test_rotary_reference_and_intermediate():
    cfg = GateConfig(reference={"a": 370})
    r = validate_gcode("G0 A350\nG92 A0\nG28 A20", config=cfg)
    assert r.error_count == 1
    assert simulate("G28", cfg).pos_a == 370
    assert validate_gcode("G28", config=cfg).error_count == 1


def test_incremental_repeat_and_continuation():
    text = "G94 M3 S1000\nG91 G99 G81 X2 R-5 Z-10 L3 F100\nX2\nG80"
    r = validate_gcode(text)
    state = simulate(text)
    assert r.exit_code == 0
    assert (state.pos_x, state.pos_z) == (8, 45)
    assert r.envelope["min"]["z"] == 35
    assert r.estimated_cut_time_min == pytest.approx(0.4)


def test_large_repeat_analytic_extrema():
    text = "M3 S1000\nG91 G99 G81 X-1 R-5 Z-10 L1000000 F100"
    r = validate_gcode(text)
    assert r.error_count == 1
    assert r.envelope["min"]["x"] == -1000000
    assert r.estimated_cut_time_min == 100000


def test_no_motion_for_offsets():
    r = validate_gcode("M3 S1000\nG1 X10 F100\nM5\nG92 X0\nG43.1 Z5")
    assert r.exit_code == 0
    assert r.estimated_cut_time_min == pytest.approx(0.1)


def test_hardlink_cannot_overwrite_input(tmp_path):
    src = tmp_path / "input.nc"
    src.write_text("G0 X1")
    out = tmp_path / "output.json"
    out.hardlink_to(src)
    assert main(["check", str(src), "--out", str(out)]) == 1
    assert src.read_text() == "G0 X1"


def test_reference_move_does_not_consume_feed_or_cancel_linear_mode():
    text = "M3 S1000\nG1 X10 F100\nG91 G28 X0\nG90 X20"
    assert simulate(text).motion_mode == "G01"
    assert validate_gcode(text).estimated_cut_time_min == pytest.approx(0.3)
