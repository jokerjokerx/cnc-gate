"""Unified static analysis service producing Report v2 domain bundles."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from functools import lru_cache
from importlib.resources import files
from importlib.resources.abc import Traversable

from cncgate.config import GateConfig
from cncgate.domain import (
    AnalysisLimits,
    CoverageReport,
    EffectiveProfile,
    GateDecision,
    ProfileSource,
    RunStatus,
    evaluate_gate_decision,
)
from cncgate.reporters.provenance import Provenance, make_provenance
from cncgate.rules.engine import ValidationResult, validate_gcode

RULESET_REVISION = "v0.3-static-1"
CAPABILITY_REVISION = "v1"


def _compute_package_source_sha256() -> str | None:
    """Hash accessible package Python source bytes and relative names, not runtime attestation.

    A source-only fingerprint distinguishes builds with the same declared version.
    Do not substitute a version string or a constant when source bytes are unavailable.
    """
    records: list[tuple[str, bytes]] = []

    def visit(directory: Traversable, prefix: str = "") -> None:
        for child in sorted(directory.iterdir(), key=lambda item: item.name):
            name = prefix + child.name
            if child.is_dir() and child.name != "__pycache__":
                visit(child, name + "/")
            elif child.is_file() and child.name.endswith(".py"):
                records.append((name, hashlib.sha256(child.read_bytes()).digest()))

    try:
        visit(files("cncgate"))
    except (OSError, ImportError, TypeError, RecursionError):
        return None
    if not records:
        return None
    digest = hashlib.sha256()
    for name, content_digest in sorted(records):
        name_bytes = name.encode("utf-8")
        digest.update(len(name_bytes).to_bytes(8, "big"))
        digest.update(name_bytes)
        digest.update(content_digest)
    return digest.hexdigest()


@lru_cache(maxsize=1)
def package_source_sha256() -> str | None:
    """Snapshot the package source once per process; not a hot-reload attestation."""
    return _compute_package_source_sha256()


@dataclass
class RunReportV2:
    """Complete structured result bundle for opt-in Report v2 output."""

    result: ValidationResult
    run_status: RunStatus
    gate_decision: GateDecision
    coverage: CoverageReport
    effective_profile: EffectiveProfile
    provenance: Provenance
    ruleset_revision: str
    capability_revision: str
    input_text_sha256: str | None = None
    package_source_sha256: str | None = None


def analyze_gcode(
    gcode_text: str,
    *,
    dialect: str | None = None,
    config: GateConfig | None = None,
    profile_source: ProfileSource = "builtin_example",
    strict_source: bool = False,
    profile_id: str | None = None,
    unknown_keys: list[str] | None = None,
    limits: AnalysisLimits | None = None,
) -> RunReportV2:
    """Run static validation and assemble a Report v2 bundle."""
    cfg = config or GateConfig()
    result = validate_gcode(gcode_text, dialect=dialect, config=cfg, limits=limits)
    provenance = make_provenance(cfg, dialect)
    effective_profile = EffectiveProfile(
        source=profile_source,
        strict_source=strict_source,
        dialect=provenance["dialect"],
        units=provenance["units"],
        config_sha256=provenance["config_sha256"],
        profile_id=profile_id,
        unknown_keys=list(unknown_keys or []),
    )
    gate_decision = evaluate_gate_decision(
        result.run_status,
        result.coverage,
        result.error_count,
        result.warning_count,
    )
    return RunReportV2(
        result=result,
        run_status=result.run_status,
        gate_decision=gate_decision,
        coverage=result.coverage,
        effective_profile=effective_profile,
        provenance=provenance,
        ruleset_revision=RULESET_REVISION,
        capability_revision=CAPABILITY_REVISION,
        # Text passed to analysis (UTF-8), not the original file bytes or path.
        input_text_sha256=(
            hashlib.sha256(gcode_text.encode("utf-8")).hexdigest()
            if result.run_status in (RunStatus.COMPLETED, RunStatus.PARTIAL)
            else None
        ),
        package_source_sha256=package_source_sha256(),
    )
