# ADR-02: Execution Status, Coverage Semantics, and Effective Profile (CG-303 Design)

- **Status**: Accepted (Implemented in CG-303)
- **Date**: 2026-12-30
- **Owner**: `arch-release`
- **Target Milestone**: `V0.3` (CG-303)

## 1. Context & Problem Statement

In `v0.2.1`, `ValidationResult` collapses execution outcomes, static analysis coverage, and gating decisions into `error_count`, `warning_count`, and `exit_code`. Specifically:
1. **Conflated exit code `1`**: `check` returns `1` both when G-code has rule errors and when the input file is missing or config is invalid.
2. **Post-error silent state assumptions**: When `_check_syntax_and_semantics()` emits an `ERROR` (e.g., `ERR_UNPARSED_TOKEN` or ambiguous block), `validate_gcode()` skips mutating `ModalState`, leaving subsequent blocks evaluated against pre-error state without marking downstream coordinates/estimates as degraded or unknown.
3. **Implicit profile fallback**: While `load_config_with_source()` tracks `ProfileSource` (`explicit`, `working_directory`, `builtin_example`), `check` does not surface `EffectiveProfile` metadata or support strict profile enforcement (e.g. requiring an explicit or repo-local profile in CI).

## 2. Proposed Domain Model (CG-303)

### 2.1 `RunStatus`
Represents whether the checker completed static analysis of the program:
- `COMPLETED`: File read, config loaded, all lines parsed and evaluated.
- `PARTIAL`: Analysis ran, but one or more blocks could not be modeled cleanly (e.g. parse/syntax errors, unsupported G-codes).
- `ABORTED_INPUT_ERROR`: Input file missing, unreadable, or invalid UTF-8.
- `ABORTED_CONFIG_ERROR`: Config file missing, unreadable, invalid TOML, or validation error.
- `ABORTED_OUTPUT_ERROR`: Report write failed or output path conflicted with input/config.

### 2.2 `CoverageStatus`
Represents what fraction of the program's motion and modal state was statically modeled:
- `FULL`: All blocks parsed and all active G-codes within supported static model scope.
- `PARTIAL_UNSUPPORTED`: Program contains unsupported G-codes (e.g. `G10`, `G43`, `G52`, `G54.1`, `G82..G89`, `G93`, `G95`) or unmodeled controller features; affected modal/motion effects are not verified.
- `DEGRADED_POST_ERROR`: One or more syntax/semantic errors occurred; subsequent state transitions, envelope bounds, and cut-time estimates are **estimates / unknown** after the first unmodeled block.

### 2.3 `GateDecision`
Separates policy decision from raw counts:
- `PASS_SCOPE_ONLY`: `RunStatus` not aborted/exhausted, `CoverageStatus == FULL`, `errors == 0`, `warnings == 0`.
- `REVIEW_REQUIRED`: `RunStatus` not aborted/exhausted, `errors == 0`, and either `CoverageStatus != FULL` or `warnings > 0`.
- `FAIL_FINDINGS`: `RunStatus` not aborted/exhausted and `errors > 0`.
- `ERROR`: `RunStatus` is `ABORTED_INPUT_ERROR`, `ABORTED_CONFIG_ERROR`, `ABORTED_OUTPUT_ERROR`, or `BUDGET_EXHAUSTED`.

### 2.4 `EffectiveProfile`
Captures the resolved configuration provenance without leaking local filesystem paths:
- `source`: `"explicit" | "working_directory" | "builtin_example"`
- `strict_source`: `bool` (opt-in flag e.g. `--require-profile` to reject `builtin_example` fallback in CI)
- `dialect`: effective dialect (`fanuc | siemens840d | haas | linuxcnc | grbl`)
- `units`: `"mm" | "inch"`
- `config_sha256`: 64-char hex SHA-256 of canonicalized `GateConfig`

## 3. Post-Error Unknown / Estimate Propagation

When a block fails syntax/semantic validation at line $L$:
1. Mark `coverage.status = DEGRADED_POST_ERROR` and record `first_unmodeled_line = L`.
2. Track `modeled_lines` vs `total_lines` and `unmodeled_blocks` count.
3. Mark `envelope` and `estimated_cut_time_min` with an explicit confidence/validity flag (`is_estimate: true` when `coverage.status != FULL`), rather than presenting post-error bounds as exact.
4. Preserve v0.2.1 `ValidationResult.exit_code` (`0` / `1` / `2`) for v1 callers.

## 4. Strict Profile Source Policy

- Default behavior remains identical to `v0.2.1` (`explicit` > `working_directory` > `builtin_example`).
- Opt-in `--require-profile` (or strict config mode in v0.3+): if `source == "builtin_example"`, fail before analysis with `ABORTED_CONFIG_ERROR` (exit `1` on `check`, exit `2` on `profile`).

## 5. Compatibility & Non-Goals

- **No v0.2.1 breakage**: Default CLI flags, exit codes (`0/1/2`), and v1 JSON report keys remain unchanged. New fields are exposed via Report v2 (see `ADR-03-report-v2-evidence.md`).
- **Non-goal**: Physical machine collision detection or controller-specific macro/subprogram execution remains out of scope for static analysis.
