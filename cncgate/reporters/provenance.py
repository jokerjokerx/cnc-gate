"""Record only the settings needed to compare offline CLI reports, never their file paths."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict
from typing import TypedDict

from cncgate import __version__
from cncgate.config import GateConfig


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
