## CNC-Gate v0.3.0rc1 — release candidate / 预发布候选

This is an independently reviewed **pre-release**, not a stable release or a machine/controller safety certification. CNC-Gate performs local, static G-code and CAM postprocessor review; do not run the bundled synthetic fixtures on equipment.

### What's improved

- Fail closed on unknown, incomplete or inconsistent analysis and comparison evidence; distinguish count deltas from individual finding changes.
- Bound source admission and diagnostic generation. Output budget exhaustion has a nonpassing execution status; raw-file admission failures leave existing output untouched.
- Three local MCP tools with explicit readonly/non-destructive hints and reduced default responses; private raw text, modal snapshots and configuration/input/package fingerprints are excluded. Optional MCP requires its SDK; computed results may still be sensitive.
- Full local Report v2 evidence and redacted summaries serve distinct purposes. Shared evidence indexes validate schema, not artifact authenticity. The versioned synthetic demo and offline batch review are included.
- Historical workstation logs are excluded from the candidate artifacts; fixed historical Git references remain. New artifact checksums accompany this release.

### Install / 安装

Download the wheel and SHA256SUMS from the release assets and verify the matching digest before installation:

```sh
python -m pip install --no-index --no-deps ./cnc_gate-0.3.0rc1-py3-none-any.whl
cncgate --version
```

Python 3.11 or newer; the CLI has no runtime dependencies. The source distribution and a [Chinese quickstart](docs/quickstart-10min.zh-CN.md) are provided. The candidate is not a replacement for controller-equivalence testing or physical machining approval.

**迁移提醒：** 保留旧版归档，升级后用同一检查器版本、配置和源码身份重新生成两侧报告；不要修改历史来源字段强行通过比较。该版仅为预发布静态软件候选，未进行真实机床安全认证。
