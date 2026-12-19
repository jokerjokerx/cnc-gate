# Changelog

## [Unreleased](https://github.com/jokerjokerx/cnc-gate/compare/v0.1.0...main)

These are source-branch changes, not features of the published v0.1.0 wheel.

### Added

- `cncgate compare baseline.json candidate.json` compares two saved `check` reports by severity and rule ID, without reading the G-code again. Use `--format json` for CI. Exit status: **0** if no group increased, **1** if any group increased (even if the total was unchanged), **2** if the reports could not be compared. Unchanged counts do not mean identical findings or establish machine safety. ([#2](https://github.com/jokerjokerx/cnc-gate/pull/2))

- New CLI JSON reports record the checker version, effective dialect, units and a fingerprint of the parsed profile. If two recorded contexts differ, `compare` exits **2** without emitting counts. By default, older reports without this block still work: the warning goes to stderr, not machine-readable stdout. The fingerprint does not identify the program or authenticate the report. ([#3](https://github.com/jokerjokerx/cnc-gate/pull/3))

- `cncgate profile` previews the effective dialect, units, rule switches and fingerprint without a G-code file. It distinguishes explicit, current-directory and built-in example profiles without listing file paths or raw machine settings. ([#7](https://github.com/jokerjokerx/cnc-gate/pull/7))
- For CI, `compare --require-provenance` requires metadata on both reports. Missing metadata exits **2** with empty stdout; matching metadata preserves count-based exit codes **0/1**. Strict mode also rejects a contradictory recorded check exit code, if present. ([#8](https://github.com/jokerjokerx/cnc-gate/pull/8))

### Fixed

- Static CLI inputs saved as UTF-8 with an initial byte-order mark no longer acquire an extra unparsed-token diagnostic on line one. Invalid UTF-8 still fails to decode.
- `cncgate check --out` refuses to write a report over the selected profile or the working directory’s reserved `.cncgate.toml` path, including aliases of an existing profile. Use a separate report path; normal output and the analysis rules are unchanged. ([#1](https://github.com/jokerjokerx/cnc-gate/pull/1))

- A clean text report now says “No diagnostics from the configured static checks.” JSON, SARIF and exit codes are unchanged. The English and Chinese quickstarts generate both example reports before comparing them and explain that `check` exit **1** can also mean an input/config/output failure. ([#9](https://github.com/jokerjokerx/cnc-gate/pull/9))

**Verification:** At [700e9a6](https://github.com/jokerjokerx/cnc-gate/commit/700e9a61e1dfdabb2e8558aef9b4b5b203f1c2f5), the [Linux Python 3.11–3.14 matrix](https://github.com/jokerjokerx/cnc-gate/actions/runs/50444260767) passed (152 tests on Python 3.12). The [Windows Python 3.12 smoke job](https://github.com/jokerjokerx/cnc-gate/actions/runs/50444260651) installed the wheel outside the source tree and exercised `profile`, `check` and `compare` using inert input and paths with spaces and Chinese characters ([#5](https://github.com/jokerjokerx/cnc-gate/pull/5)). These are offline software checks, not controller tests.

## [0.1.0](https://github.com/jokerjokerx/cnc-gate/releases/tag/v0.1.0)

See the tagged release for the original wheel and source archive. They predate the changes above.
