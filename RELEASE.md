## CNC-Gate v0.2.0

Compare saved offline G-code reports in CI and preview the profile before checking anything.

- `cncgate profile` shows the effective dialect, units, rule switches and configuration source without a G-code file.
- `cncgate compare before.json after.json` shows changes in diagnostic counts per severity and rule. Use `--require-provenance` to require matching recorded checker settings and reject contradictory recorded statuses.
- `check --out` protects the input and configuration from accidental replacement and accepts UTF-8 files with a leading byte-order mark.

**Compatibility:** Python 3.11+; no third-party runtime dependencies for the CLI. Saved v0.1.0 reports still compare by default, with a note on stderr about missing provenance. For strict comparisons, regenerate both reports using the same checker version and configuration. `check` exit-code meanings are unchanged.

Download the wheel for installation or the source archive for examples and tests. Verify the archive against `SHA256SUMS` before installing. [Full changelog](https://github.com/jokerjokerx/cnc-gate/blob/v0.2.0/CHANGELOG.md) · [简体中文](https://github.com/jokerjokerx/cnc-gate/blob/v0.2.0/README.zh-CN.md)

This is an offline static checker, not a machine-safety certification. Never run the example files on equipment.
