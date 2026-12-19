"""Record only the settings needed to compare offline CLI reports, never their file paths."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict
from typing import TypedDict

from cncgate import __version__
from cncgate.config import GateConfig, ProfileSource


class Provenance(TypedDict):
    schema: int
    checker_version: str
    dialect: str
    units: str
    config_sha256: str


def make_provenance(config: GateConfig, dialect: str | None) -> Provenance:
    effective_dialect = (dialect or config.dialect).lower()
    profile = asdict(config)
    profile["dialect"] = effective_dialect
    canonical = json.dumps(profile, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return {
        "schema": 1,
        "checker_version": __version__,
        "dialect": effective_dialect,
        "units": config.units,
        "config_sha256": hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
    }


def valid_provenance(data: object) -> bool:
    if not isinstance(data, dict) or type(data.get("schema")) is not int or data["schema"] != 1:
        return False
    for key in ("checker_version", "dialect"):
        value = data.get(key)
        if not isinstance(value, str) or not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9.+_-]{0,127}", value
        ):
            return False
    digest = data.get("config_sha256")
    return (
        data.get("units") in ("mm", "inch")
        and isinstance(digest, str)
        and re.fullmatch(r"[0-9a-f]{64}", digest) is not None
    )


def format_profile(
    config: GateConfig, dialect: str | None, source: ProfileSource, output: str
) -> str:
    """A deliberately small public view: never serialize the entire profile or its filename."""
    info = make_provenance(config, dialect)
    rules = {
        "require_coolant_on_cut": config.rules.require_coolant_on_cut,
        "strict_cutter_comp": config.rules.strict_cutter_comp,
    }
    note = (
        "Built-in example defaults only; no config file was loaded."
        if source == "builtin_example"
        else "Unspecified settings inherit the built-in example defaults."
    )
    if output == "json":
        return json.dumps(
            {"source": source, "provenance": info, "rules": rules, "note": note}, indent=2
        )
    labels = {
        "explicit": "explicit (--config)",
        "working_directory": "working directory (.cncgate.toml)",
        "builtin_example": "built-in example",
    }
    return "\n".join(
        [
            f"Profile source: {labels[source]}",
            note,
            f"Checker: {info['checker_version']} | Dialect: {info['dialect']} | Units: {info['units']}",
            *(f"Rule {key}: {'on' if enabled else 'off'}" for key, enabled in rules.items()),
            f"Config SHA-256: {info['config_sha256']}",
        ]
    )
