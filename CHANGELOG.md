# Changelog

## [Unreleased](https://github.com/jokerjokerx/cnc-gate/compare/v0.2.1...main)

## [0.2.1](https://github.com/jokerjokerx/cnc-gate/releases/tag/v0.2.1)

**Upgrading report comparisons:** keep archived pairs. Reports with two different recorded checker versions (such as 0.2.0 and 0.2.1) return exit **2** in either mode. For a new comparison, regenerate both reports with 0.2.1 and matching settings; do not edit their provenance.

### Added

- `compare --out PATH` publishes a complete UTF-8 comparison without shell redirection. Both input reports are protected from output aliases; failed comparisons or writes leave any previous artifact intact.

- `compare --increases-only` omits decreases from text and JSON comparisons for CI review. It retains both newly present and already present severity/rule pairs when their counts rise; exit codes and report validation are unchanged.

- `check --format json --counts-only` exports minimal diagnostic counts and provenance for sharing or comparison without source lines, paths, or modeled coordinates. Full JSON and SARIF are unchanged.

### Fixed

- `compare` now reads saved JSON reports encoded as BOM-marked UTF-16 LE/BE as well as UTF-8. Report output and program input encodings are unchanged.

- Write file reports before replacing the selected destination, so an incomplete write cannot truncate a previous report. Input and configuration aliases remain protected.

- A broken link at the working-directory configuration path now fails explicitly instead of silently using the built-in example profile.
- Redirecting stdout to a legacy encoding no longer crashes on a report containing Unicode. JSON and SARIF retain exact values using JSON escapes; file output remains UTF-8.
- Refuse to compare archived JSON with duplicate object keys, instead of silently accepting only one of the repeated values. Valid legacy reports remain readable.

### Documentation

- Add a two-archive reviewer walkthrough using synthetic counts-only reports, with one newly present rule and one existing rule increase despite equal error totals.

## [0.2.0](https://github.com/jokerjokerx/cnc-gate/releases/tag/v0.2.0)

For archived reports from v0.1.0, the default comparison still works, with an unknown-provenance
notice on stderr. To require provenance, regenerate both reports with the same CNC-Gate version
and profile; the comparison rejects mismatched recorded settings.

### Added

- `cncgate compare baseline.json candidate.json` compares two saved `check` reports by severity and rule ID, without reading the G-code again. Use `--format json` for CI. Exit status: **0** if no group increased, **1** if any group increased (even if the total was unchanged), **2** if the reports could not be compared. Unchanged counts do not mean identical findings or establish machine safety. ([#2](https://github.com/jokerjokerx/cnc-gate/pull/2))

- New CLI JSON reports record the checker version, effective dialect, units and a fingerprint of the parsed profile. If two recorded contexts differ, `compare` exits **2** without emitting counts. By default, older reports without this block still work: the warning goes to stderr, not machine-readable stdout. The fingerprint does not identify the program or authenticate the report. ([#3](https://github.com/jokerjokerx/cnc-gate/pull/3))

- `cncgate profile` previews the effective dialect, units, rule switches and fingerprint without a G-code file. It distinguishes explicit, current-directory and built-in example profiles without listing file paths or raw machine settings. ([#7](https://github.com/jokerjokerx/cnc-gate/pull/7))
- For CI, `compare --require-provenance` requires metadata on both reports. Missing metadata exits **2** with empty stdout; matching metadata preserves count-based exit codes **0/1**. Strict mode also rejects a contradictory recorded check exit code, if present. ([#8](https://github.com/jokerjokerx/cnc-gate/pull/8))

### Fixed

- Static CLI inputs saved as UTF-8 with an initial byte-order mark no longer acquire an extra unparsed-token diagnostic on line one. Invalid UTF-8 still fails to decode. ([#11](https://github.com/jokerjokerx/cnc-gate/pull/11))
- `cncgate check --out` refuses to write a report over the selected profile or the working directory’s reserved `.cncgate.toml` path, including aliases of an existing profile. Use a separate report path; normal output and the analysis rules are unchanged. ([#1](https://github.com/jokerjokerx/cnc-gate/pull/1))

- A clean text report now says “No diagnostics from the configured static checks.” JSON, SARIF and exit codes are unchanged. The English and Chinese quickstarts generate both example reports before comparing them and explain that `check` exit **1** can also mean an input/config/output failure. ([#9](https://github.com/jokerjokerx/cnc-gate/pull/9))

**Verification:** The source snapshot tested in [Linux Python 3.11–3.14 CI](https://github.com/jokerjokerx/cnc-gate/actions/runs/50445588348)
and the [Windows Python 3.12 wheel smoke job](https://github.com/jokerjokerx/cnc-gate/actions/runs/50445588380)
passed 164 tests on Python 3.12. The Windows job exercised an installed CLI with a BOM-prefixed
comment-only fixture in Unicode paths. These are offline software checks, not controller tests.

## [0.1.0](https://github.com/jokerjokerx/cnc-gate/releases/tag/v0.1.0)

See the tagged release for the original wheel and source archive. They predate the changes above.
