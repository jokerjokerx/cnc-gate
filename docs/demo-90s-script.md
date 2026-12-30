# 90-second offline CLI demo

Run `python scripts/demo_90s.py` from the matching candidate source checkout. This is a runnable synthetic software demonstration, not a prerecorded video or an instruction to operate a CNC.

1. Static arc-extremum finding: verify the built-in synthetic arc case reports a configured travel-limit finding.
2. Equal count, different finding: use the current candidate's two intentionally distinct public synthetic fixtures with the same configured profile. Counts remain equal, while strict finding comparison reports one new and one resolved finding.
3. Duplicate block numbers: verify the diagnostic rule appears. In this supplied fixture the analysis runs to completion and coverage is FULL, yet the findings still make the gate fail.
4. Batch review: use the bundled versioned candidate baseline, compare full local evidence, and write redacted summaries into a temporary directory. The synthetic two-case batch intentionally reports FAIL_FINDINGS.

The demo exits zero only when its expected demonstration results are observed. This is not a machine-safety verdict. See the quickstart for explicit CLI commands and the privacy limitations of redacted output.
