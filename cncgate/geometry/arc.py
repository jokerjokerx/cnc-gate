"""2D/helical arc geometry calculation for G02/G03 across G17/G18/G19 planes."""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class ArcGeometry:
    valid: bool
    radius: float
    arc_length: float
    min_u: float
    max_u: float
    min_v: float
    max_v: float
    error_reason: str = ""


def compute_arc_geometry(
    u0: float,
    v0: float,
    u1: float,
    v1: float,
    w0: float,
    w1: float,
    i_off: float | None,
    j_off: float | None,
    r_val: float | None,
    clockwise: bool,
    p_turns: int = 1,
) -> ArcGeometry:
    """Compute arc radius, length, and U/V extrema in the active plane.

    For G17: (U, V, W) = (X, Y, Z) with offsets (I, J)
    For G18: (U, V, W) = (Z, X, Y) with offsets (K, I)
    For G19: (U, V, W) = (Y, Z, X) with offsets (J, K)
    """
    dw = w1 - w0
    du_chord = u1 - u0
    dv_chord = v1 - v0
    chord = math.hypot(du_chord, dv_chord)

    if r_val is not None:
        radius = abs(r_val)
        if radius <= 1e-9:
            return ArcGeometry(False, 0.0, 0.0, u0, u0, v0, v0, "Arc radius R must be > 0.")
        if chord < 1e-9:
            return ArcGeometry(
                False,
                radius,
                0.0,
                u0,
                u0,
                v0,
                v0,
                "Full circle cannot be specified with R; use I/J/K.",
            )
        if chord > 2.0 * radius + 1e-4:
            return ArcGeometry(
                False,
                radius,
                0.0,
                min(u0, u1),
                max(u0, u1),
                min(v0, v1),
                max(v0, v1),
                f"Chord length {chord:.3f} exceeds 2*R ({2.0 * radius:.3f}).",
            )
        half_chord = chord / 2.0
        h = math.sqrt(max(0.0, radius * radius - half_chord * half_chord))
        mx = (u0 + u1) / 2.0
        my = (v0 + v1) / 2.0
        nx = -dv_chord / chord
        ny = du_chord / chord
        # Choose center side based on CW/CCW and sign of R
        sign = 1.0 if (clockwise ^ (r_val > 0)) else -1.0
        cu = mx + sign * h * nx
        cv = my + sign * h * ny
    else:
        iu = i_off or 0.0
        jv = j_off or 0.0
        if abs(iu) < 1e-9 and abs(jv) < 1e-9:
            return ArcGeometry(
                False, 0.0, 0.0, u0, u0, v0, v0, "Arc missing both R and I/J/K offsets."
            )
        cu = u0 + iu
        cv = v0 + jv
        r_start = math.hypot(u0 - cu, v0 - cv)
        r_end = math.hypot(u1 - cu, v1 - cv)
        if abs(r_start - r_end) > 0.05:
            return ArcGeometry(
                False,
                r_start,
                0.0,
                min(u0, u1),
                max(u0, u1),
                min(v0, v1),
                max(v0, v1),
                f"Arc start radius ({r_start:.3f}) != end radius ({r_end:.3f}).",
            )
        radius = r_start

    ang0 = math.atan2(v0 - cv, u0 - cu)
    ang1 = math.atan2(v1 - cv, u1 - cu)

    if chord < 1e-6:
        sweep = 2.0 * math.pi
    elif clockwise:
        sweep = (ang0 - ang1) % (2.0 * math.pi)
        if sweep < 1e-9:
            sweep = 2.0 * math.pi
    else:
        sweep = (ang1 - ang0) % (2.0 * math.pi)
        if sweep < 1e-9:
            sweep = 2.0 * math.pi

    if not isinstance(p_turns, int) or p_turns < 1:
        return ArcGeometry(False, radius, 0.0, u0, u0, v0, v0, "Invalid turn count.")
    turns = p_turns
    effective_sweep = sweep + (turns - 1) * 2.0 * math.pi
    planar_len = radius * effective_sweep
    arc_length = math.hypot(planar_len, dw)

    min_u = min(u0, u1)
    max_u = max(u0, u1)
    min_v = min(v0, v1)
    max_v = max(v0, v1)

    if turns > 1:
        min_u = min(min_u, cu - radius)
        max_u = max(max_u, cu + radius)
        min_v = min(min_v, cv - radius)
        max_v = max(max_v, cv + radius)
    else:
        # Check cardinal angles: 0 (+U), pi/2 (+V), pi (-U), 3pi/2 (-V)
        for card_ang, coord_u, coord_v in (
            (0.0, cu + radius, cv),
            (math.pi / 2.0, cu, cv + radius),
            (math.pi, cu - radius, cv),
            (3.0 * math.pi / 2.0, cu, cv - radius),
        ):
            if clockwise:
                delta = (ang0 - card_ang) % (2.0 * math.pi)
            else:
                delta = (card_ang - ang0) % (2.0 * math.pi)
            if delta <= sweep + 1e-9:
                min_u = min(min_u, coord_u)
                max_u = max(max_u, coord_u)
                min_v = min(min_v, coord_v)
                max_v = max(max_v, coord_v)

    return ArcGeometry(True, radius, arc_length, min_u, max_u, min_v, max_v)
