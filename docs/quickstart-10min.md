# 10-Minute Offline Quickstart (CNC-Gate)

> **Scope Notice**: CNC-Gate is a static G-code software linter within its declared capability scope (`docs/capability-matrix.md`). It does **not** perform physical collision simulation or certify machine safety.

## 1. Verify & Install Offline (Zero Runtime Dependencies)

```bash
sha256sum -c SHA256SUMS
python -m pip install --no-index --no-deps ./cnc_gate-0.2.1-py3-none-any.whl
cncgate --version
```

## 2. Check Single Programs

```bash
cncgate check examples/safe_part.nc --format json --report-version 2
cncgate check examples/unsafe_part.nc --format json --report-version 2 --counts-only
cncgate check examples/arc_overtravel.nc --dialect linuxcnc --format sarif
```

- `safe_part.nc` -> exit `0` (`run_status=COMPLETED`, `coverage.status=FULL`, `gate_decision=PASS_SCOPE_ONLY`)
- `unsafe_part.nc` -> exit `1` (`gate_decision=FAIL_FINDINGS`)
- `arc_overtravel.nc` -> exit `1` (SARIF v2.1.0 output)

## 3. Compare Reports (Counts vs. Finding-Level Anchors)

```bash
# Require matching provenance (checker_version, dialect, units, config_sha256):
cncgate compare baseline.json candidate.json --require-provenance --format json

# Catch swapped findings even when error counts are equal (T02):
cncgate compare tests/fixtures/golden/T02_compare_baseline.json tests/fixtures/golden/T02_compare_candidate.json --match findings --format json
```

## 4. Run Bounded Batch Validation & Redacted Summary

```bash
cncgate batch examples/v04-trial-project/project.toml --out-dir build/trial-out --redacted --html
```

Inspect `build/trial-out/review-summary.md`, `build/trial-out/redacted-index.json`, and `build/trial-out/review.html`.

## 5. Interpreting the 4 Independent Axes

1. **Run Status**: `COMPLETED` vs `PARTIAL` vs `ABORTED_*` / `BUDGET_EXHAUSTED` (execution/config/budget failure).
2. **Findings**: `errors`, `warnings`, and `diff_summary` (`new`, `modified`, `ambiguous`, `resolved`).
3. **Coverage & Scope**: `FULL` vs `PARTIAL_UNSUPPORTED` vs `DEGRADED_POST_ERROR` vs `UNKNOWN`.
4. **Software Gate Decision**: `PASS_SCOPE_ONLY` | `REVIEW_REQUIRED` | `FAIL_FINDINGS` | `ERROR`.
