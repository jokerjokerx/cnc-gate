# ADR-03: Report v2 Schema, Redaction Whitelist, and Evidence Bundle (CG-304 Design)

- **Status**: Accepted (Implemented in CG-304)
- **Date**: 2026-12-30
- **Owner**: `arch-release`
- **Target Milestone**: `V0.3` (CG-304)

## 1. Context

`v0.2.1` JSON reports (`schema` implicit v1, `provenance.schema == 1`) are frozen by `ADR-01` for backward compatibility. However, v1 reports cannot express `RunStatus`, `CoverageStatus`, `GateDecision`, `EffectiveProfile`, or structured redaction guarantees without risking breakage in downstream v1 consumers.

## 2. Opt-In Report v2 (`--report-version 2`)

- **Default**: `--report-version 1` (implicit, emits exact `v0.2.1` JSON structure).
- **Opt-In**: `cncgate check <file> --format json --report-version 2` emits `RunReportV2`.
- **v1/v2 Coexistence**:
  - `cncgate compare` continues to accept v1 reports unchanged.
  - `compare` comparing a v1 report against a v2 report MUST exit `2` (schema/version mismatch) rather than silently dropping v2 fields.
  - Comparing two v2 reports checks `provenance` equality AND compares finding-level identities `(severity, rule_id, line_bucket/context)` or rule counts as specified.

## 3. `RunReportV2` Structure (Conceptual Schema)

```json
{
  "report_schema": 2,
  "run_status": "COMPLETED | PARTIAL | ABORTED_INPUT_ERROR | ABORTED_CONFIG_ERROR | ABORTED_OUTPUT_ERROR | BUDGET_EXHAUSTED",
  "gate_decision": "PASS_SCOPE_ONLY | FAIL_FINDINGS | REVIEW_REQUIRED | ERROR",
  "coverage": {
    "status": "FULL | PARTIAL_UNSUPPORTED | DEGRADED_POST_ERROR",
    "total_lines": 21,
    "modeled_lines": 21,
    "unmodeled_blocks": 0,
    "first_unmodeled_line": null,
    "envelope_is_estimate": false
  },
  "effective_profile": {
    "source": "builtin_example | working_directory | explicit",
    "strict_source": false,
    "dialect": "fanuc",
    "units": "mm",
    "config_sha256": "<64-hex>"
  },
  "summary": {
    "errors": 0,
    "warnings": 0,
    "exit_code": 0,
    "tools_used": [1],
    "estimated_cut_time_min": 0.243,
    "envelope": { "min": {}, "max": {} }
  },
  "diagnostics": [],
  "provenance": {
    "schema": 1,
    "checker_version": "0.3.0",
    "dialect": "fanuc",
    "units": "mm",
    "config_sha256": "<64-hex>"
  }
}
```

## 4. Redaction Whitelist (`--counts-only` / Safe Sharing)

To prevent accidental leakage of customer G-code, proprietary tool tables, or local filesystem paths (e.g., `C:\FICTIONAL_SECRET_PATH\part.nc`, customer comments):
- **Allowed in redacted (`--counts-only`) v2 output**:
  - `report_schema`, `run_status`, `gate_decision`
  - `coverage` (`status`, `total_lines`, `modeled_lines`, `unmodeled_blocks`, `first_unmodeled_line`, `envelope_is_estimate`)
  - `effective_profile` (`source`, `strict_source`, `dialect`, `units`, `config_sha256`)
  - `summary` (`errors`, `warnings`, `exit_code` — omitting `envelope` and `tools_used` when redacted)
  - `diagnostics`: list of `{ "severity": ..., "rule_id": ... }` only (no `raw_line`, no `message` if it embeds user tokens, no `modal_snapshot`, no file path)
  - `provenance`: schema 1 block
- **Explicitly Excluded from all `--counts-only` & `provenance` outputs**:
  - Source file paths, config file paths, working directory paths
  - Raw G-code lines (`raw_line`) and comments
  - Customer/workpiece identifiers and custom tool radii tables

## 5. Rollout & Verification

- Implement `RunReportV2` behind `--report-version 2` in CG-304 without altering default `--format json` output.
- Add golden tests verifying:
  1. Default `check --format json` remains byte/struct-compatible with `v0.2.1` (`tests/test_v021_baseline_compat.py`).
  2. `--report-version 2 --counts-only` passes synthetic secret-sentinel redaction checks (zero leakage of `FICTIONAL-CUSTOMER-*` or local paths).
