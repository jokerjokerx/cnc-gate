# ADR-01: v0.2.1 Compatibility Baseline & Release Pinning

- **Status**: Accepted
- **Date**: 2026-12-30
- **Owner**: `arch-release`
- **Scope**: Freeze the `v0.2.1` CLI, exit code, report, and provenance contracts as the backward-compatibility baseline for `v0.3.x`.

## 1. Context

CNC-Gate `v0.2.1` is the current production release on GitHub (`jokerjokerx/cnc-gate`). Before introducing v0.3 capabilities (explicit coverage/gate semantics in CG-303 and opt-in Report v2 in CG-304), we must pin the exact release artifacts, source commits, and observable CLI/report contracts so that no v0.3 change silently breaks existing CI pipelines, offline report comparisons, or zero-dependency wheel installations.

## 2. Pinned Baseline Identities

| Artifact / Ref | Identifier / SHA |
| :--- | :--- |
| `v0.2.1` Git Tag | `60f523c51ca004168b0ea9fd87a5dc4b8452692b` |
| `main` Branch HEAD (at branch-off) | `ae27e69875c865a8f9006dd68b94f839999b5499` |
| `cnc_gate-0.2.1-py3-none-any.whl` (SHA-256) | `70dc1f8a35ae93a120bd82d1b849c5780a612900ee94f26036e6d69e64ff92b6` |
| `cnc_gate-0.2.1.tar.gz` (SHA-256) | `0a598b55f1f7e7a24983f25de19bb84a263048c5b2bd627fe74908bf0d589dca` |
| Frozen Baseline Snapshots | `tests/fixtures/baseline_v021/` (verified by `tests/fixtures/baseline_v021/SHA256SUMS`) |

## 3. Frozen Contracts

### 3.1 Packaging & Runtime Dependencies
- Core CLI (`cncgate`) MUST remain zero-runtime-dependency (`dependencies = []` in `pyproject.toml`), installable offline via `pip install --no-index --no-deps cnc_gate-*.whl` on Python `>=3.11`.
- Optional extras (`mcp`, `dev`) remain isolated.

### 3.2 CLI Subcommands & Flags
- `cncgate --version` -> prints `cncgate <__version__>`, exit `0`.
- `cncgate check <file> [--dialect ...] [--config ...] [--format text|json|sarif] [--counts-only] [--out ...]`
  - `--counts-only` requires `--format json` (otherwise parser error exit `2`).
- `cncgate profile [--config ...] [--dialect ...] [--format text|json]`
- `cncgate compare <baseline> <candidate> [--format text|json] [--out ...] [--increases-only] [--require-provenance]`

### 3.3 Exit Codes
- `check`:
  - `0`: zero errors and zero warnings.
  - `1`: one or more `ERROR` diagnostics, or input/config/output failure (missing file, unreadable/invalid config, output conflict, write error).
  - `2`: zero `ERROR` diagnostics and one or more `WARNING` diagnostics.
- `profile`:
  - `0`: valid profile previewed (`explicit`, `working_directory`, or `builtin_example`).
  - `2`: missing/unreadable/invalid config (including dangling `.cncgate.toml` symlink).
- `compare`:
  - `0`: no severity/rule count increased.
  - `1`: at least one severity/rule count increased (even if total error count is unchanged).
  - `2`: invalid JSON, duplicate JSON object keys, missing/mismatched provenance (`--require-provenance` or differing `checker_version`/`dialect`/`units`/`config_sha256`), or output-path conflict.

### 3.4 Report & Provenance Schema 1
- Default `check --format json` continues to emit the v1 structure (`summary`, `diagnostics`, `provenance`) without breaking field names or types.
- `provenance` schema `1` fields: `schema` (`1`), `checker_version`, `dialect`, `units` (`mm` | `inch`), `config_sha256` (64-char lowercase hex SHA-256 of canonicalized `GateConfig` with effective `dialect`).
- `check --format json --counts-only` omits `raw_line`, coordinates, and paths, retaining `summary` (`errors`, `warnings`, `exit_code`), sorted `diagnostics` (`severity`, `rule_id`), and `provenance`.
- `check --format sarif` emits SARIF `2.1.0`.

## 4. Verification & Enforcement

- Frozen outputs from the official `v0.2.1` wheel are stored in `tests/fixtures/baseline_v021/`:
  - `profile.json`
  - `check_safe_part.json`
  - `check_unsafe_part_counts.json`
  - `check_arc_overtravel_linuxcnc.sarif`
- `tests/test_v021_baseline_compat.py` enforces checksum integrity, exact snapshot parity, CLI flags, exit codes, and provenance schema 1 on every test run.

## 5. Rollback Procedure

If a v0.3 change violates any frozen `v0.2.1` contract:
1. Revert the offending commit(s) on the integration branch or reset to `main` (`ae27e69875c865a8f9006dd68b94f839999b5499`).
2. For emergency distribution rollback, re-install the pinned `v0.2.1` wheel verified against `SHA256SUMS`:
   ```bash
   python -m pip install --no-index --no-deps --force-reinstall cnc_gate-0.2.1-py3-none-any.whl
   ```
3. Re-run `.github/scripts/smoke_wheel.py` and `pytest tests/test_v021_baseline_compat.py` to confirm baseline restoration.
