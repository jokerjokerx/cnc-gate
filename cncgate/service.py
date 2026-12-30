"""Unified static analysis service producing Report v2 domain bundles."""

from __future__ import annotations

from dataclasses import dataclass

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
    )
