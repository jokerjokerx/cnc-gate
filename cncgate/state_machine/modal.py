"""Modal state machine tracking motion, coordinates, compensation, spindle, and tools."""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass

from cncgate.config import GateConfig
from cncgate.dialects.parser import GCodeLine
from cncgate.geometry.arc import ArcGeometry, compute_arc_geometry


@dataclass
class ModalState:
    motion_mode: str = "G00"  # G00, G01, G02, G03
    coord_mode: str = "G90"  # G90 (abs), G91 (inc)
    arc_center_mode: str = "G91.1"  # G90.1 (abs), G91.1 (inc)
    plane: str = "G17"  # G17 (XY), G18 (ZX), G19 (YZ)
    units: str = "G21"  # G20 (inch), G21 (mm)
    cutter_comp: str = "G40"  # G40, G41, G42
    length_comp: str = "G49"  # G43, G49
    canned_cycle: str = "G80"  # G80, G81..G89
    canned_return: str = "G98"  # G98 (initial Z), G99 (R-plane)
    wcs: str = "G54"  # G54..G59
    spindle_state: str = "M05"  # M03, M04, M05
    coolant_state: str = "M09"  # M08, M09
    spindle_speed: float = 0.0
    feed_rate: float = 0.0
    tool_number: int = 0
    tool_h_offset: int = 0
    tool_d_offset: int = 0
    pos_x: float = 0.0
    pos_y: float = 0.0
    pos_z: float = 50.0
    pos_a: float = 0.0
    pos_b: float = 0.0
    g92_saved_offset: tuple[float, ...] = (0.0,) * 5
    g92_enabled: bool = False
    tool_offset: tuple[float, ...] = (0.0,) * 3

    machine_coords_override: bool = False
    program_ended: bool = False

    @property
    def g92_offset(self) -> tuple[float, ...]:
        return self.g92_saved_offset if self.g92_enabled else (0.0,) * 5

    def snapshot(self) -> dict[str, object]:
        return {
            "motion_mode": self.motion_mode,
            "coord_mode": self.coord_mode,
            "arc_center_mode": self.arc_center_mode,
            "plane": self.plane,
            "units": self.units,
            "cutter_comp": self.cutter_comp,
            "length_comp": self.length_comp,
            "canned_cycle": self.canned_cycle,
            "wcs": self.wcs,
            "spindle_state": self.spindle_state,
            "coolant_state": self.coolant_state,
            "spindle_speed": self.spindle_speed,
            "feed_rate": self.feed_rate,
            "tool_number": self.tool_number,
            "tool_h_offset": self.tool_h_offset,
            "tool_d_offset": self.tool_d_offset,
            "g92_offset": self.g92_offset,
            "tool_offset": self.tool_offset,
            "g53": self.machine_coords_override,
            "pos": {
                "x": round(self.pos_x, 4),
                "y": round(self.pos_y, 4),
                "z": round(self.pos_z, 4),
                "a": round(self.pos_a, 4),
                "b": round(self.pos_b, 4),
            },
        }


@dataclass
class StepResult:
    prev_state: ModalState
    next_state: ModalState
    arc_geometry: ArcGeometry | None = None
    intermediate_pos: tuple[float, ...] | None = None
    canned_r_z: float | None = None
    canned_bottom_z: float | None = None


class ModalStateMachine:
    """Executes G-code lines and tracks modal state and machine coordinates."""

    def __init__(self, config: GateConfig | None = None) -> None:
        self.config = config or GateConfig()
        self.state = ModalState(
            units="G21" if self.config.units == "mm" else "G20",
            pos_z=self.config.safe_z,
        )
        self.min_pos = [self.state.pos_x, self.state.pos_y, self.state.pos_z]
        self.max_pos = [self.state.pos_x, self.state.pos_y, self.state.pos_z]
        self.tools_used: list[int] = []
        self.estimated_cut_time_min: float = 0.0
        self._canned_initial_z: float = self.state.pos_z
        self._canned_r_raw: float | None = None
        self._canned_z_raw: float | None = None
        self._canned_q_raw: float | None = None
        self._canned_p_raw: float | None = None

    def _update_envelope(self, x: float, y: float, z: float) -> None:
        self.min_pos[0] = min(self.min_pos[0], x)
        self.min_pos[1] = min(self.min_pos[1], y)
        self.min_pos[2] = min(self.min_pos[2], z)
        self.max_pos[0] = max(self.max_pos[0], x)
        self.max_pos[1] = max(self.max_pos[1], y)
        self.max_pos[2] = max(self.max_pos[2], z)

    def _unit_scale(self) -> float:
        if self.state.units == "G20" and self.config.units == "mm":
            return 25.4
        if self.state.units == "G21" and self.config.units == "inch":
            return 1.0 / 25.4
        return 1.0

    def step(self, line: GCodeLine) -> StepResult:
        """Advance state machine by one GCodeLine."""
        prev_state = copy.deepcopy(self.state)
        self.state.machine_coords_override = False

        if not line.words or self.state.program_ended:
            return StepResult(prev_state, copy.deepcopy(self.state))

        for w in line.words:
            if w.letter == "G":
                if w.value in (90.1, 91.1):
                    self.state.arc_center_mode = f"G{w.value}"
                elif w.value in (59.1, 59.2, 59.3):
                    self.state.wcs = f"G{w.value}"
                elif w.value in (92.1, 92.2, 92.3):
                    if w.value == 92.1:
                        self.state.g92_saved_offset = (0.0,) * 5
                    self.state.g92_enabled = w.value == 92.3
                elif w.value == 49:
                    self.state.tool_offset = (0.0,) * 3
                code = w.exact_int
                if code is None:
                    continue
                if code in (0, 1, 2, 3):
                    self.state.motion_mode = f"G{code:02d}"
                    self.state.canned_cycle = "G80"
                    self._canned_r_raw = None
                    self._canned_z_raw = None
                    self._canned_q_raw = None
                    self._canned_p_raw = None
                elif code in (90, 91):
                    self.state.coord_mode = f"G{code}"
                elif code in (17, 18, 19):
                    self.state.plane = f"G{code}"
                elif code in (20, 21):
                    self.state.units = f"G{code}"
                elif code in (40, 41, 42):
                    self.state.cutter_comp = f"G{code}"
                elif code in (43, 49):
                    self.state.length_comp = f"G{code}"
                elif code == 80:
                    self.state.motion_mode = "G80"
                    self.state.canned_cycle = "G80"
                    self._canned_r_raw = None
                    self._canned_z_raw = None
                    self._canned_q_raw = None
                    self._canned_p_raw = None
                elif 81 <= code <= 89:
                    self.state.motion_mode = f"G{code}"
                    if self.state.canned_cycle == "G80":
                        self._canned_initial_z = self.state.pos_z
                    self.state.canned_cycle = f"G{code}"
                elif code in (98, 99):
                    self.state.canned_return = f"G{code}"
                elif 54 <= code <= 59:
                    self.state.wcs = f"G{code}"
                elif code == 53:
                    self.state.machine_coords_override = True
            elif w.letter == "M":
                code = w.exact_int
                if code is None:
                    continue
                if code in (3, 4, 5):
                    self.state.spindle_state = f"M{code:02d}"
                elif code in (8, 9):
                    self.state.coolant_state = f"M{code:02d}"
                elif code in (2, 30):
                    self.state.program_ended = True
            elif w.letter == "S":
                self.state.spindle_speed = w.value
            elif w.letter == "F":
                self.state.feed_rate = w.value
            elif w.letter == "T":
                t_int = w.exact_int
                if t_int is not None:
                    self.state.tool_number = t_int
                    if t_int not in self.tools_used and t_int > 0:
                        self.tools_used.append(t_int)
            elif w.letter == "H":
                h_int = w.exact_int
                if h_int is not None:
                    self.state.tool_h_offset = h_int
            elif w.letter == "D":
                d_int = w.exact_int
                if d_int is not None:
                    self.state.tool_d_offset = d_int

        is_g28 = line.has_code("G", 28)
        is_g92 = line.has_code("G", 92)
        if is_g28:
            self._canned_r_raw = self._canned_z_raw = None
            self._canned_q_raw = self._canned_p_raw = None
            if self.state.canned_cycle != "G80":
                self.state.motion_mode = "G80"
            self.state.canned_cycle = "G80"

        unit_scale = self._unit_scale()
        state = self.state
        is_inc = state.coord_mode == "G91"
        values = [line.get_value(axis) for axis in "XYZAB"]
        x_val, y_val, z_val, _, _ = values
        current = [state.pos_x, state.pos_y, state.pos_z, state.pos_a, state.pos_b]
        base = self.config.work_offsets.get(state.wcs, (0.0, 0.0, 0.0))
        if line.has_code("G", 43.1):
            state.tool_offset = tuple(
                v * unit_scale if v is not None else old
                for v, old in zip(values[:3], state.tool_offset, strict=True)
            )
            state.length_comp = "G43.1"
            return StepResult(prev_state, copy.deepcopy(state))

        origin = [base[i] + state.tool_offset[i] for i in range(3)] + [0.0, 0.0]
        scaled = [
            None if v is None else v * (unit_scale if i < 3 else 1.0) for i, v in enumerate(values)
        ]
        if is_g92:
            state.g92_saved_offset = tuple(
                current[i] - origin[i] - v if v is not None else 0.0 for i, v in enumerate(scaled)
            )
            state.g92_enabled = True
            return StepResult(prev_state, copy.deepcopy(state))

        wcs_offset = [
            0.0 if state.machine_coords_override else origin[i] + state.g92_offset[i]
            for i in range(5)
        ]
        target = [
            current[i] if v is None else v + (current[i] if is_inc else wcs_offset[i])
            for i, v in enumerate(scaled)
        ]
        intermediate_pos = None
        arc_geom: ArcGeometry | None = None
        canned_r_z: float | None = None
        canned_bottom_z: float | None = None
        if is_g28:
            # Only the intermediate point uses programmed coordinates.
            intermediate_pos = tuple(target)
            self._update_envelope(*target[:3])
            all_axes = all(v is None for v in values)
            for i, axis in enumerate("xyzab"):
                if all_axes or values[i] is not None:
                    target[i] = self.config.reference.get(
                        axis, self.config.tool_change_z if axis == "z" else 0.0
                    )
        new_x, new_y, new_z, state.pos_a, state.pos_b = target
        if state.canned_cycle != "G80":
            new_z = state.pos_z

        has_arc_or_motion = any(
            line.get_value(ax) is not None for ax in ("X", "Y", "Z", "I", "J", "K", "R")
        )

        if (
            not is_g28
            and self.state.canned_cycle == "G80"
            and self.state.motion_mode in ("G02", "G03")
            and has_arc_or_motion
        ):
            cw = self.state.motion_mode == "G02"
            r_raw = line.get_value("R")
            i_raw = line.get_value("I")
            j_raw = line.get_value("J")
            k_raw = line.get_value("K")
            p_raw = line.get_value("P")
            p_turns = int(p_raw) if p_raw is not None else 1

            r_s = r_raw * unit_scale if r_raw is not None else None
            i_s = i_raw * unit_scale if i_raw is not None else None
            j_s = j_raw * unit_scale if j_raw is not None else None
            k_s = k_raw * unit_scale if k_raw is not None else None

            if self.state.arc_center_mode == "G90.1":
                if i_s is not None:
                    i_s = (i_s + wcs_offset[0]) - self.state.pos_x
                if j_s is not None:
                    j_s = (j_s + wcs_offset[1]) - self.state.pos_y
                if k_s is not None:
                    k_s = (k_s + wcs_offset[2]) - self.state.pos_z

            if self.state.plane == "G18":
                arc_geom = compute_arc_geometry(
                    self.state.pos_z,
                    self.state.pos_x,
                    new_z,
                    new_x,
                    self.state.pos_y,
                    new_y,
                    k_s,
                    i_s,
                    r_s,
                    cw,
                    p_turns=p_turns,
                )
                if arc_geom.valid:
                    self._update_envelope(arc_geom.min_v, new_y, arc_geom.min_u)
                    self._update_envelope(arc_geom.max_v, new_y, arc_geom.max_u)
            elif self.state.plane == "G19":
                arc_geom = compute_arc_geometry(
                    self.state.pos_y,
                    self.state.pos_z,
                    new_y,
                    new_z,
                    self.state.pos_x,
                    new_x,
                    j_s,
                    k_s,
                    r_s,
                    cw,
                    p_turns=p_turns,
                )
                if arc_geom.valid:
                    self._update_envelope(new_x, arc_geom.min_u, arc_geom.min_v)
                    self._update_envelope(new_x, arc_geom.max_u, arc_geom.max_v)
            else:
                arc_geom = compute_arc_geometry(
                    self.state.pos_x,
                    self.state.pos_y,
                    new_x,
                    new_y,
                    self.state.pos_z,
                    new_z,
                    i_s,
                    j_s,
                    r_s,
                    cw,
                    p_turns=p_turns,
                )
                if arc_geom.valid:
                    self._update_envelope(arc_geom.min_u, arc_geom.min_v, new_z)
                    self._update_envelope(arc_geom.max_u, arc_geom.max_v, new_z)
            dist = arc_geom.arc_length if arc_geom.valid else 0.0
        elif self.state.canned_cycle != "G80" and has_arc_or_motion:
            r_raw = line.get_value("R")
            if r_raw is not None:
                self._canned_r_raw = r_raw
            if z_val is not None:
                self._canned_z_raw = z_val
            q_raw = line.get_value("Q")
            if q_raw is not None:
                self._canned_q_raw = q_raw
            p_raw = line.get_value("P")
            if p_raw is not None:
                self._canned_p_raw = p_raw

            l_raw = line.get_value("L")
            repeats = int(l_raw) if l_raw is not None else 1
            # Resolve the two heights once. Repetition only advances the in-plane axes.
            if self._canned_r_raw is None or self._canned_z_raw is None:
                raise ValueError("Missing cycle R or Z")
            canned_r_z = self._canned_r_raw * unit_scale + (
                self._canned_initial_z if is_inc else wcs_offset[2]
            )
            canned_bottom_z = self._canned_z_raw * unit_scale + (
                canned_r_z if is_inc else wcs_offset[2]
            )
            new_z = (
                max(self._canned_initial_z, canned_r_z)
                if state.canned_return == "G98"
                else canned_r_z
            )
            # A linear series reaches its extrema at the first or last hole.
            self._update_envelope(new_x, new_y, canned_r_z)
            if is_inc:
                new_x = state.pos_x + repeats * (x_val or 0.0) * unit_scale
                new_y = state.pos_y + repeats * (y_val or 0.0) * unit_scale
            self._update_envelope(new_x, new_y, canned_bottom_z)
            dist = repeats * abs(canned_r_z - canned_bottom_z)
        else:
            dx = new_x - self.state.pos_x
            dy = new_y - self.state.pos_y
            dz = new_z - self.state.pos_z
            dist = math.sqrt(dx * dx + dy * dy + dz * dz)

        scaled_feed = self.state.feed_rate * unit_scale
        if (
            not is_g28
            and (
                self.state.motion_mode in ("G01", "G02", "G03") or self.state.canned_cycle != "G80"
            )
            and scaled_feed > 0
            and dist > 0
        ):
            self.estimated_cut_time_min += dist / scaled_feed
        if (
            not is_g28
            and self.state.canned_cycle == "G82"
            and has_arc_or_motion
            and self._canned_p_raw is not None
            and self._canned_p_raw > 0
        ):
            l_val = line.get_value("L")
            dwell_repeats = int(l_val) if l_val is not None else 1
            self.estimated_cut_time_min += dwell_repeats * (self._canned_p_raw / 60.0)

        self.state.pos_x = new_x
        self.state.pos_y = new_y
        self.state.pos_z = new_z
        self._update_envelope(new_x, new_y, new_z)

        return StepResult(
            prev_state=prev_state,
            next_state=copy.deepcopy(self.state),
            arc_geometry=arc_geom,
            intermediate_pos=intermediate_pos,
            canned_r_z=canned_r_z,
            canned_bottom_z=canned_bottom_z,
        )
