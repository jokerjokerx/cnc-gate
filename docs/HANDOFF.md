# CNC-Gate 工程交接与接手指南（HANDOFF）
> 历史工作单记录（仅作追溯；不构成 0.3.0rc1 候选签收）。完整原件见固定基线提交 `725e8831e29cb52796f165487e00446089553c2e`。


> 当前候选不复制历史 QA/DX/MCP 原始工作站日志；历史相对路径及 Git 内容哈希见 `release-evidence/HISTORICAL-RECORDS.md`。旧表中的文件名仅为过去记录，不表示当前目录中的活动文件或当前候选签收。

> **用途：** 供任意后续 Agent 或维护者随时无缝接手本项目。
> **最后更新：** 2026-12-30（**工作书全部可软件构建工单已收口**：V0.3 `CG-301~307`、V0.4 `CG-401~405`、V0.5 `CG-501/503` 及 `CG-502/504` 试用评估基建、V1.0 `CG-601/603` 均已通过独立 QA 签收；全部改动已 `git add -A` 暂存在本地分支）

---

## 1. 仓库与环境位置

| 项目 | 位置 / 值 |
|---|---|
| **本地仓库路径** | 当前独立检出目录（不记录个人绝对路径） |
| **GitHub 远端** | `https://github.com/jokerjokerx/cnc-gate` |
| **当前本地分支** | `v0.3/batch1-baseline-capability-qa`（基于 `main`，**尚未 commit / 尚未 push**） |
| **基线 `main` HEAD SHA** | `ae27e69875c865a8f9006dd68b94f839999b5499`（`docs: add M8ven publisher verification badge`） |
| **基线 `v0.2.1` Tag SHA** | `60f523c51ca004168b0ea9fd87a5dc4b8452692b` |
| **官方 `v0.2.1` Wheel SHA-256** | `70dc1f8a35ae93a120bd82d1b849c5780a612900ee94f26036e6d69e64ff92b6` |
| **最新候选 Wheel SHA-256** | `5920f88c2b54a3940622a38779b9546364e79de5050104100f0537a1ee0895ba`（63,996 bytes；版本号保留 `0.2.1` 以维持基线冻结测试兼容，待切发布 tag 时统一升级） |
| **本地开发虚拟环境** | 本地 .venv（已在 .gitignore）；具体安装环境以候选实测为准 |
| **历史开发 Python** | Python 3.11.15 / Python 3.14.3（不代表新候选双版本已验证） |
| **GitHub CLI** | 使用经授权的本地 gh；不记录个人启动器路径 |

### Windows 环境注意事项
- 本机 Git 默认 `http.sslbackend=schannel` 在访问 GitHub 时会报 `SEC_E_UNTRUSTED_ROOT`；执行联网 Git 命令请使用 `git -c http.sslBackend=openssl ...`（不要关闭 TLS 校验）。
- 本机 Git 尚未配置 `user.name` 和 `user.email`，因此改动目前全部已 `git add -A` 暂存，**尚未执行 `git commit`**。
- 运行测试与 Lint 请使用仓库内 `.venv`：
  - `.\.venv\Scripts\pytest.exe -v`
  - `.\.venv\Scripts\ruff.exe check .`
  - `.\.venv\Scripts\ruff.exe format --check .`

---

## 2. 不可违背的红线（接手必读）

1. **禁止未经用户明确授权执行远端写操作**：不得擅自 `git push`、创建 PR、发布 GitHub Release 或修改远端标签。
2. **保护 `v0.2.1` 既有契约**：旧 CLI 默认参数、退出码、`--match counts`、默认 v1 JSON / SARIF / `counts-only` 报告语义及规则判定逻辑保持 100% 向后兼容；新能力均通过 opt-in 参数或新子命令（`--report-version 2`、`--require-profile`、`--match findings`、`batch`、`view`、`rules`）暴露。
3. **禁止修改 `GateConfig`/`RulesConfig` 现有字段默认值**（会改变 `config_sha256` 指纹并破坏 v0.2.1 兼容性测试）。
4. **三条产品原则**：确定性静态分析第一、边界可见（不把静态检查当物理碰撞仿真或安全认证）、证据与隐私优先（不伪造外部人类试用数据、不伪造未执行的 Linux CI、不上传客户程序）。

---

## 3. 全局工单状态总表（对照工程建设工作书）

### V0.3（全部完成并由 `qa-independent` 独立签收）
| 工单 | 状态 | 核心交付物 |
|---|---|---|
| **CG-301** 基线与兼容冻结 | `SIGNED_OFF_WITH_ENV_NOTE` | `docs/adr/ADR-01-v021-compat-baseline.md`, `tests/fixtures/baseline_v021/`, `tests/test_v021_baseline_compat.py` |
| **CG-302** 能力矩阵与诚实文案 | `SIGNED_OFF` | `docs/capability.csv`, `docs/capability-matrix.md`, `tests/test_capability_and_wording.py` |
| **CG-303** 三轴/覆盖/严格配置 | `SIGNED_OFF` | `cncgate/domain.py`, `cncgate/config.py`, `cncgate/rules/engine.py`, `docs/adr/ADR-02-axes-coverage-profile.md`, `tests/test_cg303_axes_coverage_profile.py` |
| **CG-304** 统一服务与 Report V2 | `SIGNED_OFF` | `cncgate/service.py`, `cncgate/reporters/report_v2.py`, `cncgate/reporters/compare.py`, `cncgate/cli.py`, `docs/adr/ADR-03-report-v2-evidence.md`, `tests/test_cg304_report_v2.py` |
| **CG-305** MCP 安全权限与 Hints | `SIGNED_OFF` | `cncgate/mcp_server.py`, `tests/test_cg305_mcp_contract.py` |
| **CG-306** 黄金样例与闭环审计 | `SIGNED_OFF` | `tests/fixtures/golden/manifest.json`, `tests/test_golden_manifest.py`, `release-evidence/QA/goldens.csv` |
| **CG-307** 双端 Wheel 与 MCP 实证 | `SIGNED_OFF` | `release-evidence/MCP/tools-list.json`, `release-evidence/MCP/contract-checks.json` |

### V0.4（全部完成并由 `qa-independent` 独立签收）
| 工单 | 状态 | 核心交付物 |
|---|---|---|
| **CG-401** 逐发现对比与重复 N 行号 | `SIGNED_OFF` | `cncgate/reporters/finding_diff.py`, `cncgate/reporters/compare.py`, `cncgate/rules/engine.py`（`ERR_DUPLICATE_BLOCK_NUMBER`）, `tests/test_cg401_finding_diff.py` |
| **CG-402** `ProjectManifest` 批量门禁 | `SIGNED_OFF` | `cncgate/batch.py`, `cncgate/cli.py`, `examples/v04-trial-project/`, `tests/test_cg402_batch_policy.py` |
| **CG-403** 本地 CI 政策引擎 | `SIGNED_OFF` | `cncgate/policy.py`, `docs/ci-batch-policy.md` |
| **CG-404** 性能与预算稳定性基线 | `SIGNED_OFF` | `scripts/bench_v04.py`, `release-evidence/DX/performance.csv`, `tests/test_cg404_perf_stability.py` |
| **CG-405** 独立回归试用包 | `SIGNED_OFF` | `release-evidence/DX/install-smoke.md`, `release-evidence/QA/execution-matrix.json`, `release-evidence/manifest.json`, `release-evidence/signed-off.md` |

### V0.5 & V1.0 契约（可软件构建部分全部完成并签收；真实人类试用与外部插件按规程留待触发）
| 工单 | 状态 | 核心交付物 / 处置说明 |
|---|---|---|
| **CG-501** 十分钟上手与 90s 演示 | `SIGNED_OFF` | `docs/quickstart-10min.md`, `docs/quickstart-10min.zh-CN.md`, `docs/demo-90s-script.md`, `scripts/demo_90s.py` |
| **CG-503** 离线只读 HTML 查看器 | `SIGNED_OFF` | `cncgate/reporters/html_viewer.py`（零 JS/零外链/XSS 转义/4 独立轴）, `cncgate batch --html`, `cncgate view`, `tests/test_cg501_cg503_trial_viewer.py` |
| **CG-502 & CG-504** 真实工程试用与付费验证 | `READY_FOR_REAL_TRIAL`（未模拟外部人类数据） | `docs/trial-protocol.md`, `examples/v05-trial-kit/`, `scripts/score_trial.py`（空模板实测输出 `INSUFFICIENT_DATA`） |
| **CG-601** 内置规则注册表（双包） | `SIGNED_OFF` | `cncgate/rules/registry.py`（2 包 23 规则覆盖 `engine.py` 100% 规则 ID）, `cncgate rules`, `tests/test_cg601_cg603_registry_index.py` |
| **CG-602** 第三方外部插件机制 | `DEFERRED_BY_POLICY` | 待 V0.5 真实外部维护者需求出现后再开启（见 `docs/adr/ADR-04-shared-evidence-index.md`） |
| **CG-603** 跨工具共同证据索引 | `SIGNED_OFF` | `cncgate/evidence_index.py`（禁止统一绿灯/原码嵌入/绝对路径）, `docs/adr/ADR-04-shared-evidence-index.md` |

### 已验证指标（终验）
- `.\.venv\Scripts\ruff.exe check .`：All checks passed
- `.\.venv\Scripts\ruff.exe format --check .`：76 files already formatted
- `.\.venv\Scripts\pytest.exe -q`：**302 passed in 7.90s**（0 skipped, 0 deselected, 0 failed）
- **黄金样例闭环（T01–T16）**：**16/16 全部 `SUPPORTED`**（`0 KNOWN_GAP`）
- **Windows 清洁环境 Wheel 矩阵（Python 3.11.15 & 3.14.3，`--no-index --no-deps`）**：零运行时依赖、中文空格目录、`smoke_wheel.py`、`rules`、`batch --redacted --html`、`view`、`demo_90s.py` 全过。
- **GitHub Actions CI（PR #25）**：`CI` Linux Python 3.11/3.12/3.13/3.14（run `52756278296`）与 `Windows wheel smoke`（run `52756278388`）全部通过（`success`）。
- **性能实测（Windows 10 / Python 3.11.15）**：`1k` 行热中位 `161.37 ms`（`peak_rss_kib: 27632.0`）；`10k` 行热中位 `1534.66 ms`（`72232.0 KiB`）；`100k` 行在 `expanded_throughput_limits` 下热中位 `16206.52 ms`（`479800.0 KiB`），默认 `2 MB` 上限下在 `1.24 ms` 安全中止并返回 `BUDGET_EXHAUSTED / ERROR`。

---

## 4. 下一个 Agent 接手与后续动作

1. 配置用户确认的 Git `user.name` / `user.email` 后执行本地 `git commit`。
2. 经用户授权后升级版本号、推送分支到 GitHub 运行 Linux CI 矩阵并发布版本。
3. 使用 `examples/v05-trial-kit/`、`docs/trial-protocol.md` 与 `scripts/score_trial.py` 收集真实外部用户两轮试用数据以推进 `CG-502` / `CG-504`。
