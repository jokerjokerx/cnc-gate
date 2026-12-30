# CNC-Gate Pilot Trial Protocol (CG-502 / CG-504 Harness)

> **Policy**: No external human trial data is fabricated or pre-filled in this repository. Use `examples/v05-trial-kit/scoring-template.csv` to record real pilot observations and score them with `scripts/score_trial.py`.

## 1. Purpose

Evaluate whether CNC-Gate's finding-level diff (`--match findings`), coverage/unknown reporting (`Report v2`), and bounded batch review aid reduce CAM/post-processor review misses without introducing false confidence.

## 2. Four Synthetic Evaluation Groups (`examples/v05-trial-kit/`)

1. **`group1_formatting/`**: Blank lines, comments, and `N`-block renumbering shifts (expected: `unchanged`, zero false positives).
2. **`group2_swapped/`**: Equal error/warning totals with swapped axes/lines (expected: caught by `--match findings`, missed by counts-only).
3. **`group3_broken_preconditions/`**: Unparsed tokens, missing work offsets, or post-error degraded coverage (`DEGRADED_POST_ERROR` / `REVIEW_REQUIRED`).
4. **`group4_local_template/`**: Local project template with `.cncgate.toml` + `policy.toml` + `project.toml`.

## 3. Scoring & 30/60/90-Day Stop-Loss Gates

Run the scorer on a populated CSV:

```bash
python scripts/score_trial.py --input examples/v05-trial-kit/scoring-template.csv
```

- When no real human rows are present (`N == 0`), the scorer explicitly reports `gate_status: INSUFFICIENT_DATA`.
- Stop-loss thresholds (evaluated only when `N >= 10` per group):
  - **Hit rate** (`hits / (hits + misses)`) >= `0.90`
  - **False positive rate** (`false_positives / total_cases`) <= `0.10`
  - **Unflagged unknown/ambiguity misses** == `0`
