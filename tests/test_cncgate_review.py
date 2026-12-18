"""Static tests only. Run with python -m pytest -q <this file> in project root.
Reference: https://linuxcnc.org/docs/stable/html/gcode/g-code.html
Defaults: XYZ limits +/-400, +/-250, [-300, 50], initial Z50.
"""

import pytest

from cncgate.config import GateConfig
from cncgate.rules.engine import validate_gcode


def check(program, config=None):
    return validate_gcode(program.replace("/", "\n"), dialect="linuxcnc", config=config)


@pytest.mark.parametrize(
    ("program", "axis"),
    [
        ("G0 X390/G92 X0/G92.3/G0 X20", "X"),
        ("G0 X390/G92 X0/G92.2/G92.2/G92.3/G0 X20", "X"),
        ("G0 A350/G92 A0/G0 A20", "A"),
        ("G0 X390/G92 X0/G90 G28 X20", "X"),
        ("M3 S1000/G91 G99 G81 X1 Z-10 R-5 L3 F100/G80/G0 Z10", "Z"),
        ("M3 S1000/G0 Z10/G98 G81 X1 R40 Z0 F100/G80/G91 G0 Z20", "Z"),
    ],
)
def test_overtravel(program, axis):
    result = check(program)
    assert any(
        d.rule_id == "ERR_SOFT_LIMIT_EXCEEDED" and f"{axis}-axis" in d.message
        for d in result.diagnostics
    ), result.to_dict()


@pytest.mark.parametrize("program", ["G90 G28 X20", "G59.3/G0 X20"])
def test_offsets(program):
    cfg = GateConfig()
    cfg.work_offsets["G54" if "G28" in program else "G59.3"] = (390, 0, 0)
    result = check(program, cfg)
    assert result.envelope["max"]["x"] == 410
    assert any(d.rule_id == "ERR_SOFT_LIMIT_EXCEEDED" for d in result.diagnostics)


def test_fixed_depth():
    result = check("M3 S1000/G91 G99 G81 X1 Z-10 R-120 L3 F100")
    assert result.envelope["min"]["z"] == -80
    assert result.error_count == 0


@pytest.mark.parametrize(
    "program",
    [
        "M3 S1000/G81 X1 Z-5 R5 L0 F100",
        "M3 S1000/G81 X1 Z-5 F100",
        "M3 S1000/G2 X10 R5 P1.2 F100",
        "M3 S1000/G90.1 G2 X10 I5 F100",
        "G20 G21 G0 X20",
        "G17 G18",
        "M3 S1000/G0 G81 X1 Z-5 R5 F100",
    ],
)
def test_invalid_block(program):
    assert check(program).error_count > 0


@pytest.mark.parametrize(
    "program",
    [
        "M3 S1000/G17 G2 X10 Z60 R5 F100",
        "M3 S1000/G18 G2 X10 Y300 R5 F100",
        "M3 S1000/G19 G3 Y10 X500 R5 F100",
        "M3 S1000/G17 G2 X10 A500 R5 F100",
        "M3 S1000/G17 G2 X10 B200 R5 F100",
        "G0 X390/G92 X0/G92.2/G92.3/G0 X20",
        "G0 X390 Y-20/M3 S1000/G2 X390 Y20 I0 J20 P2 F100",
    ],
)
def test_keep_limit_checks(program):
    assert any(d.rule_id == "ERR_SOFT_LIMIT_EXCEEDED" for d in check(program).diagnostics)


def test_stop_after_arc():
    assert check("M3 S1000/G2 X10 R5 F100/M5/M30").exit_code == 0
