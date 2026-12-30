# CI Batch Policy Gating Guide (`cncgate.policy`)

CNC-Gate's batch policy layer (`cncgate/policy.py`) evaluates static analysis and comparison evidence **strictly read-only** to produce deterministic CI gate decisions without modifying findings or coverage.

## 1. Worst-Case Fold Semantics

Batch decisions never average away failures or warnings. Across all evaluated cases, `evaluate_batch_policy()` folds `GateDecision` using strict worst-case precedence:

`ERROR` > `FAIL_FINDINGS` > `REVIEW_REQUIRED` > `PASS_SCOPE_ONLY`

An empty batch defaults to `REVIEW_REQUIRED` rather than silently passing.

## 2. Policy Configuration (`[policy]` TOML)

```toml
[policy]
policy_version = "v0.4-default"
fail_on_errors = true
fail_on_new_findings = true
fail_on_modified_findings = true
fail_on_ambiguous = true
require_full_coverage = true
allow_warnings = false
```

Unknown keys or non-boolean switch values are rejected with `ValueError` via `load_policy()`.

## 3. Provenance, Freshness, and Redaction

- Always require matching `provenance` (`checker_version`, `dialect`, `units`, `config_sha256`) and `--require-profile` in CI so reports cannot silently fall back to `builtin_example`.
- Before uploading or sharing CI artifacts externally, generate redacted summaries with `--format json --report-version 2 --counts-only` (which strips `raw_line`, local paths, `envelope`, and `unknown_keys`).

## 4. Software Review vs. Physical Machining

`BatchPolicyDecision.human_review_record_template` explicitly sets `"physical_machine_approval": false`. A `PASS_SCOPE_ONLY` software gate means no diagnostics were emitted within CNC-Gate's declared static scope; it **never** replaces machine dry-runs, fixture verification, or controller prove-out.
