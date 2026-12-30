# 90-Second Live CLI Demo Script (`scripts/demo_90s.py`)

> Note: This document describes the runnable offline script `scripts/demo_90s.py`. No pre-recorded video file is bundled.

## Run Command

```bash
python scripts/demo_90s.py
```

## 4 Acts (Synthetic Fixtures Only)

1. **0–15s | Single-Program Arc Overtravel (`examples/arc_overtravel.nc`)**:
   - Runs `cncgate check` with `--dialect linuxcnc --format json --report-version 2` -> catches `ERR_SOFT_LIMIT_EXCEEDED` on arc extremum (`X=410.0`).
2. **15–40s | Counts vs. Finding-Level Diff (`T02_compare_baseline.json` vs `T02_compare_candidate.json`)**:
   - Shows `--match counts` returning `0` changes when error counts are equal, while `--match findings` catches `new=1, resolved=1` (`exit_code=1`).
3. **40–70s | Duplicate Ambiguous Block Numbers (`T04_duplicate_ambiguous_blocks.nc`)**:
   - Shows `ERR_DUPLICATE_BLOCK_NUMBER` emitted on repeated `N10` blocks (`run_status=PARTIAL`, `coverage.status=DEGRADED_POST_ERROR`).
4. **70–90s | Bounded Batch & Redacted Index (`examples/v04-trial-project/project.toml`)**:
   - Runs `run_batch(...)` into a temporary directory, printing `gate_decision=FAIL_FINDINGS`, case decisions, and the non-machining disclaimer.
