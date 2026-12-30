"""Core safety rules engine for CNC-Gate."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum

from cncgate.analysis_intake import inspect_input
from cncgate.config import GateConfig
from cncgate.dialects.parser import GCodeLine, parse_gcode
from cncgate.domain import AnalysisLimits, CoverageReport, CoverageStatus, RunStatus
from cncgate.state_machine.modal import ModalState, ModalStateMachine, StepResult

_GROUPS = {
    "motion": (0, 1, 2, 3, 80, *range(81, 90)),
    "plane": (17, 18, 19),
    "distance": (90, 91),
    "arc center": (90.1, 91.1),
    "units": (20, 21),
    "cutter compensation": (40, 41, 42),
    "length compensation": (43, 43.1, 49),
    "work offset": (54, 54.1, 55, 56, 57, 58, 59, 59.1, 59.2, 59.3),
    "return": (98, 99),
    "feed": (93, 94, 95),
    "non-modal": (4, 10, 28, 30, 52, 53, 92, 92.1, 92.2, 92.3),
}
_GROUP_BY_CODE = {code: name for name, codes in _GROUPS.items() for code in codes}
_UNSUPPORTED = {10, 30, 43, 52, 54.1, 93, 95, *range(84, 90)}


class Severity(str, Enum):
    ERROR = "ERROR"
    WARNING = "WARNING"


@dataclass
class Diagnostic:
    line: int
    rule_id: str
    severity: Severity
    message: str
    raw_line: str
    suggestion: str = ""
    modal_snapshot: dict[str, object] = field(default_factory=dict)

    def to_dict(self) -> dict[str, object]:
        return {
            "line": self.line,
            "rule_id": self.rule_id,
            "severity": self.severity.value,
            "message": self.message,
            "raw_line": self.raw_line.strip(),
            "suggestion": self.suggestion,
            "modal_snapshot": self.modal_snapshot,
        }


@dataclass
class ValidationResult:
    diagnostics: list[Diagnostic] = field(default_factory=list)
    envelope: dict[str, dict[str, float]] = field(default_factory=dict)
    tools_used: list[int] = field(default_factory=list)
    estimated_cut_time_min: float = 0.0
    total_lines: int = 0
    run_status: RunStatus = RunStatus.COMPLETED
    coverage: CoverageReport = field(default_factory=CoverageReport)

    @property
    def error_count(self) -> int:
        return sum(1 for d in self.diagnostics if d.severity == Severity.ERROR)

    @property
    def warning_count(self) -> int:
        return sum(1 for d in self.diagnostics if d.severity == Severity.WARNING)

    @property
    def exit_code(self) -> int:
        if self.run_status not in (RunStatus.COMPLETED, RunStatus.PARTIAL):
            return 1
        if self.error_count > 0:
            return 1
        if self.warning_count > 0 or self.run_status == RunStatus.PARTIAL:
            return 2
        return 0

    def to_dict(self) -> dict[str, object]:
        return {
            "summary": {
                "total_lines": self.total_lines,
                "errors": self.error_count,
                "warnings": self.warning_count,
                "exit_code": self.exit_code,
                "tools_used": self.tools_used,
                "estimated_cut_time_min": round(self.estimated_cut_time_min, 3),
                "envelope": self.envelope,
            },
            "diagnostics": [d.to_dict() for d in self.diagnostics],
        }


# Count repeated literal diagnostic text before creating each record. This is
# a UTF-8 text budget, not a promise about JSON escaping, total output bytes,
# allocator overhead, modal-state metadata or process memory.
_MAX_DIAGNOSTIC_TEXT_BYTES = 8 * 1024 * 1024
_DIAGNOSTIC_TEXT_CHUNK_CHARS = 32768


class _DiagnosticBudgetExhausted(Exception):
    """Signal the first finding that cannot fit the configured budget."""

    def __init__(self, line: int, *, text_budget: bool = False):
        self.line = line
        self.text_budget = text_budget
        super().__init__("Static diagnostic budget exhausted")


@dataclass
class _DiagnosticBudget:
    """One budget shared by all producers; never create an over-cap finding."""

    limit: int
    records: list[Diagnostic] = field(default_factory=list)
    text_bytes: int = 0

    def emit(
        self,
        line: int,
        rule_id: str,
        severity: Severity,
        message: str,
        raw_line: str,
        suggestion: str = "",
        modal_snapshot: Callable[[], dict[str, object]] | None = None,
    ) -> None:
        if len(self.records) >= self.limit:
            raise _DiagnosticBudgetExhausted(line)
        remaining = _MAX_DIAGNOSTIC_TEXT_BYTES - self.text_bytes
        # raw_line is intentionally counted again for each diagnostic even
        # when several diagnostic objects refer to the same Python string.
        for value in (rule_id, severity.value, message, raw_line, suggestion):
            if len(value) > remaining:
                raise _DiagnosticBudgetExhausted(line, text_budget=True)
            for start in range(0, len(value), _DIAGNOSTIC_TEXT_CHUNK_CHARS):
                remaining -= len(
                    value[start : start + _DIAGNOSTIC_TEXT_CHUNK_CHARS].encode("utf-8")
                )
                if remaining < 0:
                    raise _DiagnosticBudgetExhausted(line, text_budget=True)
        self.text_bytes = _MAX_DIAGNOSTIC_TEXT_BYTES - remaining
        self.records.append(
            Diagnostic(
                line,
                rule_id,
                severity,
                message,
                raw_line,
                suggestion,
                modal_snapshot() if modal_snapshot is not None else {},
            )
        )


def _check_syntax_and_semantics(
    line: GCodeLine,
    state: ModalState,
    cfg: GateConfig,
    budget: _DiagnosticBudget,
) -> None:
    """Reject ambiguous blocks before they can mutate the simulated position."""

    def error(rule: str, message: str) -> None:
        budget.emit(
            line.line_number,
            rule,
            Severity.ERROR,
            message,
            line.raw_text,
            "Check the controller syntax and configured offsets before retrying.",
            state.snapshot,
        )

    if line.unparsed_tokens:
        error("ERR_UNPARSED_TOKEN", f"Unparsed tokens: {', '.join(line.unparsed_tokens)}")
    groups = {}
    codes = {w.value for w in line.get_words("G")}
    for w in line.get_words("G"):
        c = w.value
        group = _GROUP_BY_CODE.get(c)
        if group is None:
            error("ERR_UNKNOWN_GCODE", f"Unknown G-code: G{c:g}")
            continue
        if c in _UNSUPPORTED:
            error("ERR_UNSUPPORTED_GCODE", f"G{c:g} is recognized but cannot be simulated.")
        if group in groups:
            error(
                "ERR_CONFLICTING_MODAL_CODES",
                f"Conflicting {group} codes G{groups[group]:g} and G{c:g}.",
            )
        groups[group] = c
        if c in (59.1, 59.2, 59.3) and f"G{c}" not in cfg.work_offsets:
            error("ERR_MISSING_WORK_OFFSET", f"Configure G{c} in [work_offsets].")

    letters = {w.letter for w in line.words}
    for ax in "XYZABIJKRPLDHTFSQ":
        if len(line.get_words(ax)) > 1:
            error(
                "ERR_DUPLICATE_AXIS" if ax in "XYZAB" else "ERR_DUPLICATE_WORD",
                f"Duplicate {ax} word.",
            )
    for ax in sorted(letters & set("CUVW")):
        error("ERR_UNSUPPORTED_AXIS", f"Axis {ax} is not modeled.")
    for word in line.words:
        if word.letter in "DHTL" and (
            word.exact_int is None or word.value < (1 if word.letter == "L" else 0)
        ):
            error("ERR_INVALID_PARAMETER", f"Invalid integer parameter {word.raw}.")

    motion = groups.get("motion")
    plane = int(groups.get("plane", int(state.plane[1:])))
    if 43.1 in codes and "non-modal" in groups:
        error(
            "ERR_CONFLICTING_MODAL_CODES",
            "Do not combine a dynamic offset with non-modal operations.",
        )
    if codes & {28, 92, 43.1}:
        if state.canned_cycle != "G80" and 28 not in codes:
            error("ERR_UNSUPPORTED_GCODE", "Cancel drilling before changing offsets.")
        if motion is not None:
            error(
                "ERR_CONFLICTING_MODAL_CODES", "Axis-setting block conflicts with another motion."
            )
        if 92 in codes and not letters.intersection("XYZAB"):
            error("ERR_INVALID_PARAMETER", "G92 requires an axis.")
        if 43.1 in codes and (not letters.intersection("XYZ") or letters.intersection("AB")):
            error("ERR_INVALID_PARAMETER", "G43.1 requires a linear XYZ offset.")
        return
    if 4 in codes:
        if motion is not None or letters.intersection("XYZABIJKR") or state.canned_cycle != "G80":
            error("ERR_UNSUPPORTED_GCODE", "Axis-form dwell is not simulated.")
        return

    if 53 in codes and (
        groups.get("distance", int(state.coord_mode[1:])) != 90
        or groups.get("motion", int(state.motion_mode[1:])) not in (0, 1)
    ):
        error(
            "ERR_UNSUPPORTED_GCODE",
            "G53 requires absolute linear or rapid positioning in this model.",
        )
    if (
        motion == 80
        or (motion is None and state.motion_mode == "G80" and state.canned_cycle == "G80")
    ) and letters.intersection("XYZAB"):
        error("ERR_INVALID_PARAMETER", "Motion is cancelled. Specify a motion code.")
    active_cycle_code: int | None = None
    if motion in (81, 82, 83):
        active_cycle_code = int(motion)
    elif motion is None and state.canned_cycle in ("G81", "G82", "G83"):
        active_cycle_code = int(state.canned_cycle[1:])
    if active_cycle_code is not None:
        context_changed = any(
            group in groups and groups[group] != float(mode[1:])
            for group, mode in (
                ("units", state.units),
                ("distance", state.coord_mode),
                ("work offset", state.wcs),
            )
        ) or bool(codes & {92.1, 92.2, 92.3, 49})
        if state.canned_cycle != "G80" and context_changed and not {"R", "Z"} <= letters:
            error(
                "ERR_UNSUPPORTED_GCODE",
                "Restate R and Z when changing the cycle coordinate context.",
            )
        if plane != 17 or letters.intersection("ABIJK") or 53 in codes:
            error("ERR_UNSUPPORTED_GCODE", "Only G17 XYZ work-coordinate drilling is modeled.")
        if state.canned_cycle == "G80" and not {"R", "Z"} <= letters:
            error(
                "ERR_INVALID_PARAMETER",
                f"The first G{active_cycle_code} block requires R and Z.",
            )
        if (motion in (81, 82, 83) or letters.intersection("LR")) and not letters.intersection(
            "XYZ"
        ):
            error("ERR_INVALID_PARAMETER", "A drilling block needs an axis.")
        if active_cycle_code == 82 and "P" in letters:
            p_val = line.get_value("P")
            if p_val is None or not math.isfinite(p_val) or p_val < 0:
                error("ERR_INVALID_PARAMETER", "G82 dwell P must be >= 0.")
        if active_cycle_code == 83:
            q_val = line.get_value("Q")
            if state.canned_cycle != "G83" and q_val is None:
                error("ERR_INVALID_PARAMETER", "G83 peck cycle requires positive Q.")
            elif q_val is not None and (not math.isfinite(q_val) or q_val <= 0):
                error("ERR_INVALID_PARAMETER", "G83 peck increment Q must be > 0.")
    elif "L" in letters:
        error("ERR_INVALID_PARAMETER", "L requires a supported cycle.")
    arc = motion in (2, 3) or (
        motion is None and state.canned_cycle == "G80" and state.motion_mode in ("G02", "G03")
    )
    if (
        arc
        and (motion in (2, 3) or letters.intersection("ABP"))
        and not letters.intersection("XYZIJKR")
    ):
        error("ERR_INVALID_ARC_GEOMETRY", "Arc needs a radius or center.")
    if arc and letters.intersection("XYZIJKR"):
        center = {17: "IJ", 18: "IK", 19: "JK"}[plane]
        absolute = groups.get("arc center", float(state.arc_center_mode[1:])) == 90.1
        if "R" in letters and letters.intersection("IJK"):
            error("ERR_INVALID_PARAMETER", "Specify a radius or center offsets, not both.")
        if letters.intersection("IJK") - set(center):
            error("ERR_INVALID_PARAMETER", "Center offset outside the arc plane.")
        if absolute and "R" not in letters and not set(center) <= letters:
            error("ERR_INVALID_PARAMETER", f"G90.1 requires both {center} center coordinates.")
        for word in line.get_words("P"):
            if word.exact_int is None or word.value < 1:
                error("ERR_INVALID_PARAMETER", "Arc P must be a positive integer.")
    return


def _check_soft_limits(
    line: GCodeLine, step: StepResult, config: GateConfig, budget: _DiagnosticBudget
) -> None:
    seen_axes: set[tuple[str, float]] = set()
    state = step.next_state

    def _check_axis(axis: str, val: float, bounds: tuple[float, float], context: str = "") -> None:
        lo, hi = bounds
        if val < lo - 1e-6 or val > hi + 1e-6:
            key = (axis, round(val, 4))
            if key in seen_axes:
                return
            seen_axes.add(key)
            ctx = f" ({context})" if context else ""
            budget.emit(
                line=line.line_number,
                rule_id="ERR_SOFT_LIMIT_EXCEEDED",
                severity=Severity.ERROR,
                message=f"{axis}-axis position {val:.3f}{ctx} exceeds soft limits [{lo}, {hi}].",
                raw_line=line.raw_text,
                suggestion=f"Adjust {axis} coordinate or work offset ({state.wcs}) within [{lo}, {hi}].",
                modal_snapshot=state.snapshot,
            )

    if step.intermediate_pos is not None:
        for axis, val in zip("XYZAB", step.intermediate_pos, strict=True):
            if line.get_value(axis) is not None:
                _check_axis(axis, val, getattr(config.limits, axis.lower()), "G28 intermediate")

    home_all = step.intermediate_pos is not None and not any(line.get_words(ax) for ax in "XYZAB")
    if step.canned_r_z is not None:
        _check_axis("Z", step.canned_r_z, config.limits.z, "canned cycle R-plane")
    if step.canned_bottom_z is not None:
        _check_axis("Z", step.canned_bottom_z, config.limits.z, "canned cycle Z-bottom")

    if (
        step.canned_bottom_z is not None
        and step.canned_r_z is not None
        and step.canned_bottom_z > step.canned_r_z
    ):
        budget.emit(
            line.line_number,
            "ERR_INVALID_PARAMETER",
            Severity.ERROR,
            "Cycle bottom exceeds the R plane.",
            line.raw_text,
            modal_snapshot=state.snapshot,
        )
    # Always check all commanded base axes
    for axis, val, bounds in (
        ("X", state.pos_x, config.limits.x),
        ("Y", state.pos_y, config.limits.y),
        ("Z", state.pos_z, config.limits.z),
        ("A", state.pos_a, config.limits.a),
        ("B", state.pos_b, config.limits.b),
    ):
        if home_all or line.get_value(axis) is not None:
            _check_axis(axis, val, bounds)

    # Additionally check arc extrema
    if step.arc_geometry is not None and step.arc_geometry.valid:
        ag = step.arc_geometry
        if state.plane == "G18":
            _check_axis("Z", ag.min_u, config.limits.z, "arc min")
            _check_axis("Z", ag.max_u, config.limits.z, "arc max")
            _check_axis("X", ag.min_v, config.limits.x, "arc min")
            _check_axis("X", ag.max_v, config.limits.x, "arc max")
        elif state.plane == "G19":
            _check_axis("Y", ag.min_u, config.limits.y, "arc min")
            _check_axis("Y", ag.max_u, config.limits.y, "arc max")
            _check_axis("Z", ag.min_v, config.limits.z, "arc min")
            _check_axis("Z", ag.max_v, config.limits.z, "arc max")
        else:
            _check_axis("X", ag.min_u, config.limits.x, "arc min")
            _check_axis("X", ag.max_u, config.limits.x, "arc max")
            _check_axis("Y", ag.min_v, config.limits.y, "arc min")
            _check_axis("Y", ag.max_v, config.limits.y, "arc max")


def _check_safe_z_rapid(
    line: GCodeLine,
    prev_state: ModalState,
    next_state: ModalState,
    config: GateConfig,
    budget: _DiagnosticBudget,
) -> None:
    if (
        next_state.motion_mode == "G00"
        and not line.has_code("G", 28)
        and next_state.canned_cycle == "G80"
    ):
        dx = abs(next_state.pos_x - prev_state.pos_x)
        dy = abs(next_state.pos_y - prev_state.pos_y)
        if (dx > 1e-6 or dy > 1e-6) and min(
            prev_state.pos_z, next_state.pos_z
        ) < config.safe_z - 1e-6:
            budget.emit(
                line=line.line_number,
                rule_id="WARN_RAPID_BELOW_SAFE_Z",
                severity=Severity.WARNING,
                message=(
                    f"Horizontal G00 rapid move (dX={dx:.2f}, dY={dy:.2f}) while Z={next_state.pos_z:.2f} "
                    f"is below safe_z ({config.safe_z:.2f})."
                ),
                raw_line=line.raw_text,
                suggestion=f"Retract to Z >= {config.safe_z:.2f} (e.g., G00 Z{config.safe_z:.1f}) before rapid XY move.",
                modal_snapshot=next_state.snapshot,
            )


def _check_spindle_and_coolant(
    line: GCodeLine,
    state: ModalState,
    config: GateConfig,
    budget: _DiagnosticBudget,
) -> None:
    has_motion = any(
        line.get_value(ax) is not None for ax in ("X", "Y", "Z", "A", "B", "I", "J", "K")
    )
    is_cutting = state.motion_mode in ("G01", "G02", "G03") or state.canned_cycle != "G80"
    active_mode = state.canned_cycle if state.canned_cycle != "G80" else state.motion_mode
    if is_cutting and has_motion:
        if state.spindle_state == "M05" or state.spindle_speed <= 0:
            budget.emit(
                line=line.line_number,
                rule_id="ERR_CUT_WITHOUT_SPINDLE",
                severity=Severity.ERROR,
                message=(
                    f"Cutting move ({active_mode}) with spindle stopped "
                    f"(state={state.spindle_state}, S={state.spindle_speed})."
                ),
                raw_line=line.raw_text,
                suggestion="Start spindle with M03 S<rpm> (or M04) before cutting.",
                modal_snapshot=state.snapshot,
            )
        if state.feed_rate <= 0:
            budget.emit(
                line=line.line_number,
                rule_id="ERR_CUT_WITHOUT_FEED",
                severity=Severity.ERROR,
                message=f"Cutting move ({active_mode}) with feed rate F={state.feed_rate} <= 0.",
                raw_line=line.raw_text,
                suggestion="Specify a positive feed rate (e.g., F200.0) before or on this block.",
                modal_snapshot=state.snapshot,
            )
        if config.rules.require_coolant_on_cut and state.coolant_state != "M08":
            budget.emit(
                line=line.line_number,
                rule_id="WARN_CUT_WITHOUT_COOLANT",
                severity=Severity.WARNING,
                message="Cutting move executed without coolant active (M08).",
                raw_line=line.raw_text,
                suggestion="Enable coolant with M08 before cutting.",
                modal_snapshot=state.snapshot,
            )


def _check_tool_change(
    line: GCodeLine,
    prev_state: ModalState,
    next_state: ModalState,
    config: GateConfig,
    budget: _DiagnosticBudget,
) -> None:
    if line.has_code("M", 6):
        if prev_state.spindle_state != "M05":
            budget.emit(
                line=line.line_number,
                rule_id="ERR_TOOL_CHANGE_SPINDLE_ON",
                severity=Severity.ERROR,
                message="Tool change (M06) attempted while spindle is still running.",
                raw_line=line.raw_text,
                suggestion="Command M05 to stop spindle before M06.",
                modal_snapshot=next_state.snapshot,
            )
        if (
            prev_state.cutter_comp != "G40"
            or prev_state.length_comp != "G49"
            or prev_state.canned_cycle != "G80"
        ):
            budget.emit(
                line=line.line_number,
                rule_id="WARN_TOOL_CHANGE_MODAL_ACTIVE",
                severity=Severity.WARNING,
                message=(
                    f"Tool change (M06) with active modal compensation/cycle "
                    f"(comp={prev_state.cutter_comp}, len={prev_state.length_comp}, cycle={prev_state.canned_cycle})."
                ),
                raw_line=line.raw_text,
                suggestion="Cancel modal states with G40 G49 G80 before M06.",
                modal_snapshot=next_state.snapshot,
            )
        if prev_state.pos_z < config.tool_change_z - 1e-6:
            budget.emit(
                line=line.line_number,
                rule_id="ERR_TOOL_CHANGE_LOW_Z",
                severity=Severity.ERROR,
                message=f"Tool change (M06) at Z={prev_state.pos_z:.2f} below tool_change_z ({config.tool_change_z:.2f}).",
                raw_line=line.raw_text,
                suggestion=f"Retract Z to >= {config.tool_change_z:.2f} (e.g., G28 G91 Z0) before M06.",
                modal_snapshot=next_state.snapshot,
            )


def _check_arc_and_cutter_comp(
    line: GCodeLine,
    step: StepResult,
    config: GateConfig,
    budget: _DiagnosticBudget,
) -> None:
    prev_state = step.prev_state
    next_state = step.next_state

    if step.arc_geometry is not None and not step.arc_geometry.valid:
        budget.emit(
            line=line.line_number,
            rule_id="ERR_INVALID_ARC_GEOMETRY",
            severity=Severity.ERROR,
            message=f"Invalid arc geometry: {step.arc_geometry.error_reason}",
            raw_line=line.raw_text,
            suggestion="Verify arc endpoint, radius R, or I/J/K center offsets.",
            modal_snapshot=next_state.snapshot,
        )

    if not config.rules.strict_cutter_comp:
        return

    comp_changed = prev_state.cutter_comp != next_state.cutter_comp
    if comp_changed and next_state.motion_mode in ("G02", "G03"):
        budget.emit(
            line=line.line_number,
            rule_id="ERR_CUTTER_COMP_ARC_ENTRY_EXIT",
            severity=Severity.ERROR,
            message=f"Cutter compensation ({next_state.cutter_comp}) cannot be enabled/cancelled during arc ({next_state.motion_mode}).",
            raw_line=line.raw_text,
            suggestion="Use G00 or G01 linear move when enabling (G41/G42) or cancelling (G40) cutter compensation.",
            modal_snapshot=next_state.snapshot,
        )

    if next_state.cutter_comp in ("G41", "G42"):
        tool_id = (
            next_state.tool_d_offset if next_state.tool_d_offset > 0 else next_state.tool_number
        )
        offset_label = (
            f"D{next_state.tool_d_offset}"
            if next_state.tool_d_offset > 0
            else f"T{next_state.tool_number}"
        )
        if tool_id not in config.tools:
            if comp_changed or line.get_value("D") is not None:
                budget.emit(
                    line=line.line_number,
                    rule_id="ERR_UNKNOWN_TOOL_OFFSET",
                    severity=Severity.ERROR,
                    message=f"Cutter compensation ({next_state.cutter_comp}) references unknown tool/offset {offset_label}.",
                    raw_line=line.raw_text,
                    suggestion=f"Define tool radius for {offset_label} in .cncgate.toml [tools].",
                    modal_snapshot=next_state.snapshot,
                )
        elif (
            next_state.motion_mode in ("G02", "G03")
            and step.arc_geometry is not None
            and step.arc_geometry.valid
        ):
            # Inside (concave) arc: G41 (left) + G03 (CCW) OR G42 (right) + G02 (CW)
            is_concave = (next_state.cutter_comp == "G41" and next_state.motion_mode == "G03") or (
                next_state.cutter_comp == "G42" and next_state.motion_mode == "G02"
            )
            tool_r = config.tools[tool_id]
            if is_concave and step.arc_geometry.radius < tool_r - 1e-6:
                budget.emit(
                    line=line.line_number,
                    rule_id="ERR_CUTTER_COMP_INTERFERENCE",
                    severity=Severity.ERROR,
                    message=(
                        f"Concave arc radius R={step.arc_geometry.radius:.3f} is smaller than {offset_label} "
                        f"radius {tool_r:.3f} under {next_state.cutter_comp}."
                    ),
                    raw_line=line.raw_text,
                    suggestion="Increase arc radius >= tool radius or use a smaller tool.",
                    modal_snapshot=next_state.snapshot,
                )
    return


def _check_g28_missing_g91(
    line: GCodeLine, next_state: ModalState, budget: _DiagnosticBudget
) -> None:
    if (
        line.has_code("G", 28)
        and next_state.coord_mode == "G90"
        and any(line.get_value(ax) is not None for ax in "XYZAB")
    ):
        budget.emit(
            line.line_number,
            "WARN_G28_WITHOUT_G91",
            Severity.WARNING,
            "G28 in absolute mode travels through the programmed intermediate point.",
            line.raw_text,
            "Verify the intermediate point, reference position and distance mode.",
            next_state.snapshot,
        )


def validate_gcode(
    gcode_text: str,
    dialect: str | None = None,
    config: GateConfig | None = None,
    *,
    limits: AnalysisLimits | None = None,
) -> ValidationResult:
    """Validate G-code text against safety rules and return ValidationResult."""
    cfg = config or GateConfig()
    active_dialect = (dialect or cfg.dialect).lower()
    active_limits = limits or AnalysisLimits()
    admission = inspect_input(gcode_text, active_limits)
    if admission.rejection is not None:
        return ValidationResult(
            total_lines=admission.total_lines,
            run_status=admission.rejection,
            coverage=CoverageReport(
                status=CoverageStatus.UNKNOWN,
                total_lines=admission.total_lines,
                envelope_is_estimate=True,
                not_evaluable=[
                    {
                        "line": admission.rejected_line,
                        "scope": "analysis_budget"
                        if admission.rejection == RunStatus.BUDGET_EXHAUSTED
                        else "analysis_input",
                        "reason_code": admission.reason_code,
                    }
                ],
            ),
        )
    sm = ModalStateMachine(config=cfg)
    budget = _DiagnosticBudget(active_limits.max_diagnostics)
    diagnostics = budget.records
    not_evaluable: list[dict[str, object]] = []
    seen_block_numbers: dict[int, int] = {}
    modeled_lines = 0
    unmodeled_blocks = 0
    first_unmodeled_line: int | None = None
    envelope_is_estimate = False
    saw_syntax_or_unknown = False
    budget_exhausted = False

    def _build_envelope() -> dict[str, dict[str, float]]:
        return {
            "min": {
                "x": round(sm.min_pos[0], 4),
                "y": round(sm.min_pos[1], 4),
                "z": round(sm.min_pos[2], 4),
            },
            "max": {
                "x": round(sm.max_pos[0], 4),
                "y": round(sm.max_pos[1], 4),
                "z": round(sm.max_pos[2], 4),
            },
        }

    lines = parse_gcode(gcode_text, dialect=active_dialect)
    try:
        for line in lines:
            if sm.state.program_ended:
                break
            if not line.words and not line.unparsed_tokens:
                continue
            if line.block_number is not None:
                if line.block_number in seen_block_numbers:
                    budget.emit(
                        line=line.line_number,
                        rule_id="ERR_DUPLICATE_BLOCK_NUMBER",
                        severity=Severity.ERROR,
                        message=(
                            f"Duplicate block number N{line.block_number} "
                            f"(first seen on line {seen_block_numbers[line.block_number]})."
                        ),
                        raw_line=line.raw_text,
                        suggestion="Use unique ascending N block numbers to avoid ambiguous jump/restart targets.",
                        modal_snapshot=sm.state.snapshot,
                    )
                else:
                    seen_block_numbers[line.block_number] = line.line_number
            before_syntax = len(diagnostics)
            syntax_completed = False
            try:
                _check_syntax_and_semantics(line, sm.state, cfg, budget)
                syntax_completed = True
            finally:
                problems = diagnostics[before_syntax:]
                if problems or not syntax_completed:
                    # The budget may interrupt syntax checking partway through
                    # this block, before its state can be evaluated. Preserve
                    # the bounded evidence already recorded and identify the
                    # rejected block even when the diagnostic budget is zero.
                    unmodeled_blocks += 1
                    if first_unmodeled_line is None:
                        first_unmodeled_line = line.line_number
                    envelope_is_estimate = True
                    for prob in problems:
                        not_evaluable.append(
                            {
                                "line": line.line_number,
                                "scope": "block",
                                "reason_code": prob.rule_id,
                            }
                        )
                        if prob.rule_id != "ERR_UNSUPPORTED_GCODE":
                            saw_syntax_or_unknown = True
            if problems:
                if line.has_code("M", 2) or line.has_code("M", 30):
                    break
                continue
            modeled_lines += 1
            step = sm.step(line)
            if line.has_code("G", 92) or line.has_code("G", 43.1):
                continue
            _check_g28_missing_g91(line, step.next_state, budget)
            _check_tool_change(line, step.prev_state, step.next_state, cfg, budget)
            _check_soft_limits(line, step, cfg, budget)
            _check_safe_z_rapid(line, step.prev_state, step.next_state, cfg, budget)
            if not line.has_code("G", 28):
                _check_spindle_and_coolant(line, step.next_state, cfg, budget)
            _check_arc_and_cutter_comp(line, step, cfg, budget)

    except _DiagnosticBudgetExhausted as exc:
        budget_exhausted = True
        envelope_is_estimate = True
        budget_evidence: dict[str, object] = {
            "line": exc.line,
            "scope": "analysis_budget",
            "reason_code": "BUDGET_EXHAUSTED",
        }
        if exc.text_budget:
            budget_evidence["budget_kind"] = "diagnostic_text_bytes"
        not_evaluable.append(budget_evidence)

    if budget_exhausted:
        run_status = RunStatus.BUDGET_EXHAUSTED
        cov_status = CoverageStatus.UNKNOWN
    elif unmodeled_blocks > 0:
        run_status = RunStatus.PARTIAL
        cov_status = (
            CoverageStatus.DEGRADED_POST_ERROR
            if saw_syntax_or_unknown
            else CoverageStatus.PARTIAL_UNSUPPORTED
        )
    else:
        run_status = RunStatus.COMPLETED
        cov_status = CoverageStatus.FULL

    coverage = CoverageReport(
        status=cov_status,
        total_lines=len(lines),
        modeled_lines=modeled_lines,
        unmodeled_blocks=unmodeled_blocks,
        first_unmodeled_line=first_unmodeled_line,
        envelope_is_estimate=envelope_is_estimate,
        not_evaluable=not_evaluable,
    )

    return ValidationResult(
        diagnostics=diagnostics,
        envelope=_build_envelope(),
        tools_used=sm.tools_used,
        estimated_cut_time_min=sm.estimated_cut_time_min,
        total_lines=len(lines),
        run_status=run_status,
        coverage=coverage,
    )
