"""Configuration loader and strict validator for .cncgate.toml."""

from __future__ import annotations

import math
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from cncgate.dialects.parser import SUPPORTED_DIALECTS
from cncgate.domain import ProfileSource

DEFAULT_CONFIG_PATH = Path(".cncgate.toml")

_KNOWN_SECTIONS = frozenset({"machine", "limits", "tools", "rules", "work_offsets", "reference"})
_KNOWN_SECTION_KEYS: dict[str, frozenset[str]] = {
    "machine": frozenset({"dialect", "units", "safe_z", "tool_change_z"}),
    "limits": frozenset({"x", "y", "z", "a", "b"}),
    "rules": frozenset({"require_coolant_on_cut", "strict_cutter_comp"}),
    "reference": frozenset({"x", "y", "z", "a", "b"}),
}


class ProfileSourceError(ValueError):
    """Raised when a strict profile source requirement is not satisfied."""


@dataclass
class MachineLimits:
    x: tuple[float, float] = (-400.0, 400.0)
    y: tuple[float, float] = (-250.0, 250.0)
    z: tuple[float, float] = (-300.0, 50.0)
    a: tuple[float, float] = (-360.0, 360.0)
    b: tuple[float, float] = (-180.0, 180.0)


@dataclass
class RulesConfig:
    require_coolant_on_cut: bool = False
    strict_cutter_comp: bool = True


@dataclass
class GateConfig:
    dialect: str = "fanuc"
    units: str = "mm"
    safe_z: float = 50.0
    tool_change_z: float = 50.0
    limits: MachineLimits = field(default_factory=MachineLimits)
    tools: dict[int, float] = field(default_factory=lambda: {1: 5.0, 2: 3.0})
    rules: RulesConfig = field(default_factory=RulesConfig)
    work_offsets: dict[str, tuple[float, float, float]] = field(
        default_factory=lambda: {
            "G54": (0.0, 0.0, 0.0),
            "G55": (0.0, 0.0, 0.0),
            "G56": (0.0, 0.0, 0.0),
            "G57": (0.0, 0.0, 0.0),
            "G58": (0.0, 0.0, 0.0),
            "G59": (0.0, 0.0, 0.0),
        }
    )
    reference: dict[str, float] = field(default_factory=dict)


def _require_finite_float(val: object, name: str) -> float:
    if type(val) not in (int, float):
        raise ValueError(f"Config '{name}' must be a finite number, got {type(val).__name__}.")
    try:
        fval = float(val)
    except OverflowError as exc:
        raise ValueError(f"Config {name} is out of range") from exc
    if not math.isfinite(fval) or abs(fval) > 1e30:
        raise ValueError(f"Config '{name}' must be finite and within ±1e30, got {val}.")
    return fval


def _find_unknown_keys(data: dict[str, object]) -> list[str]:
    """Return sorted unknown top-level and known-section keys in parsed TOML data."""
    unknown: list[str] = []
    for key in sorted(data):
        if key not in _KNOWN_SECTIONS:
            unknown.append(key)
    for section, allowed in _KNOWN_SECTION_KEYS.items():
        sub = data.get(section)
        if isinstance(sub, dict):
            for key in sorted(sub):
                if key not in allowed:
                    unknown.append(f"{section}.{key}")
    return unknown


def load_config(config_path: str | Path | None = None) -> GateConfig:
    """Load and validate GateConfig from a TOML file, or return defaults if not provided."""
    return load_config_with_source(config_path)[0]


def load_config_with_source(
    config_path: str | Path | None = None,
    *,
    require_profile: bool = False,
    reject_unknown_keys: bool = False,
) -> tuple[GateConfig, ProfileSource]:
    """Use the same selection and validation rules for checks and profile inspection."""
    cfg, source, _ = load_config_with_details(
        config_path,
        require_profile=require_profile,
        reject_unknown_keys=reject_unknown_keys,
    )
    return cfg, source


def load_config_with_details(
    config_path: str | Path | None = None,
    *,
    require_profile: bool = False,
    reject_unknown_keys: bool = False,
) -> tuple[GateConfig, ProfileSource, list[str]]:
    """Load GateConfig along with its resolved source and any unknown TOML keys."""
    cfg = GateConfig()
    source: ProfileSource = "explicit"
    if config_path is None:
        # Probe the directory entry itself: a dangling link is not an absent profile.
        try:
            DEFAULT_CONFIG_PATH.lstat()
        except FileNotFoundError:
            if require_profile:
                raise ProfileSourceError(
                    "Explicit or working-directory .cncgate.toml profile is required."
                ) from None
            return cfg, "builtin_example", []
        config_path = DEFAULT_CONFIG_PATH
        source = "working_directory"

    path = Path(config_path)
    try:
        with path.open("rb") as f:
            data = tomllib.load(f)
    except FileNotFoundError as exc:
        raise FileNotFoundError(f"Config file not found: {path}") from exc

    unknown_keys = _find_unknown_keys(data)
    if reject_unknown_keys and unknown_keys:
        raise ValueError(f"Unknown configuration key(s): {', '.join(unknown_keys)}")

    for section in ("machine", "limits", "tools", "rules", "work_offsets", "reference"):
        if section in data and not isinstance(data[section], dict):
            raise ValueError(f"Config '{section}' must be a table.")
    for axis, value in data.get("reference", {}).items():
        if axis.lower() not in ("x", "y", "z", "a", "b"):
            raise ValueError(f"Invalid reference axis {axis}")
        cfg.reference[axis.lower()] = _require_finite_float(value, f"reference.{axis}")

    machine = data.get("machine", {})
    if "dialect" in machine:
        dialect = str(machine["dialect"]).lower()
        if dialect not in SUPPORTED_DIALECTS:
            raise ValueError(f"Unsupported dialect '{dialect}' in config.")
        cfg.dialect = dialect
    if "units" in machine:
        units = str(machine["units"]).lower()
        if units not in ("mm", "inch"):
            raise ValueError(f"Config 'machine.units' must be 'mm' or 'inch', got '{units}'.")
        cfg.units = units
    if "safe_z" in machine:
        cfg.safe_z = _require_finite_float(machine["safe_z"], "machine.safe_z")
    if "tool_change_z" in machine:
        cfg.tool_change_z = _require_finite_float(machine["tool_change_z"], "machine.tool_change_z")
    elif "safe_z" in machine:
        cfg.tool_change_z = cfg.safe_z

    limits = data.get("limits", {})
    for axis in ("x", "y", "z", "a", "b"):
        if axis in limits:
            pair = limits[axis]
            if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                raise ValueError(f"Config 'limits.{axis}' must be a [min, max] pair.")
            lo = _require_finite_float(pair[0], f"limits.{axis}[0]")
            hi = _require_finite_float(pair[1], f"limits.{axis}[1]")
            if lo >= hi:
                raise ValueError(f"Config 'limits.{axis}' min ({lo}) must be < max ({hi}).")
            setattr(cfg.limits, axis, (lo, hi))

    if "tools" in data:
        if not isinstance(data["tools"], dict):
            raise ValueError("Config 'tools' must be a table.")
        parsed_tools: dict[int, float] = {}
        for k, v in data["tools"].items():
            key_str = str(k).upper()
            key_str = key_str.removeprefix("T")
            if not key_str.isdigit():
                raise ValueError(f"Invalid tool key '{k}' in config.")
            radius = _require_finite_float(v, f"tools.{k}")
            if radius <= 0:
                raise ValueError(f"Tool '{k}' radius must be > 0, got {radius}.")
            parsed_tools[int(key_str)] = radius
        cfg.tools = parsed_tools

    rules = data.get("rules", {})
    if "require_coolant_on_cut" in rules:
        if not isinstance(rules["require_coolant_on_cut"], bool):
            raise ValueError("Config 'rules.require_coolant_on_cut' must be a boolean.")
        cfg.rules.require_coolant_on_cut = rules["require_coolant_on_cut"]
    if "strict_cutter_comp" in rules:
        if not isinstance(rules["strict_cutter_comp"], bool):
            raise ValueError("Config 'rules.strict_cutter_comp' must be a boolean.")
        cfg.rules.strict_cutter_comp = rules["strict_cutter_comp"]

    offsets = data.get("work_offsets", {})
    for wcs, vals in offsets.items():
        if wcs.upper() not in {*cfg.work_offsets, "G59.1", "G59.2", "G59.3"}:
            raise ValueError(f"Unsupported work offset {wcs}")
        if not isinstance(vals, (list, tuple)) or len(vals) != 3:
            raise ValueError(f"Config 'work_offsets.{wcs}' must be a [x, y, z] list.")
        ox = _require_finite_float(vals[0], f"work_offsets.{wcs}[0]")
        oy = _require_finite_float(vals[1], f"work_offsets.{wcs}[1]")
        oz = _require_finite_float(vals[2], f"work_offsets.{wcs}[2]")
        cfg.work_offsets[wcs.upper()] = (ox, oy, oz)

    return cfg, source, unknown_keys
