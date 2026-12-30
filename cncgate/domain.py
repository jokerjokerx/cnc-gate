"""Domain types for run status, coverage tracking, profile provenance, and gate decisions."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Literal

ProfileSource = Literal["explicit", "working_directory", "builtin_example"]


class RunStatus(str, Enum):
    COMPLETED = "COMPLETED"
    PARTIAL = "PARTIAL"
    ABORTED_INPUT_ERROR = "ABORTED_INPUT_ERROR"
    ABORTED_CONFIG_ERROR = "ABORTED_CONFIG_ERROR"
    ABORTED_OUTPUT_ERROR = "ABORTED_OUTPUT_ERROR"
    BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"


class CoverageStatus(str, Enum):
    FULL = "FULL"
    PARTIAL_UNSUPPORTED = "PARTIAL_UNSUPPORTED"
    DEGRADED_POST_ERROR = "DEGRADED_POST_ERROR"
    UNKNOWN = "UNKNOWN"


class GateDecision(str, Enum):
    PASS_SCOPE_ONLY = "PASS_SCOPE_ONLY"
    FAIL_FINDINGS = "FAIL_FINDINGS"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    ERROR = "ERROR"


@dataclass(frozen=True)
class AnalysisLimits:
    """Resource bounds for a single static validation run."""

    max_bytes: int = 2_000_000
    max_lines: int = 100_000
    max_diagnostics: int = 5_000

    @classmethod
    def clamp(
        cls,
        requested: AnalysisLimits | None,
        cap: AnalysisLimits | None = None,
    ) -> AnalysisLimits:
        """Return limits narrowed to at most `cap`; callers may never widen beyond `cap`."""
        ceiling = cap or cls()
        if requested is None:
            return cls(
                max_bytes=ceiling.max_bytes,
                max_lines=ceiling.max_lines,
                max_diagnostics=ceiling.max_diagnostics,
            )
        return cls(
            max_bytes=max(0, min(requested.max_bytes, ceiling.max_bytes)),
            max_lines=max(0, min(requested.max_lines, ceiling.max_lines)),
            max_diagnostics=max(0, min(requested.max_diagnostics, ceiling.max_diagnostics)),
        )


@dataclass
class CoverageReport:
    """Tracks how much of a G-code program was modeled vs skipped/degraded."""

    status: CoverageStatus = CoverageStatus.FULL
    total_lines: int = 0
    modeled_lines: int = 0
    unmodeled_blocks: int = 0
    first_unmodeled_line: int | None = None
    envelope_is_estimate: bool = False
    not_evaluable: list[dict[str, object]] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return {
            "status": self.status.value,
            "total_lines": self.total_lines,
            "modeled_lines": self.modeled_lines,
            "unmodeled_blocks": self.unmodeled_blocks,
            "first_unmodeled_line": self.first_unmodeled_line,
            "envelope_is_estimate": self.envelope_is_estimate,
            "not_evaluable": list(self.not_evaluable),
        }


@dataclass
class EffectiveProfile:
    """Resolved profile metadata for a validation or profile inspection run."""

    source: ProfileSource
    strict_source: bool
    dialect: str
    units: str
    config_sha256: str
    profile_id: str | None = None
    unknown_keys: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return {
            "source": self.source,
            "strict_source": self.strict_source,
            "dialect": self.dialect,
            "units": self.units,
            "config_sha256": self.config_sha256,
            "profile_id": self.profile_id,
            "unknown_keys": list(self.unknown_keys),
        }


def is_nonnegative_count(value: object) -> bool:
    """Counts must be integral and nonnegative; bool is not evidence of a count."""
    return type(value) is int and value >= 0


def _valid_coverage(coverage: CoverageReport) -> bool:
    if not isinstance(coverage, CoverageReport) or coverage.status not in tuple(CoverageStatus):
        return False
    if not all(
        is_nonnegative_count(value)
        for value in (coverage.total_lines, coverage.modeled_lines, coverage.unmodeled_blocks)
    ):
        return False
    if coverage.modeled_lines + coverage.unmodeled_blocks > coverage.total_lines:
        return False
    first = coverage.first_unmodeled_line
    if first is None:
        if coverage.unmodeled_blocks != 0:
            return False
    elif (
        type(first) is not int
        or not 1 <= first <= coverage.total_lines
        or coverage.unmodeled_blocks == 0
    ):
        return False
    if (
        type(coverage.envelope_is_estimate) is not bool
        or not isinstance(coverage.not_evaluable, list)
        or any(not isinstance(item, dict) for item in coverage.not_evaluable)
    ):
        return False
    # FULL is incompatible with explicit evidence of a skipped/degraded block.
    return coverage.status != CoverageStatus.FULL or (
        coverage.unmodeled_blocks == 0
        and not coverage.envelope_is_estimate
        and not coverage.not_evaluable
    )


def evaluate_gate_decision(
    run_status: RunStatus,
    coverage: CoverageReport,
    error_count: int,
    warning_count: int,
) -> GateDecision:
    """Compute a conservative gate decision from run status, coverage, and finding counts."""
    if (
        run_status not in (RunStatus.COMPLETED, RunStatus.PARTIAL)
        or not is_nonnegative_count(error_count)
        or not is_nonnegative_count(warning_count)
        or not _valid_coverage(coverage)
    ):
        return GateDecision.ERROR
    if error_count > 0:
        return GateDecision.FAIL_FINDINGS
    if (
        run_status != RunStatus.COMPLETED
        or coverage.status != CoverageStatus.FULL
        or warning_count > 0
    ):
        return GateDecision.REVIEW_REQUIRED
    return GateDecision.PASS_SCOPE_ONLY
