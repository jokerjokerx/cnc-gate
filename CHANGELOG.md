# Changelog

## [Unreleased](https://github.com/jokerjokerx/cnc-gate/compare/v0.1.0...main)

### Added

- `cncgate compare baseline.json candidate.json` compares two saved `check` reports by severity and rule ID, without reading the G-code again. Use `--format json` for CI. Exit status: **0** if no group increased, **1** if any group increased (even if the total was unchanged), **2** if the reports could not be compared. Unchanged counts do not mean identical findings or establish machine safety. ([#2](https://github.com/jokerjokerx/cnc-gate/pull/2))

- New CLI JSON reports record the checker version, effective dialect, units and a fingerprint of the parsed profile. If two recorded contexts differ, `compare` exits **2** without emitting counts. Older reports without this block still work: the warning goes to stderr, not machine-readable stdout. The fingerprint does not identify the program or authenticate the report. ([#3](https://github.com/jokerjokerx/cnc-gate/pull/3))

### Fixed

- `cncgate check --out` refuses to write a report over the selected profile or the working directory’s reserved `.cncgate.toml` path, including aliases of an existing profile. Use a separate report path; normal output and the analysis rules are unchanged. ([#1](https://github.com/jokerjokerx/cnc-gate/pull/1))

**Verification:** The Python 3.12 suite passed 134 tests at [#3](https://github.com/jokerjokerx/cnc-gate/pull/3), including legacy and mismatched contexts. An installed CLI also compared two saved reports after their source was removed in [#2](https://github.com/jokerjokerx/cnc-gate/pull/2). These were offline checks, not controller tests.

## [0.1.0](https://github.com/jokerjokerx/cnc-gate/releases/tag/v0.1.0)

See the tagged release for the original wheel and source archive. They predate the changes above.
