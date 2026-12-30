"""Deterministic multi-program batch validation, diffing, and policy gating."""

from __future__ import annotations

import json
import re
import tomllib
from dataclasses import dataclass, replace
from pathlib import Path

from cncgate.config import GateConfig, ProfileSource, ProfileSourceError, load_config_with_details
from cncgate.dialects.parser import SUPPORTED_DIALECTS
from cncgate.domain import CoverageStatus, GateDecision, RunStatus
from cncgate.input_limits import InputBudgetExceeded, read_program_text
from cncgate.policy import (
    BatchPolicyDecision,
    CaseEvaluation,
    evaluate_batch_policy,
    evaluate_case_policy,
    load_policy,
)
from cncgate.reporters.compare import (
    ReportError,
    compare_counts_with_evidence,
    compare_findings_with_provenance,
    format_changes,
)
from cncgate.reporters.file_output import ReportOutputConflict, write_report
from cncgate.reporters.finding_diff import format_finding_changes
from cncgate.reporters.formatter import format_sarif
from cncgate.reporters.html_viewer import render_batch_html
from cncgate.reporters.report_v2 import format_v2_json, format_v2_redacted_json
from cncgate.service import analyze_gcode

_SAFE_CASE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class ManifestError(ValueError):
    """Raised when a project manifest or its path boundaries are invalid."""


@dataclass(frozen=True)
class BatchCaseSpec:
    """Single program entry in a batch project manifest."""

    case_id: str
    candidate: Path
    baseline_report: Path | None = None
    dialect: str | None = None


@dataclass(frozen=True)
class ProjectManifest:
    """Validated project manifest rooted at `project_root`."""

    schema: int
    name: str
    project_root: Path
    manifest_path: Path
    dialect: str | None
    profile: Path | None
    require_profile: bool
    cases: list[BatchCaseSpec]


@dataclass(frozen=True)
class BatchRunResult:
    """Completed batch run outputs and worst-case policy decision."""

    manifest: ProjectManifest
    decision: BatchPolicyDecision
    exit_code: int
    batch_index_path: Path
    redacted_index_path: Path
    review_summary_path: Path


def _resolve_bounded_path(raw_path: object, project_root: Path, field_name: str) -> Path:
    """Resolve a manifest-relative path strictly inside `project_root` (fail closed)."""
    if not isinstance(raw_path, str) or not raw_path.strip():
        raise ManifestError(f"Manifest field '{field_name}' must be a non-empty relative path.")
    if raw_path.startswith(("\\\\", "//")):
        raise ManifestError(f"Manifest field '{field_name}' cannot be a UNC/network path.")
    candidate = Path(raw_path)
    if candidate.is_absolute():
        raise ManifestError(f"Manifest field '{field_name}' must be relative, got absolute path.")
    joined = project_root / candidate
    try:
        resolved = joined.resolve()
    except OSError as exc:
        raise ManifestError(f"Cannot resolve path for '{field_name}': {exc}") from exc
    if not resolved.is_relative_to(project_root):
        raise ManifestError(f"Manifest field '{field_name}' escapes project root boundary.")
    return resolved


def load_project_manifest(manifest_path: Path) -> ProjectManifest:
    """Load and strictly validate a TOML project manifest."""
    try:
        manifest_resolved = manifest_path.resolve(strict=True)
    except (FileNotFoundError, OSError) as exc:
        raise ManifestError(f"Project manifest not found: {manifest_path}") from exc
    project_root = manifest_resolved.parent

    try:
        data = tomllib.loads(manifest_resolved.read_bytes().decode("utf-8-sig"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ManifestError(f"Cannot parse project manifest TOML: {exc}") from exc

    project = data.get("project")
    if not isinstance(project, dict):
        raise ManifestError("Manifest must contain a [project] table.")
    schema = project.get("schema")
    if type(schema) is not int or schema != 1:
        raise ManifestError(f"Unsupported project manifest schema: {schema!r} (expected 1).")
    name = project.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ManifestError("Manifest [project].name must be a non-empty string.")

    dialect = project.get("dialect")
    if dialect is not None:
        if not isinstance(dialect, str) or dialect.lower() not in SUPPORTED_DIALECTS:
            raise ManifestError(f"Unsupported [project].dialect: {dialect!r}")
        dialect = dialect.lower()

    require_profile = project.get("require_profile", False)
    if not isinstance(require_profile, bool):
        raise ManifestError("Manifest [project].require_profile must be a boolean.")

    raw_profile = project.get("profile")
    profile: Path | None = None
    if raw_profile is not None:
        profile = _resolve_bounded_path(raw_profile, project_root, "project.profile")

    raw_cases = data.get("cases")
    if not isinstance(raw_cases, list) or not raw_cases:
        raise ManifestError("Manifest must define at least one [[cases]] entry.")

    seen_ids: set[str] = set()
    cases: list[BatchCaseSpec] = []
    for idx, entry in enumerate(raw_cases):
        if not isinstance(entry, dict):
            raise ManifestError(f"cases[{idx}] must be a table.")
        case_id = entry.get("case_id")
        if (
            not isinstance(case_id, str)
            or not _SAFE_CASE_ID_RE.fullmatch(case_id)
            or ".." in case_id
        ):
            raise ManifestError(
                f"cases[{idx}].case_id must match [A-Za-z0-9][A-Za-z0-9._-]* without '..'."
            )
        if case_id in seen_ids:
            raise ManifestError(f"Duplicate case_id in manifest: '{case_id}'.")
        seen_ids.add(case_id)

        cand_path = _resolve_bounded_path(
            entry.get("candidate"), project_root, f"cases[{idx}].candidate"
        )
        base_path: Path | None = None
        if entry.get("baseline_report") is not None:
            base_path = _resolve_bounded_path(
                entry.get("baseline_report"), project_root, f"cases[{idx}].baseline_report"
            )
        case_dialect = entry.get("dialect")
        if case_dialect is not None:
            if not isinstance(case_dialect, str) or case_dialect.lower() not in SUPPORTED_DIALECTS:
                raise ManifestError(f"Unsupported cases[{idx}].dialect: {case_dialect!r}")
            case_dialect = case_dialect.lower()

        cases.append(
            BatchCaseSpec(
                case_id=case_id,
                candidate=cand_path,
                baseline_report=base_path,
                dialect=case_dialect,
            )
        )

    cases.sort(key=lambda c: c.case_id)
    return ProjectManifest(
        schema=schema,
        name=name.strip(),
        project_root=project_root,
        manifest_path=manifest_resolved,
        dialect=dialect,
        profile=profile,
        require_profile=require_profile,
        cases=cases,
    )


def _ensure_safe_out_dir(out_dir: Path, protected_files: list[Path]) -> Path:
    resolved_out = out_dir.resolve()
    for protected in protected_files:
        resolved_prot = protected.resolve()
        if resolved_out == resolved_prot or resolved_prot.is_relative_to(resolved_out):
            raise ReportOutputConflict(
                "Batch output directory cannot overlap manifest, config, or input files."
            )
    return resolved_out


def _resolve_profile_for_manifest(
    manifest: ProjectManifest,
) -> tuple[GateConfig, ProfileSource, list[str], tuple[Path, ...]]:
    if manifest.profile is not None:
        cfg, src, unk = load_config_with_details(
            manifest.profile, require_profile=manifest.require_profile
        )
        return cfg, src, unk, (manifest.profile,)
    local_cfg = manifest.project_root / ".cncgate.toml"
    if local_cfg.exists() or local_cfg.is_symlink():
        cfg, src, unk = load_config_with_details(
            local_cfg, require_profile=manifest.require_profile
        )
        return cfg, "working_directory", unk, (local_cfg,)
    if manifest.require_profile:
        raise ProfileSourceError(
            "Explicit or project-root .cncgate.toml profile is required by manifest."
        )
    return GateConfig(), "builtin_example", [], ()


def _decision_exit_code(decision: str) -> int:
    if decision == GateDecision.PASS_SCOPE_ONLY.value:
        return 0
    if decision == GateDecision.ERROR.value:
        return 2
    return 1


def _render_review_summary(manifest_name: str, decision: BatchPolicyDecision) -> str:
    lines = [
        f"# CNC-Gate Batch Review Summary: {manifest_name}",
        "",
        f"- **Policy Version**: `{decision.policy_version}`",
        f"- **Overall Software Gate Decision**: `{decision.gate_decision}`",
        f"- **Total Cases**: `{decision.total_cases}`",
        f"- **Findings Present**: `{decision.findings_present}`",
        f"- **Coverage Gaps Present**: `{decision.coverage_gaps_present}`",
        f"- **Ambiguity Present**: `{decision.ambiguity_present}`",
        f"- **Execution Errors Present**: `{decision.execution_errors_present}`",
        "",
        (
            "> **Scope Note**: Static software linting within declared scope only. "
            "Does NOT certify physical machine safety, collision freedom, or controller execution."
        ),
        "",
        "| Case ID | Run Status | Coverage | Errors | Warnings | Gate Decision | Reasons |",
        "| :--- | :--- | :--- | :---: | :---: | :--- | :--- |",
    ]
    for case in decision.cases:
        reasons_text = "; ".join(case.reasons) if case.reasons else "None"
        lines.append(
            f"| `{case.case_id}` | `{case.run_status}` | `{case.coverage_status}` | "
            f"{case.error_count} | {case.warning_count} | `{case.gate_decision}` | {reasons_text} |"
        )
    return "\n".join(lines) + "\n"


def _redacted_case_id(index: int) -> str:
    return f"CASE-{index + 1:04d}"


def _build_redacted_index(decision: BatchPolicyDecision) -> dict[str, object]:
    """Whitelisted shareable batch index: zero filesystem paths, zero raw_line, zero sentinels."""
    return {
        "schema_version": 1,
        "redaction": {
            "mode": "batch_redacted_index",
            "shareable": True,
            "review_before_sharing": True,
        },
        "project_name": "CNC-Gate Batch",
        "policy_version": "redacted",
        "gate_decision": decision.gate_decision,
        "total_cases": decision.total_cases,
        "decision_counts": dict(decision.decision_counts),
        "findings_present": decision.findings_present,
        "coverage_gaps_present": decision.coverage_gaps_present,
        "ambiguity_present": decision.ambiguity_present,
        "execution_errors_present": decision.execution_errors_present,
        "cases": [
            {
                "case_id": _redacted_case_id(index),
                "run_status": c.run_status,
                "coverage_status": c.coverage_status,
                "error_count": c.error_count,
                "warning_count": c.warning_count,
                "gate_decision": c.gate_decision,
                "diff_summary": dict(c.diff_summary),
                "comparison_review_required": c.comparison_review_required,
                "comparison_coverage_gap": c.comparison_coverage_gap,
            }
            for index, c in enumerate(decision.cases)
        ],
        "human_review_record_template": dict(decision.human_review_record_template),
    }


def run_batch(
    manifest_path: Path,
    out_dir: Path,
    *,
    match_mode: str = "findings",
    require_provenance: bool = True,
    policy_path: Path | None = None,
    sarif_dir: Path | None = None,
    redacted: bool = False,
    html_out: Path | None = None,
) -> BatchRunResult:
    """Execute deterministic batch validation, optional baseline diffing, and policy gating."""
    if match_mode not in ("counts", "findings"):
        raise ValueError(f"Unsupported match_mode: {match_mode!r}")

    manifest = load_project_manifest(manifest_path)
    policy = load_policy(policy_path)

    protected: list[Path] = [manifest.manifest_path]
    if manifest.profile is not None:
        protected.append(manifest.profile)
    if policy_path is not None:
        protected.append(policy_path)
    for case in manifest.cases:
        protected.append(case.candidate)
        if case.baseline_report is not None:
            protected.append(case.baseline_report)

    resolved_out = _ensure_safe_out_dir(out_dir, protected)
    if redacted and sarif_dir is not None:
        raise ValueError("SARIF is a local artifact; do not combine --sarif-dir with --redacted.")
    if redacted and resolved_out.exists() and any(resolved_out.iterdir()):
        raise ValueError(
            "Use a new or empty output directory for --redacted to avoid stale private files."
        )
    reports_dir = resolved_out / "reports"
    diffs_dir = resolved_out / "diffs"
    resolved_sarif = _ensure_safe_out_dir(sarif_dir, protected) if sarif_dir is not None else None

    try:
        cfg, prof_source, unknown_keys, cfg_files = _resolve_profile_for_manifest(manifest)
        profile_error: str | None = None
    except (
        FileNotFoundError,
        OSError,
        UnicodeDecodeError,
        tomllib.TOMLDecodeError,
        ValueError,
    ) as exc:
        cfg = GateConfig()
        prof_source = "builtin_example"
        unknown_keys = []
        cfg_files = ()
        profile_error = str(exc)

    case_evals: list[CaseEvaluation] = []
    protected_tuple = tuple(protected)

    for index, case in enumerate(manifest.cases):
        output_id = _redacted_case_id(index) if redacted else case.case_id
        if profile_error is not None:
            case_evals.append(
                evaluate_case_policy(
                    case_id=case.case_id,
                    run_status=RunStatus.ABORTED_CONFIG_ERROR.value,
                    coverage_status=CoverageStatus.UNKNOWN.value,
                    error_count=0,
                    warning_count=0,
                    policy=policy,
                )
            )
            continue

        effective_dialect = case.dialect or manifest.dialect
        try:
            gcode_text = read_program_text(case.candidate)
        except InputBudgetExceeded:
            case_evals.append(
                evaluate_case_policy(
                    case_id=case.case_id,
                    run_status=RunStatus.BUDGET_EXHAUSTED.value,
                    coverage_status=CoverageStatus.UNKNOWN.value,
                    error_count=0,
                    warning_count=0,
                    policy=policy,
                )
            )
            continue
        except (FileNotFoundError, OSError, UnicodeDecodeError):
            case_evals.append(
                evaluate_case_policy(
                    case_id=case.case_id,
                    run_status=RunStatus.ABORTED_INPUT_ERROR.value,
                    coverage_status=CoverageStatus.UNKNOWN.value,
                    error_count=0,
                    warning_count=0,
                    policy=policy,
                )
            )
            continue

        report_v2 = analyze_gcode(
            gcode_text,
            dialect=effective_dialect,
            config=cfg,
            profile_source=prof_source,
            strict_source=manifest.require_profile,
            unknown_keys=unknown_keys,
        )
        report_path = reports_dir / f"{output_id}.json"
        report_text = format_v2_redacted_json(report_v2) if redacted else format_v2_json(report_v2)
        try:
            write_report(
                report_path,
                report_text,
                input_files=protected_tuple,
                config_files=cfg_files,
            )
            if resolved_sarif is not None:
                sarif_path = resolved_sarif / f"{case.case_id}.sarif"
                write_report(
                    sarif_path,
                    format_sarif(report_v2.result, target_file=case.candidate.name),
                    input_files=protected_tuple,
                    config_files=cfg_files,
                )
        except (ReportOutputConflict, OSError):
            case_evals.append(
                evaluate_case_policy(
                    case_id=case.case_id,
                    run_status=RunStatus.ABORTED_OUTPUT_ERROR.value,
                    coverage_status=report_v2.coverage.status.value,
                    error_count=report_v2.result.error_count,
                    warning_count=report_v2.result.warning_count,
                    policy=policy,
                )
            )
            continue

        diff_summary: dict[str, int] | None = None
        comparison_review_required = False
        comparison_coverage_gap = False
        run_status = report_v2.run_status.value
        if case.baseline_report is not None:
            diff_path = diffs_dir / f"{output_id}.json"
            try:
                # Compare the same full local evidence regardless of output projection.
                # A redacted candidate is not a valid strict comparison input.
                full_candidate = json.loads(format_v2_json(report_v2))
                if match_mode == "findings":
                    changeset = compare_findings_with_provenance(
                        case.baseline_report,
                        full_candidate,
                        require_provenance=require_provenance,
                    )
                    diff_summary = changeset.summary_counts
                    comparison_review_required = changeset.review_required
                    comparison_coverage_gap = changeset.coverage_note is not None
                    if redacted:
                        diff_text = json.dumps(
                            {
                                "match_mode": "findings",
                                "summary_counts": diff_summary,
                                "review_required": comparison_review_required,
                                "exit_code": changeset.exit_code,
                            },
                            indent=2,
                        )
                    else:
                        diff_text = format_finding_changes(changeset, "json")
                else:
                    changes, provenance_note, coverage_note = compare_counts_with_evidence(
                        case.baseline_report,
                        full_candidate,
                        require_provenance=require_provenance,
                    )
                    diff_summary = {
                        "new": sum(1 for c in changes if c.delta > 0),
                        "resolved": sum(1 for c in changes if c.delta < 0),
                    }
                    comparison_review_required = bool(provenance_note or coverage_note)
                    comparison_coverage_gap = coverage_note is not None
                    if redacted:
                        diff_text = json.dumps(
                            {
                                "match_mode": "counts",
                                "summary_counts": diff_summary,
                                "review_required": comparison_review_required,
                                "has_increases": any(c.delta > 0 for c in changes),
                            },
                            indent=2,
                        )
                    else:
                        diff_text = format_changes(changes, "json")
                write_report(
                    diff_path,
                    diff_text + "\n",
                    input_files=protected_tuple,
                    config_files=cfg_files,
                )
            except ReportError:
                run_status = RunStatus.ABORTED_INPUT_ERROR.value
                comparison_review_required = True
                comparison_coverage_gap = True
            except (ReportOutputConflict, OSError):
                run_status = RunStatus.ABORTED_OUTPUT_ERROR.value

        case_evals.append(
            evaluate_case_policy(
                case_id=case.case_id,
                run_status=run_status,
                coverage_status=report_v2.coverage.status.value,
                error_count=report_v2.result.error_count,
                warning_count=report_v2.result.warning_count,
                diff_summary=diff_summary,
                comparison_review_required=comparison_review_required,
                comparison_coverage_gap=comparison_coverage_gap,
                policy=policy,
            )
        )

    batch_decision = evaluate_batch_policy(case_evals, policy=policy)
    batch_index_path = resolved_out / "batch-index.json"
    redacted_index_path = resolved_out / "redacted-index.json"
    review_summary_path = resolved_out / "review-summary.md"

    batch_index_payload = {
        "schema_version": 1,
        "project_name": manifest.name,
        "match_mode": match_mode,
        "require_provenance": require_provenance,
        "redacted_reports": redacted,
        **batch_decision.to_dict(),
    }
    redacted_payload = _build_redacted_index(batch_decision)
    if redacted:
        batch_index_payload = {
            **redacted_payload,
            "match_mode": match_mode,
            "require_provenance": require_provenance,
            "redacted_reports": True,
        }
    summary_name = manifest.name
    summary_decision = batch_decision
    if redacted:
        summary_name = "CNC-Gate Batch"
        summary_decision = replace(
            batch_decision,
            policy_version="redacted",
            cases=[
                replace(
                    case,
                    case_id=_redacted_case_id(index),
                    # Gate decisions and counts are useful, not free-text evidence.
                    reasons=["See local evidence; review before sharing."],
                )
                for index, case in enumerate(batch_decision.cases)
            ],
        )
    write_report(
        batch_index_path,
        json.dumps(batch_index_payload, indent=2, ensure_ascii=False) + "\n",
        input_files=protected_tuple,
        config_files=cfg_files,
    )
    write_report(
        redacted_index_path,
        json.dumps(redacted_payload, indent=2, ensure_ascii=False) + "\n",
        input_files=protected_tuple,
        config_files=cfg_files,
    )
    write_report(
        review_summary_path,
        _render_review_summary(summary_name, summary_decision),
        input_files=protected_tuple,
        config_files=cfg_files,
    )
    if html_out is not None:
        html_source = redacted_payload if redacted else batch_index_payload
        write_report(
            html_out,
            render_batch_html(html_source),
            input_files=protected_tuple,
            config_files=cfg_files,
        )

    return BatchRunResult(
        manifest=manifest,
        decision=batch_decision,
        exit_code=_decision_exit_code(batch_decision.gate_decision),
        batch_index_path=batch_index_path,
        redacted_index_path=redacted_index_path,
        review_summary_path=review_summary_path,
    )
