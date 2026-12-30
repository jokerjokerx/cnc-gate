# 10 分钟离线快速上手指南（CNC-Gate）

> **作用域声明**：CNC-Gate 仅在已声明的静态规则与模态作用域内（见 `docs/capability-matrix.md`）做程序静态检查，**不提供**物理碰撞仿真或机床安全认证。

## 1. 离线校验与零依赖安装

```bash
sha256sum -c SHA256SUMS
python -m pip install --no-index --no-deps ./cnc_gate-0.2.1-py3-none-any.whl
cncgate --version
```

## 2. 单程序静态检查

```bash
cncgate check examples/safe_part.nc --format json --report-version 2
cncgate check examples/unsafe_part.nc --format json --report-version 2 --counts-only
cncgate check examples/arc_overtravel.nc --dialect linuxcnc --format sarif
```

- `safe_part.nc` -> 退出码 `0`（`run_status=COMPLETED`、`coverage.status=FULL`、`gate_decision=PASS_SCOPE_ONLY`）
- `unsafe_part.nc` -> 退出码 `1`（`gate_decision=FAIL_FINDINGS`）
- `arc_overtravel.nc` -> 退出码 `1`（输出 SARIF v2.1.0）

## 3. 报告对比（计数对比 vs. 归一化锚点级对比）

```bash
# 强制校验来源元数据一致（checker_version, dialect, units, config_sha256）：
cncgate compare baseline.json candidate.json --require-provenance --format json

# 即使总错误数相同，也能捕获位置互换的诊断（T02）：
cncgate compare tests/fixtures/golden/T02_compare_baseline.json tests/fixtures/golden/T02_compare_candidate.json --match findings --format json
```

## 4. 批量项目清单检查与脱敏汇总

```bash
cncgate batch examples/v04-trial-project/project.toml --out-dir build/trial-out --redacted --html
```

可查看生成的 `build/trial-out/review-summary.md`、`build/trial-out/redacted-index.json` 以及离线无脚本的 `build/trial-out/review.html`。

## 5. 如何区分 4 个独立维度

1. **运行状态（Run Status）**：区分程序本身问题与输入/配置/预算耗尽（`ABORTED_*` / `BUDGET_EXHAUSTED`）。
2. **诊断发现（Findings）**：`errors`、`warnings` 及差异摘要（`new` / `modified` / `ambiguous` / `resolved`）。
3. **覆盖率与作用域（Coverage & Scope）**：`FULL` / `PARTIAL_UNSUPPORTED` / `DEGRADED_POST_ERROR` / `UNKNOWN`。
4. **软件门控结论（Software Gate Decision）**：`PASS_SCOPE_ONLY` | `REVIEW_REQUIRED` | `FAIL_FINDINGS` | `ERROR`。
