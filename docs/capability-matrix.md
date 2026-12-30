# CNC-Gate Capability Matrix (v1)

This document summarizes the static verification scope declared in [capability.csv](capability.csv).

## Scope Contract

1. **Static Program Linting Only**: CNC-Gate performs deterministic static syntax, modal-state, and configured travel-limit checks on single-file G-code programs. A passing result (`exit_code == 0`) means zero findings under the configured static rules and profile—it is **not** a physical safety certification or collision clearance.
2. **Shared Dialect Subset**: All five dialect identifiers (`fanuc`, `siemens840d`, `haas`, `linuxcnc`, `grbl`) run against one shared verified G-code subset. The only dialect-specific parser behavior is `siemens840d` numeric assignment normalization (`X=10.0 -> X10.0`) and ignoring Fanuc/Haas `O<digits>` program numbers. Controller equivalence beyond this subset is never claimed.
3. **Explicit Rejection vs. Unmodeled Domains**:
   - **Explicitly Rejected (`ERR_UNSUPPORTED_GCODE`, `ERR_UNSUPPORTED_AXIS`, `ERR_UNPARSED_TOKEN`)**: `G10`, `G30`, `G43` (H-table lookup), `G52`, `G54.1`, `G84`–`G89`, `G93`, `G95`, axes `C/U/V/W`, and macro/expression tokens (`X[450+50]`, `#100`). Duplicate leading `N` block numbers are flagged with `ERR_DUPLICATE_BLOCK_NUMBER`.
   - **Unmodeled Domains**: Fixtures, stock, clamps, 3D collision volumes, machine acceleration/jerk dynamics, exact cutter-compensated offset toolpaths, controller macros/subprograms, and arbitrary M-codes (`M00`, `M01`, `M07`, `M19`, `M98`, `M99`, etc.).
4. **Post-Error Estimation**: Blocks rejected by `_check_syntax_and_semantics` are skipped by the modal state machine; subsequent positions and envelopes are static estimates.

## Summary by Category

| Category | Supported | Parsed Only | Explicitly Rejected | Unmodeled |
|---|---|---|---|---|
| Dialects | `fanuc`, `haas`, `linuxcnc`, `grbl`, `siemens840d` (shared subset + `X=10.0` norm) | — | — | Full controller-specific cycles & macros |
| Motion & Planes | `G00`, `G01`, `G02`, `G03` (IJK/R/P), `G17`/`G18`/`G19`, `G20`/`G21`, `G90`/`G91`, `G90.1`/`G91.1`, `G28`, `G53` | `G04` (non-axis) | `G10`, `G30`, `G52` | Acceleration, jerk, dogleg rapids |
| Offsets & Compensation | `G54`–`G59`, `G59.1`–`G59.3`, `G92`/`G92.1`/`G92.2`/`G92.3`, `G40`/`G41`/`G42` (entry/exit & concave radius), `G43.1`/`G49` | — | `G43` (table), `G54.1` | Exact compensated offset toolpaths |
| Canned Cycles & Feed | `G80`, `G81`/`G82`/`G83` (`G17` XYZ, `G98`/`G99`, `L` repeats), `G94` | — | `G84`–`G89`, `G93`, `G95` | Tapping/boring kinematics & individual peck retracts |
| Axes & M-Codes | `X/Y/Z` (limits + envelope), `A/B` (limits), `M02`/`M30`, `M03`/`M04`/`M05`, `M06`, `M08`/`M09` | — | `C/U/V/W` | Arbitrary M-codes, 3D collision volumes, stock, fixtures |

See [capability.csv](capability.csv) for the machine-readable per-feature inventory, preconditions, limitations, code references, and fixture/test IDs.
