# CNC-Gate

[![CI](https://github.com/jokerjokerx/cnc-gate/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/jokerjokerx/cnc-gate/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.11%20to%203.14-31688e)](pyproject.toml)
[![License](https://img.shields.io/badge/license-MIT-187f69)](LICENSE)
[![M8ven Score](https://m8ven.ai/badge/mcp/jokerjokerx-cnc-gate-hu29e3?v=999fc34774e16c006ffb52f0f976b97f)](https://m8ven.ai/mcp/jokerjokerx-cnc-gate-hu29e3?s=readme)
[简体中文](README.zh-CN.md) · [Releases](https://github.com/jokerjokerx/cnc-gate/releases) · [Capability Matrix](docs/capability-matrix.md) · [Report a missed check](https://github.com/jokerjokerx/cnc-gate/issues/new/choose)

> [!NOTE]
> The M8ven badge above reflects third-party directory metadata only and is **not** a quality, physical-collision, or machine-safety certification.

> **0.3.0rc1 local candidate:** the badges refer to the existing public repository, not this unpublished build. See the [candidate quickstart](docs/quickstart-10min.md), [evidence procedure](docs/release-evidence.md), and [privacy policy](docs/privacy.md).

**Review CNC G-code and CAM postprocessor changes locally, in CI, or from an MCP client.** The Python CLI has no runtime dependencies. It reads a program and a machine profile, then reports line numbers, rule IDs and machine state.

![Arc endpoints at X390, peak X410, machine limit X400](docs/arc-limit.svg)

## Reproduce a 10 mm overtravel

The [six-line fixture](examples/arc_overtravel.nc) starts at (390, −20) and ends at (390, 20). The counterclockwise arc passes through (410, 0). Checking the endpoints alone misses the violation.

> [!WARNING]
> These files are static test inputs. Never run them on machinery. A clean report cannot certify a toolpath. Verify the program, offsets, tooling and fixtures independently.

```bash
git clone https://github.com/jokerjokerx/cnc-gate.git
cd cnc-gate
python -m pip install .
cncgate check examples/arc_overtravel.nc --dialect linuxcnc
```

This is an intentional finding: the final command exits **1**, so run it separately in a fail-fast shell. Expected result on line 5 with the included profile:

```text
[ERROR] Line 5 (ERR_SOFT_LIMIT_EXCEEDED): X-axis position 410.000 (arc max) exceeds soft limits [-400.0, 400.0].
```

Try [the passing fixture](examples/safe_part.nc) for exit code 0. The [multi-error fixture](examples/unsafe_part.nc) produces five errors and two warnings.

## What it checks

- **Travel** — linear and rotary endpoints, planar arc extrema, helical moves, multi-turn arcs, work offsets and G28 intermediate points.
- **Machining state** — spindle and feed, tool changes, horizontal rapid moves below the configured height, modeled G81/G82/G83 drilling cycles and selected cutter compensation errors (subject to the capability matrix).
- **Program structure** — conflicting modal commands, duplicate coordinates, invalid arc geometry and unsupported operations.

## Automate a check

```bash
cncgate check examples/safe_part.nc --format json
cncgate check examples/unsafe_part.nc --config .cncgate.toml --format sarif --out report.sarif
```

Program files may be UTF-8 with or without one leading byte-order mark (BOM); invalid UTF-8 still fails to decode.

In 0.2.1, if the console encoding cannot represent a character, JSON and
SARIF written to stdout use standard JSON escapes without changing the decoded report. Text
output displays an escape for unsupported characters. `--out` continues to write UTF-8.

In 0.2.1, `--out` stages the complete report in the destination directory
before replacing it. A failed write does not truncate a previous report. A symlink to a regular
report is kept and its destination is updated; replacing a hardlinked report name does not
rewrite the other names. Report output cannot replace any input or configuration alias.

The second command writes a **SARIF** report and intentionally exits **1**. For `check`:
- **0**: the configured static checks completed without diagnostics, not a safety certification.
- **1**: at least one error was reported, **or** input/config/output/analysis budget handling failed. Exceeding the raw file input cap is rejected before a new report is written; a previous output is preserved.
- **2**: warnings only or incomplete analysis requiring review. Invalid command-line arguments can also exit 2 without a report. For evidence-bearing workflows inspect Report v2 run status and coverage.

In CI, preserve stderr and [verify the report from this run before comparing](docs/ci-report-comparison.md);
an exit code alone does not tell you whether a report was generated. SARIF is for code-scanning
integrations, not `compare`.

### Compare two saved JSON reports

**Five-minute walkthrough (requires CNC-Gate 0.2.0 or newer).** The original v0.1.0 wheel does
not include `profile` or `compare`. Install from the cloned source with `python -m pip install .`
as above, or use the [v0.2.1 release wheel](https://github.com/jokerjokerx/cnc-gate/releases/tag/v0.2.1).
Run these four commands from the repository root to use the bundled fixtures. They save both
reports under the ignored `build/` directory and do not change either source file.

```bash
cncgate profile
cncgate check examples/safe_part.nc --format json --out build/quickstart/baseline.json
cncgate check examples/safe_part.nc --format json --out build/quickstart/candidate.json
cncgate compare build/quickstart/baseline.json build/quickstart/candidate.json --require-provenance --format json
```

All four commands exit **0**. Using the same bundled fixture twice is a control: expect
`{"has_increases": false, "changes": []}`. For a real review, save the first revision as the
baseline and the next revision as the candidate; keep the checker settings the same.

Compare two revisions of the same program. The command reads only the reports and groups changes
by severity and rule ID, ignoring line shifts, diagnostic order and message text. For example,
`ERROR ERR_UNKNOWN_GCODE: 0 -> 2 (+2)` means that rule reported two more errors.

New CLI JSON reports include `provenance`: the declared checker version, effective dialect
(including any CLI override), profile units, and a SHA-256 fingerprint of the parsed profile with
defaults applied. Whitespace, TOML key order, comments and file location do not affect the
fingerprint. This block contains no file paths or raw profile settings. It is not a signature,
does not identify the program or the exact code revision, and is not proof of machine safety.

- Exit **0**: no rule count increased. The same count can still hide different findings.
- Exit **1**: at least one count increased, even if others fell.
- Exit **2**: a report is invalid/unreadable, or the two recorded versions, dialects, units or
  profile fingerprints differ. No counts are emitted. Keep old pairs intact; when upgrading, regenerate **both** reports with the same checker version and settings.
- An older report without provenance can still be compared. A note on stderr identifies which
  report lacks provenance; stdout and the count-based exit codes remain unchanged.
- Use `check --out` to save UTF-8 JSON directly. Version 0.2.1 also reads archived
  JSON saved as UTF-16 with a little- or big-endian BOM (for example, PowerShell
  `Out-File -Encoding Unicode`). The v0.2.0 wheel requires UTF-8, with or without a BOM.
- Version 0.2.1 rejects duplicate keys in archived JSON with exit **2** in either mode:
  a repeated field can have different meanings for different readers. Regenerate the report;
  unambiguous legacy reports still work as described above.

For CI that must compare **only reports with matching recorded settings**, run
`cncgate compare baseline.json candidate.json --require-provenance --format json`. If either
report lacks metadata, the command exits **2**, identifies the missing side on stderr, and
writes nothing to stdout. Regenerate the affected reports with the same checker and profile.
In this mode, if `summary.exit_code` is present it must also agree with the report’s own diagnostics
(1 for errors, otherwise 2 for warnings, otherwise 0). A contradictory or non-integer value exits
2; a missing exit-code field is not an error by itself. Default count-only comparisons are unchanged.
These checks do not validate authorship, source identity, or machine safety.

To keep a CI review focused on increases, use CNC-Gate 0.2.1's
`cncgate compare baseline.json candidate.json --require-provenance --increases-only --format json`.
Only positive deltas appear in `changes`: `before: 0` means this severity/rule pair was absent
in the baseline; `before > 0` means the count of an existing pair rose. Neither identifies
which individual findings changed. The JSON keys, recorded-settings checks and exit codes
are unchanged. Leave the option off to see decreases too. The v0.2.0 wheel does not have this flag.

In 0.2.1, save a comparison file without shell redirection:

```bash
cncgate compare baseline.json candidate.json --require-provenance --format json --out build/comparison.json
```

`--out` writes UTF-8 instead of printing to stdout. It cannot replace either input report,
including through a symbolic or hard link. Exit **1** still means a comparison was saved
and at least one count increased; exit **2** also covers output failures and leaves any
previous file intact. Use a fresh destination in CI so an older comparison cannot be mistaken
for this run's result. The published v0.2.0 wheel does not have `compare --out`.

### Share a smaller comparison report

[Try the two-file offline reviewer handoff](docs/offline-review-handoff.md) without any program or configuration.

The legacy v1 report can emit a counts-only JSON summary (this is a count delta, not an execution/coverage or finding-identity gate):

```bash
cncgate check program.nc --format json --counts-only --out shareable-counts.json
```

This omits source lines, diagnostic messages and locations, path/coordinate details, and machine-state
snapshots. It retains counts, severity and rule IDs, the check exit code, and provenance (checker
version, dialect, units and the configuration fingerprint). Strict comparisons work with these
reports and ordinary JSON when recorded settings match. The reduced report is not anonymous; review
what it retains before sharing. Ordinary JSON and SARIF can still contain source or path details.
`--counts-only` requires `--format json`; invalid combinations exit 2 without writing a report. In Report v2, redacted summaries additionally omit private profile and input/config/package fingerprints. Use full local v2 reports for strict comparison. A redacted result is not anonymous.

## Configuration (`.cncgate.toml`)

With CNC-Gate 0.2.0 or newer, preview the exact profile a `check` would use without loading a
program or connecting to any machine:

```bash
cncgate profile
cncgate profile --config .cncgate.toml --dialect grbl --format json
```

The source is `explicit` for `--config`, `working_directory` for an automatically loaded
`.cncgate.toml` in the current directory, or `builtin_example` if neither is present. A missing explicit
file or invalid profile never falls back to the example. Version 0.2.1 also rejects a
broken configuration link instead of falling back (this fix is not in the v0.2.0 wheel).
In these cases `profile` exits **2**, and `check` exits **1** without producing a new report.
A successful preview exits **0**.
The preview reports the effective dialect and units, rule switches, and the same `provenance`
block as a JSON check report. It omits paths and raw machine values. A partial profile inherits
example defaults; this inspection does not verify settings against a real machine.


```toml
[machine]
dialect = "fanuc" # fanuc | siemens840d | haas | linuxcnc | grbl
units = "mm"
safe_z = 50.0

[limits]
x = [-400.0, 400.0]
y = [-250.0, 250.0]
z = [-300.0, 50.0]

[tools]
T1 = 5.0
T2 = 3.0

[rules]
require_coolant_on_cut = false
strict_cutter_comp = true
```

## Simulation scope

See the [Capability Matrix](docs/capability-matrix.md) and machine-readable [capability.csv](docs/capability.csv) for the full feature-by-feature inventory. The dialect switch selects a shared subset, with the small syntax differences listed in the matrix. Offset and cycle tests use the [LinuxCNC G-code reference](https://linuxcnc.org/docs/stable/html/gcode/g-code.html). Check controller-specific behavior independently.

- Coordinates start at X/Y/A/B zero and Z equal to safe_z. The default feed mode is G94. Time estimates cover modeled feed paths only.
- The current working directory supplies .cncgate.toml unless an explicit path is passed. XYZ work offsets use machine units. G54 through G59 default to zero. G59.1 through G59.3 need explicit entries with quoted keys such as "G59.3" under [work_offsets].
- G92 stores XYZAB offsets. G92.1 clears them, G92.2 suspends them, and G92.3 restores them within one validation. State from earlier programs is unavailable.
- G28 checks the programmed intermediate point with offsets and then the selected machine reference axes. Define x, y, z, a and b in [reference]. Unspecified X/Y/A/B default to zero and Z defaults to tool_change_z. Confirm these assumptions on your machine.
- G43.1 sets linear dynamic offsets and G49 cancels them. G53 uses absolute machine coordinates. Modeled G17 G81/G82/G83 cycles support G98/G99, inherited depths and positive integer L repeats within the limits documented in the capability matrix. Repeat extrema and feed distance are calculated without expanding every hole.
- Recognized operations outside this model, including G43 table lookup, G54.1, G84 through G89, G93 and G95, return ERR_UNSUPPORTED_GCODE. Unknown codes, ambiguous blocks and missing extended offsets also block validation. The report skips blocks rejected by syntax checks. After an error, subsequent positions are estimates.
- This tool does not model fixtures, stock, controller macros, arbitrary M codes, acceleration, exact compensated tool paths or collision volumes. The envelope summarizes XYZ. Rotary limits are checked separately. Review the configured offsets and verify paths independently.


## MCP Server

Install the optional SDK from the project root and start the server over stdio. Use a trusted local client and a reviewed configuration. See the [Privacy policy](docs/privacy.md) before supplying any program or sharing a report. The local server does not supply a hosted authentication, rate-limit or retention service.

```bash
python -m pip install ".[mcp]"
cncgate-mcp
```

Exposed tools:
- `validate(gcode, dialect, profile_id, config_path)`
- `simulate_trace(gcode, dialect, profile_id, config_path)`
- `suggest_fix(gcode, line_number, dialect, profile_id, config_path)`

MCP calls select from pre-registered profiles via `profile_id` (default `builtin_example`). Passing `config_path` is disabled in MCP mode (`ERR_MCP_CONFIG_PATH_FORBIDDEN`) so untrusted callers cannot probe local filesystem paths. For CLI runs, `--report-version 2` emits opt-in Report v2 JSON (including `run_status`, `gate_decision`, `coverage`, and `effective_profile`), `--require-profile` requires an explicit or working-directory `.cncgate.toml`, `compare --match findings` compares normalized finding anchors across full reports, `cncgate batch <manifest.toml> --out-dir <dir>` runs bounded multi-program validation and CI policy gating (see `docs/ci-batch-policy.md`), `cncgate rules` lists built-in rule packs, and `cncgate view <index.json> --out <review.html>` renders a script-free HTML review aid. See [10-minute offline quickstart](docs/quickstart-10min.md) and [pilot trial protocol](docs/trial-protocol.md).

## Reviewing something other than G-code?

- **Two revisions of a STEP assembly:** [STEP-Diff](https://github.com/jokerjokerx/stepdiff) shows which parts changed geometry or placement. It does not inspect the resulting toolpath.
- **IEC 61131-3 Structured Text:** [PLC-FAT-Gym](https://github.com/jokerjokerx/plc-fat-gym) tests control logic against virtual I/O. It does not drive a physical controller.

These are separate tools, not stages that CNC-Gate runs.

## Development

```bash
pip install -e ".[dev,mcp]"
pytest -v
ruff check .
ruff format --check .
```

For local prerelease evidence, follow [the release-evidence procedure](docs/release-evidence.md). A historical result is not approval for a new candidate.

## Contributing

Found a false positive or a missed limit? [Open a reproducible case](https://github.com/jokerjokerx/cnc-gate/issues/new/choose) with a short synthetic program, dialect, relevant offsets and expected coordinates. Keep production files and customer geometry private.

## License

MIT
