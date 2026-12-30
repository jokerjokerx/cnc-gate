# 10-minute offline quickstart · 0.3.0rc1

> This is the local release candidate, not a new published GitHub release. CNC-Gate provides static G-code linting within the declared scope. The supplied examples are synthetic test fixtures; never send them to a machine.

## 1. Verify and install

From the delivered evidence directory containing `SHA256SUMS` and `artifacts/`:

```sh
sha256sum -c SHA256SUMS
python -m pip install --no-index --no-deps ./artifacts/cnc_gate-0.3.0rc1-py3-none-any.whl
cncgate --version
```

On Windows, use `Get-FileHash -Algorithm SHA256 -LiteralPath .\artifacts\cnc_gate-0.3.0rc1-py3-none-any.whl` and compare the digest to the matching line in `SHA256SUMS`. The CLI has no runtime dependencies; optional MCP needs its SDK. Run the remaining steps from the matching source checkout or extracted source package.

## 2. Check bundled synthetic samples

```sh
cncgate check examples/safe_part.nc --format json --report-version 2
cncgate check examples/unsafe_part.nc --format json --report-version 2 --counts-only
cncgate check examples/arc_overtravel.nc --dialect linuxcnc --format sarif
```

The first sample exits 0 and reports a completed, full-scope static pass. The other two intentionally contain findings and exit 1. A file that exceeds the raw input byte cap (2,000,000 bytes excluding a UTF-8 BOM) or cannot be read/decoded is rejected with exit 1 and stderr; no new report is emitted and a previous output is not overwritten. Exhaustion after successful file admission produces a nonpassing analysis result, including explicit `BUDGET_EXHAUSTED` in Report v2.

## 3. Run the candidate's comparison demo

```sh
python scripts/demo_90s.py
```

The demo uses only bundled synthetic input. The same-count change has one new and one resolved finding under the same candidate build/profile. The historical 0.2.1 JSON remains archived separately; do not edit version/hash fields to force comparability. Re-run both original inputs with the same current checker and profile for strict comparison. Plain historical counts comparison is only a count delta; even exit 0 cannot establish successful execution, complete coverage, or unchanged individual findings.

## 4. Batch and review a redacted result

Choose a new or empty output directory:

```sh
cncgate batch examples/v04-trial-project/project.toml --out-dir build/trial-out-rc1 --match findings --require-provenance --policy examples/v04-trial-project/policy.toml --redacted --html build/trial-out-rc1/review.html
```

The two synthetic cases intentionally yield an overall `FAIL_FINDINGS` (exit 1), with a clean case and a changed finding case. Open `build/trial-out-rc1/review.html`, `review-summary.md` and `redacted-index.json`. The redacted variant compares full local evidence in memory and writes aggregate summaries using per-run case numbers; it excludes original raw lines, local path labels and configuration fingerprints. Do not combine `--redacted` with SARIF output. Aggregates are not anonymous; review the exact files before sharing.

## 5. Interpret independent evidence

Run status, finding counts, analysis coverage, and policy decision are separate. `PARTIAL`, unknown or inconsistent coverage, missing comparison evidence and aborted/budget failures cannot be promoted to `PASS_SCOPE_ONLY` by relaxed policy. A pass indicates only the declared software gate scope, never physical machine safety, controller equivalence or collision clearance.
