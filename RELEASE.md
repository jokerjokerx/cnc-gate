**A G-code linter for the terminal, CI and MCP clients.** The core runs locally on Python 3.11+ without third-party runtime dependencies.

[Try the arc example](https://github.com/jokerjokerx/cnc-gate#reproduce-a-10-mm-overtravel) · [简体中文](https://github.com/jokerjokerx/cnc-gate/blob/main/README.zh-CN.md)

- Inspect arc extrema, spindle and feed state, work offsets and selected drilling cycles.
- Export diagnostics as JSON or SARIF, or install the optional MCP extra.
- Download the wheel for installation or the source archive for examples and tests. Check file hashes against SHA256SUMS.

Static analysis only. Verify every path on the target controller and in independent simulation. Never run test fixtures on equipment.
