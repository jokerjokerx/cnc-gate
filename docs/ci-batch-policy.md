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

Unknown keys or non-boolean switch values are rejected with `ValueError` via `load_policy()`. Even with a relaxed policy, incomplete execution, non-FULL coverage, invalid/inconsistent evidence, missing comparison evidence, negative or malformed counts and known errors/new/modified/ambiguous findings cannot be promoted to PASS_SCOPE_ONLY. Explicitly allowed warnings are the exception for a completed full-scope run.

## 3. Provenance, Freshness, and Redaction

- Require full local v2 reports with matching checker, profile, capability/ruleset and package-source identity; each accepted input has its own digest. Use manifest `require_profile=true` and CLI `--require-provenance` for CI. Historical v1 count comparisons alone do not establish execution or coverage.
- Generate shareable aggregate summaries with `--format json --report-version 2 --counts-only`. V2 redacted summaries omit private fingerprints and cannot serve as strict comparison inputs. Batch `--redacted` compares full local evidence in memory, writes only redacted projections and uses a new/empty output directory. Do not combine it with SARIF. Inspect output before sharing.

## 4. Software Review vs. Physical Machining

`BatchPolicyDecision.human_review_record_template` explicitly sets `"physical_machine_approval": false`. A `PASS_SCOPE_ONLY` software gate means the configured review policy accepted the completed, supported static scope (explicitly allowed warnings may remain); it **never** replaces machine dry-runs, fixture verification, or controller prove-out.
