# CNC-Gate v0.5 Pilot Trial Kit

Synthetic 4-group evaluation kit for `docs/trial-protocol.md`:

- `group1_formatting/`: Formatting/comment/block-number shifts (expected `unchanged`).
- `group2_swapped/`: Equal error count with swapped axis/line (caught by `--match findings`).
- `group3_broken_preconditions/`: Unparsed tokens / broken preconditions (`DEGRADED_POST_ERROR`).
- `group4_local_template/`: Bounded `project.toml` + `.cncgate.toml` + `policy.toml` template.
- `scoring-template.csv`: Blank template for real human reviewer timing and hit/miss recording.
