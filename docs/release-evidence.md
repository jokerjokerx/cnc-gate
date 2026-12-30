# Release candidate evidence — build, execute, verify

The repository's `release-evidence/manifest.json` is a **pending** record for 0.3.0rc1 until integrated verification is run. The older manifest is preserved byte for byte in `release-evidence/manifest.v1.historical.json`. Do not modify older report output to make its version or checksum match a new candidate.

At the pinned public commit `725e8831e29cb52796f165487e00446089553c2e`, 18 of 20 recorded file hashes matched; `QA/execution-matrix.json` and `DX/performance.csv` did not. Both existing versions of those digest values remain recorded in the new pending manifest. The old release evidence also names differently hashed wheels from distinct historical builds using the released 0.2.1 version. Those records remain historical; none is evidence that the final candidate wheel was built, installed or passed. A fresh digest of a historical file is not a re-execution.

The [historical raw-record index](../release-evidence/HISTORICAL-RECORDS.md) retains relative names and exact old Git-blob digests only. Historical raw QA/DX/MCP logs are excluded from both this candidate checkout and its distribution because some contain workstation-identifying paths. The fixed old commit is unchanged; no removal of public history is implied. New actual evidence is generated outside the checkout and delivered separately.

## Local procedure

In a throwaway candidate checkout, first integrate all patches and commit the source. Keep the output directory outside the checkout, and use a new path for each run. Prepare an interpreter with the project's declared build/dev/MCP dependencies (including `build`, `wheel`, `setuptools`, `pytest`, `ruff` and `mcp`) from a trusted source. The evidence script performs no dependency downloads or uploads; it is deliberately separate from publishing a GitHub release.

```sh
python scripts/release_evidence.py build --out ../cnc-gate-rc1-evidence
python scripts/release_evidence.py verify --out ../cnc-gate-rc1-evidence
```

The build command refuses an existing output directory, a dirty checkout, a different package/version declaration or an uncommitted source edit. It exports the exact committed source to a fresh temporary directory, executes lint, format, pytest, builds both wheel and sdist with the preinstalled build dependencies (`--no-isolation`), then installs the wheel with pip `--no-index --no-deps` in a new venv. It checks the real installed console entry point outside that checkout, including `--version`, no runtime dependency metadata, and the existing inert-fixture CLI smoke. The manifest records the source commit/tree, candidate version, execution environment, observed exit codes, logs, artifact hashes/sizes and skipped/not-executed checks. Tool failures after output creation terminate the run with nonzero exit and a failure manifest, provided evidence can still be written; a previous result is never overwritten.

The verify command rechecks the intact bundle against the same clean source commit, including required artifact metadata, result status and exact hashes/sizes of the available records. It rejects failed or incomplete builds, missing/extra evidence files, unsafe traversal/aliases, stale or wrong version, and source mismatches. The manifest itself is hashed in the output `SHA256SUMS`. Keep that digest separately with the handoff. These are integrity checks, not signatures; a malicious party who can replace the bundle and the expected digest can forge a receipt.

- `EXECUTED_LOCAL_CHECKS_PASSED` means only the enumerated local checks actually passed. The verifier does not re-execute any tests.
- A failed or skipped check must remain visible. Platform-specific or external environments (including real machine/controller validation) not run here remain unverified.
- Review logs and artifacts for residual identifying information before sharing. The checks are synthetic static software tests, not machine safety, physical simulation, tooling approval or release authorization.

The source-commit timestamp is passed as SOURCE_DATE_EPOCH for build systems that support it; no claim of identical bytes across toolchain versions or platforms is made. If a different source or rebuilt artifact needs a later externally distributed candidate, assign a new prerelease version (e.g. rc2) rather than silently replacing an already distributed version.

An independent reviewer must examine the bundle and decide acceptance separately. The build script never emits an independent sign-off, tag, push, published release, or a fabricated pass for historical output. Do not commit the generated evidence back into the source being attested: changing that commit invalidates the source reference. Deliver the final candidate and its exact evidence directory instead.

Cross-version archived report comparison remains intentionally strict: preserve the frozen 0.2.1 fixtures and regenerate both reports using the same new checker/profile. Any candidate compatibility test normalizes only the declared version field after asserting old and new versions.
