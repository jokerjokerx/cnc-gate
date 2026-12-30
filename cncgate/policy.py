"""Read-only CI batch policy evaluation over CNC-Gate report evidence."""

from __future__ import annotations

import tomllib
from dataclasses import asdict, dataclass, field
from pathlib import Path

from cncgate.domain import CoverageStatus, GateDecision, RunStatus

_ALLOWED_POLICY_KEYS = {
    "policy_version",
    "fail_on_errors",
    "fail_on_new_findings",
    "fail_on_modified_findings",
    "fail_on_ambiguous",
    "require_full_coverage",
    "allow_warnings",
}

_DECISION_SEVERITY = {
    GateDecision.PASS_SCOPE_ONLY.value: 0,
    GateDecision.REVIEW_REQUIRED.value: 1,
    GateDecision.FAIL_FINDINGS.value: 2,
    GateDecision.ERROR.value: 3,
}

_ABORTED_OR_EXHAUSTED = {
    RunStatus.ABORTED_INPUT_ERROR.value,
    RunStatus.ABORTED_CONFIG_ERROR.value,
    RunStatus.ABORTED_OUTPUT_ERROR.value,
    RunStatus.BUDGET_EXHAUSTED.value,
}


@dataclass(frozen=True)
class PolicyConfig:
    """Declarative CI gating rules evaluated strictly read-only over evidence."""

    policy_version: str = "v0.4-default"
    fail_on_errors: bool = True
    fail_on_new_findings: bool = True
    fail_on_modified_findings: bool = True
    fail_on_ambiguous: bool = True
    require_full_coverage: bool = True
    allow_warnings: bool = False

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class CaseEvaluation:
    """Policy evaluation outcome for a single program or comparison case."""

    case_id: str
    run_status: str
    coverage_status: str
    error_count: int
    warning_count: int
    gate_decision: str
    reasons: list[str] = field(default_factory=list)
    diff_summary: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, object]:
        return {
            "case_id": self.case_id,
            "run_status": self.run_status,
            "coverage_status": self.coverage_status,
            "error_count": self.error_count,
            "warning_count": self.warning_count,
            "gate_decision": self.gate_decision,
            "reasons": list(self.reasons),
            "diff_summary": dict(self.diff_summary),
        }


@dataclass(frozen=True)
class BatchPolicyDecision:
    """Worst-case folded policy outcome across a batch of evaluated cases."""

    policy_version: str
    gate_decision: str
    total_cases: int
    decision_counts: dict[str, int]
    findings_present: bool
    coverage_gaps_present: bool
    ambiguity_present: bool
    execution_errors_present: bool
    cases: list[CaseEvaluation]
    human_review_record_template: dict[str, object]

    def to_dict(self) -> dict[str, object]:
        return {
            "policy_version": self.policy_version,
            "gate_decision": self.gate_decision,
            "total_cases": self.total_cases,
            "decision_counts": dict(self.decision_counts),
            "findings_present": self.findings_present,
            "coverage_gaps_present": self.coverage_gaps_present,
            "ambiguity_present": self.ambiguity_present,
            "execution_errors_present": self.execution_errors_present,
            "cases": [c.to_dict() for c in self.cases],
            "human_review_record_template": dict(self.human_review_record_template),
        }


def load_policy(path: str | Path | None = None) -> PolicyConfig:
    """Load and validate a `[policy]` TOML table, or return defaults if path is None."""
    if path is None:
        return PolicyConfig()
    raw = Path(path).read_bytes()
    data = tomllib.loads(raw.decode("utf-8-sig"))
    if "policy" not in data:
        raise ValueError("Policy TOML must contain a [policy] table.")
    section = data["policy"]
    if not isinstance(section, dict):
        raise ValueError("Config 'policy' must be a table.")  # noqa: TRY004

    unknown = sorted(set(section) - _ALLOWED_POLICY_KEYS)
    if unknown:
        raise ValueError(f"Unknown policy key(s): {', '.join(unknown)}")

    defaults = PolicyConfig()
    policy_version = section.get("policy_version", defaults.policy_version)
    if not isinstance(policy_version, str) or not policy_version.strip():
        raise ValueError("Policy 'policy_version' must be a non-empty string.")

    bool_values: dict[str, bool] = {}
    for key in _ALLOWED_POLICY_KEYS - {"policy_version"}:
        val = section.get(key, getattr(defaults, key))
        if not isinstance(val, bool):
            raise ValueError(f"Policy '{key}' must be a boolean, got {type(val).__name__}.")  # noqa: TRY004
        bool_values[key] = val

    return PolicyConfig(policy_version=policy_version, **bool_values)


def _worst_decision(current: str, candidate: str) -> str:
    if _DECISION_SEVERITY[candidate] > _DECISION_SEVERITY[current]:
        return candidate
    return current


def evaluate_case_policy(
    *,
    case_id: str,
    run_status: str,
    coverage_status: str,
    error_count: int,
    warning_count: int,
    diff_summary: dict[str, int] | None = None,
    policy: PolicyConfig | None = None,
) -> CaseEvaluation:
    """Evaluate a single case strictly read-only over its evidence."""
    pol = policy or PolicyConfig()
    diff = dict(diff_summary or {})
    reasons: list[str] = []
    decision = GateDecision.PASS_SCOPE_ONLY.value

    if run_status in _ABORTED_OR_EXHAUSTED:
        decision = _worst_decision(decision, GateDecision.ERROR.value)
        reasons.append(f"Execution did not complete cleanly (run_status={run_status}).")

    if error_count > 0:
        target = (
            GateDecision.FAIL_FINDINGS.value
            if pol.fail_on_errors
            else GateDecision.REVIEW_REQUIRED.value
        )
        decision = _worst_decision(decision, target)
        reasons.append(f"Program has {error_count} ERROR finding(s).")

    if diff.get("new", 0) > 0:
        target = (
            GateDecision.FAIL_FINDINGS.value
            if pol.fail_on_new_findings
            else GateDecision.REVIEW_REQUIRED.value
        )
        decision = _worst_decision(decision, target)
        reasons.append(f"Diff detected {diff['new']} new finding(s).")

    if diff.get("modified", 0) > 0:
        target = (
            GateDecision.FAIL_FINDINGS.value
            if pol.fail_on_modified_findings
            else GateDecision.REVIEW_REQUIRED.value
        )
        decision = _worst_decision(decision, target)
        reasons.append(f"Diff detected {diff['modified']} modified finding(s).")

    if diff.get("ambiguous", 0) > 0:
        target = (
            GateDecision.FAIL_FINDINGS.value
            if pol.fail_on_ambiguous
            else GateDecision.REVIEW_REQUIRED.value
        )
        decision = _worst_decision(decision, target)
        reasons.append(f"Diff detected {diff['ambiguous']} ambiguous finding(s).")

    if coverage_status != CoverageStatus.FULL.value:
        if pol.require_full_coverage:
            decision = _worst_decision(decision, GateDecision.REVIEW_REQUIRED.value)
        reasons.append(f"Static coverage is not FULL (coverage_status={coverage_status}).")

    if warning_count > 0 and not pol.allow_warnings:
        decision = _worst_decision(decision, GateDecision.REVIEW_REQUIRED.value)
        reasons.append(f"Program has {warning_count} WARNING finding(s) and allow_warnings=false.")

    return CaseEvaluation(
        case_id=case_id,
        run_status=run_status,
        coverage_status=coverage_status,
        error_count=error_count,
        warning_count=warning_count,
        gate_decision=decision,
        reasons=reasons,
        diff_summary=diff,
    )


def evaluate_batch_policy(
    cases: list[CaseEvaluation],
    policy: PolicyConfig | None = None,
) -> BatchPolicyDecision:
    """Fold case decisions using worst-case semantics (ERROR > FAIL_FINDINGS > REVIEW_REQUIRED > PASS_SCOPE_ONLY)."""
    pol = policy or PolicyConfig()
    counts = {
        GateDecision.PASS_SCOPE_ONLY.value: 0,
        GateDecision.REVIEW_REQUIRED.value: 0,
        GateDecision.FAIL_FINDINGS.value: 0,
        GateDecision.ERROR.value: 0,
    }
    overall = GateDecision.PASS_SCOPE_ONLY.value if cases else GateDecision.REVIEW_REQUIRED.value

    findings_present = False
    coverage_gaps_present = False
    ambiguity_present = False
    execution_errors_present = False

    for case in cases:
        counts[case.gate_decision] = counts.get(case.gate_decision, 0) + 1
        overall = _worst_decision(overall, case.gate_decision)
        if (
            case.error_count > 0
            or case.warning_count > 0
            or case.diff_summary.get("new", 0) > 0
            or case.diff_summary.get("modified", 0) > 0
        ):
            findings_present = True
        if case.coverage_status != CoverageStatus.FULL.value:
            coverage_gaps_present = True
        if case.diff_summary.get("ambiguous", 0) > 0:
            ambiguity_present = True
        if case.run_status in _ABORTED_OR_EXHAUSTED:
            execution_errors_present = True

    review_template: dict[str, object] = {
        "software_gate_decision": overall,
        "reviewer_role": "cam_or_manufacturing_engineer",
        "review_status": "PENDING_HUMAN_SIGNOFF",
        "physical_machine_approval": False,
        "disclaimer": (
            "Static software linting within declared scope only. "
            "Human sign-off here records software/CAM review and does NOT certify "
            "physical machine safety, collision freedom, or controller execution."
        ),
    }

    return BatchPolicyDecision(
        policy_version=pol.policy_version,
        gate_decision=overall,
        total_cases=len(cases),
        decision_counts=counts,
        findings_present=findings_present,
        coverage_gaps_present=coverage_gaps_present,
        ambiguity_present=ambiguity_present,
        execution_errors_present=execution_errors_present,
        cases=list(cases),
        human_review_record_template=review_template,
    )
