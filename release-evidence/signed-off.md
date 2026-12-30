# Batch 1 Independent QA Sign-Off (`v0.3/batch1-baseline-capability-qa`)

- **Reviewer**: `qa-independent` (独立 QA / 领域标注)
- **Date**: 2026-12-30
- **Branch**: `v0.3/batch1-baseline-capability-qa` (from `main` `ae27e69875c865a8f9006dd68b94f839999b5499`, tag `v0.2.1` `60f523c51ca004168b0ea9fd87a5dc4b8452692b`)
- **Independent Verification Commands**:
  - `.venv\Scripts\pytest.exe -q` -> **242 passed in 6.54s** (0 skipped, 0 failed)
  - `.venv\Scripts\ruff.exe check .` -> **All checks passed!**
  - `.venv\Scripts\ruff.exe format --check .` -> **48 files already formatted**

---

## 1. 工单签收：CG-301（v0.2.1 兼容性基线与发布门禁）

- **Status**: `SIGNED_OFF_WITH_ENV_NOTE` (Windows 矩阵已实测通过；Linux 轮子矩阵未在本地执行，明确留待 CI)
- **Owner**: `arch-release`
- **Verified Artifacts**:
  - [ADR-01-v021-compat-baseline.md](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/docs/adr/ADR-01-v021-compat-baseline.md)
  - [tests/fixtures/baseline_v021/SHA256SUMS](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/tests/fixtures/baseline_v021/SHA256SUMS) (4/4 冻结快照 SHA-256 独立校验一致)
  - [tests/test_v021_baseline_compat.py](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/tests/test_v021_baseline_compat.py) (7/7 passed)
  - [release-evidence/manifest.json](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/release-evidence/manifest.json) (全部文件 SHA-256 独立校验一致)
  - [release-evidence/DX/install-smoke.md](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/release-evidence/DX/install-smoke.md)
  - [release-evidence/QA/execution-matrix.json](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/release-evidence/QA/execution-matrix.json)
- **Passed Items**:
  - 官方 `v0.2.1` 发布资产 `cnc_gate-0.2.1-py3-none-any.whl` (`70dc1f8a35ae93a120bd82d1b849c5780a612900ee94f26036e6d69e64ff92b6`) 与 `cnc_gate-0.2.1.tar.gz` (`0a598b55f1f7e7a24983f25de19bb84a263048c5b2bd627fe74908bf0d589dca`) 已核验。
  - Windows (`Win32NT 10.0.26320.0`) 上 Python `3.11.15` 与 `3.14.3` 干净虚拟环境 `--no-index --no-deps` 安装、零运行时依赖、`smoke_wheel.py` 及含中文与空格目录（`...\scratch\测试 空间`）的 14 项 CLI 冒烟均实测通过。
- **Unexecuted Environments**:
  - `linux-wheel-matrix` (`Linux`, Python `3.11-3.14`): 明确标记为 `NOT_EXECUTED_LOCAL (CI-only)`，未伪造任何 Linux 运行结果。

---

## 2. 工单签收：CG-302（真实能力边界与文档/MCP 文案对齐）

- **Status**: `SIGNED_OFF`
- **Owner**: `kernel-docs`
- **Verified Artifacts**:
  - [docs/capability.csv](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/docs/capability.csv) (41 条能力行，逐一对照 `parser.py`、`modal.py`、`arc.py`、`engine.py`、`config.py` 核验无夸大 `supported` 项，所有 `code_reference` 与 `fixture_id` 均存在)
  - [docs/capability-matrix.md](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/docs/capability-matrix.md)
  - [cncgate/mcp_server.py](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/cncgate/mcp_server.py) (仅调整 tool docstrings，声明静态作用域边界，无物理碰撞/安全认证夸大，无行为变更)
  - [cncgate/cli.py](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/cncgate/cli.py) (仅调整顶层 `description` 文案，无 CLI 参数/退出码/Schema 变更)
  - [README.md](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/README.md) & [README.zh-CN.md](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/README.zh-CN.md) (中英文适用范围、能力矩阵链接、M8ven 徽章第三方目录元数据免责声明一致)
  - [tests/test_capability_and_wording.py](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/tests/test_capability_and_wording.py) (5/5 passed)

---

## 3. 工单签收：CG-306（Golden Manifest 与领域标注基线）

- **Status**: `SIGNED_OFF`
- **Owner**: `qa-independent`
- **Verified Artifacts**:
  - [tests/fixtures/golden/manifest.json](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/tests/fixtures/golden/manifest.json) (覆盖 T01–T16 全部 16 类、19 个合成脱敏夹具，全部 13 个必需字段齐全)
  - [tests/test_golden_manifest.py](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/tests/test_golden_manifest.py) (18/18 passed；全部文件 SHA-256 校验通过)
  - [release-evidence/QA/goldens.csv](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/release-evidence/QA/goldens.csv)
- **Denominator & Pass/Gap Breakdown** (`denominator = 16`):
  - `SUPPORTED` (`11 / 16`): `CG-GOLD-T01`, `T03`, `T05`, `T06`, `T07`, `T08`, `T10`, `T11`, `T12`, `T15`, `T16` — 100% 精确匹配，0 例误报 PASS。
  - `KNOWN_GAP` (`5 / 16`，诚实记录 v0.2.1 真实行为，未篡改预期输出):
    - `CG-GOLD-T02` (`V0.3` / CG-303–304): `compare` 仅按 `(severity, rule_id)` 计数比较，同数量不同位置/坐标的 swapped findings 返回 `0`。
    - `CG-GOLD-T04` (`V0.3` / CG-303): 跨行重复 `N10` 程序段号在 v0.2.1 未检测（返回 `exit=0`）。
    - `CG-GOLD-T09` (`V0.3` / CG-303): 语法报错后（如 `ERR_UNPARSED_TOKEN`）虽未变更状态，但报告缺少显式 `CoverageStatus` / unknown 传播标记。
    - `CG-GOLD-T13` (`V0.4` / CG-304): 含 `FICTIONAL-CUSTOMER-ACME` 与 `C:\FICTIONAL_SECRET_PATH\part.nc` 哨兵字符串的夹具在 v0.2.1 JSON/SARIF 中未脱敏。
    - `CG-GOLD-T14` (`V0.3` / CG-401): MCP `cncgate_validate` 直接加载越界 `config_path`，未做工作区边界隔离。

---

## 4. 设计评审状态：ADR-02 & ADR-03（Design-Only）

- [ADR-02-axes-coverage-profile.md](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/docs/adr/ADR-02-axes-coverage-profile.md) (CG-303): **DESIGN_REVIEWED** — 明确定义 `RunStatus`、`CoverageStatus`、`GateDecision`、`EffectiveProfile`、报错后 unknown/estimate 传播及严格 profile 策略，未改动 `cncgate/` 代码。
- [ADR-03-report-v2-evidence.md](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/docs/adr/ADR-03-report-v2-evidence.md) (CG-304): **DESIGN_REVIEWED** — 明确定义 opt-in `--report-version 2`、`RunReportV2`、脱敏白名单及 v1/v2 共存规则，未改动 `cncgate/` 代码。

---

## 5. Final Sign-Off Decision

- **Batch 1 (`CG-301`, `CG-302`, `CG-306`, `ADR-01/02/03`)**: **APPROVED FOR LOCAL MERGE / NEXT BATCH (`CG-303`–`CG-401`)**, subject to running `linux-wheel-matrix` in GitHub Actions CI upon push.

---

# Batch 2 Independent QA Sign-Off (`V0.3` Closure: CG-303 / CG-304 / CG-305 / CG-307)

- **Reviewer**: `qa-independent` (独立 QA / 领域标注)
- **Date**: 2026-12-30
- **Independent Verification Commands**:
  - `.venv\Scripts\pytest.exe -q` -> **266 passed in 8.43s** (0 deselected, 0 skipped, 0 failed)
  - `.venv\Scripts\ruff.exe check .` -> **All checks passed!**
  - `.venv\Scripts\ruff.exe format --check .` -> **55 files already formatted**

---

## 6. 工单签收：CG-303（运行状态、覆盖率语义与严格配置策略）

- **Status**: `SIGNED_OFF`
- **Owner**: `kernel-docs`
- **Verified Artifacts**:
  - [cncgate/domain.py](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/cncgate/domain.py) (`RunStatus`, `CoverageStatus`, `GateDecision`, `AnalysisLimits.clamp`, `CoverageReport`, `EffectiveProfile`, `evaluate_gate_decision`)
  - [cncgate/config.py](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/cncgate/config.py) (`ProfileSourceError`, `_find_unknown_keys`, `load_config_with_source` / `load_config_with_details` 向后兼容)
  - [cncgate/rules/engine.py](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/cncgate/rules/engine.py) (`run_status`, `coverage`, `AnalysisLimits` 预算保护, `v1 to_dict()` 保持不变)
  - [tests/test_cg303_axes_coverage_profile.py](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/tests/test_cg303_axes_coverage_profile.py)
  - Golden Closure: `CG-GOLD-T09` 晋升为 `SUPPORTED` (`RunStatus.PARTIAL`, `CoverageStatus.DEGRADED_POST_ERROR`, `first_unmodeled_line == 7`, `envelope_is_estimate is True`)。

---

## 7. 工单签收：CG-304（统一核心服务、Report v2 与脱敏输出）

- **Status**: `SIGNED_OFF`
- **Owner**: `arch-release`
- **Verified Artifacts**:
  - [cncgate/service.py](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/cncgate/service.py) (`analyze_gcode` 统一静态分析核心)
  - [cncgate/reporters/report_v2.py](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/cncgate/reporters/report_v2.py) (`RunReportV2`, `format_v2_json`, `format_v2_redacted_json`)
  - [cncgate/cli.py](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/cncgate/cli.py) (`--report-version 1|2`, `--require-profile`)
  - [tests/test_cg304_report_v2.py](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/tests/test_cg304_report_v2.py)
  - Golden Closure: `CG-GOLD-T13` 晋升为 `SUPPORTED` (`format_v2_redacted_json` 零 `FICTIONAL-CUSTOMER-ACME` 与 `FICTIONAL_SECRET_PATH` 泄漏)。

---

## 8. 工单签收：CG-305（MCP 服务安全边界与契约加固）

- **Status**: `SIGNED_OFF`
- **Owner**: `kernel-docs`
- **Verified Artifacts**:
  - [cncgate/mcp_server.py](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/cncgate/mcp_server.py) (`MCPProfileRegistry`, `profile_id` 选择, `config_path` 失败关闭 `ERR_MCP_CONFIG_PATH_FORBIDDEN`, `AnalysisLimits.clamp`, `ToolAnnotations` 四项提示全对齐)
  - [tests/test_cg305_mcp_contract.py](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/tests/test_cg305_mcp_contract.py)
  - Golden Closure: `CG-GOLD-T14` 晋升为 `SUPPORTED` (`ERR_MCP_CONFIG_PATH_FORBIDDEN`, `ABORTED_CONFIG_ERROR`, `gate_decision == "ERROR"`)。

---

## 9. 工单签收：CG-307（候选轮子构建、MCP 契约导出与发布证据）

- **Status**: `SIGNED_OFF_WITH_ENV_NOTE` (Windows Python `3.11.15` / `3.14.3` 实测通过；Linux 轮子矩阵留待 CI)
- **Owner**: `arch-release`
- **Verified Artifacts**:
  - [release-evidence/manifest.json](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/release-evidence/manifest.json) (14 项记录文件 SHA-256 独立校验 100% 匹配)
  - [release-evidence/MCP/tools-list.json](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/release-evidence/MCP/tools-list.json) & [release-evidence/MCP/contract-checks.json](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/release-evidence/MCP/contract-checks.json) (独立核验无本机用户路径 `C:\Users\1` 或敏感信息泄漏)
  - [release-evidence/DX/install-smoke.md](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/release-evidence/DX/install-smoke.md) & [release-evidence/QA/execution-matrix.json](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/release-evidence/QA/execution-matrix.json) (`linux-wheel-matrix` 诚实标注 `NOT_EXECUTED_LOCAL (CI-only)`)

---

## 10. V0.3 Batch 2 Final Sign-Off Decision

- **Batch 2 (`CG-303`, `CG-304`, `CG-305`, `CG-307`, `CG-306 V0.3 Closure`)**: **APPROVED** — `266 passed`, `ruff` 全绿，14/16 Golden 用例已关闭 (`SUPPORTED`)，仅余 `T02` (finding-level diff) 与 `T04` (跨行重复 `N` 程序段号检测) 诚实保留为 `KNOWN_GAP` 目标 `V0.4` (`CG-401`)。

---

# Batch 3 Independent QA Sign-Off (`V0.4` Closure: CG-401 / CG-402 / CG-403 / CG-404 / CG-405)

- **Reviewer**: `qa-independent` (独立 QA / 领域标注)
- **Date**: 2026-12-30
- **Independent Verification Commands**:
  - `.venv\Scripts\pytest.exe -q` -> **281 passed in 10.71s** (0 deselected, 0 skipped, 0 failed)
  - `.venv\Scripts\ruff.exe check .` -> **All checks passed!**
  - `.venv\Scripts\ruff.exe format --check .` -> **63 files already formatted**

---

## 11. 工单签收：CG-401（Finding-Level Diff 与跨行重复程序段号检测）

- **Status**: `SIGNED_OFF`
- **Owner**: `kernel-docs`
- **Verified Artifacts**:
  - [cncgate/reporters/finding_diff.py](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/cncgate/reporters/finding_diff.py) (`FindingChange`, `FindingChangeSet`, 锚点归一化, 重复桶 `ambiguous` 标记, `redacted_summary`/`counts_only` 失败关闭)
  - [cncgate/reporters/compare.py](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/cncgate/reporters/compare.py) (`compare_findings_with_provenance`, 保留 `--match counts` v0.2.1 行为)
  - [cncgate/rules/engine.py](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/cncgate/rules/engine.py) (`ERR_DUPLICATE_BLOCK_NUMBER` 跨行重复 `N` 号检测)
  - [docs/capability.csv](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/docs/capability.csv) & [docs/capability-matrix.md](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/docs/capability-matrix.md)
  - [tests/test_cg401_finding_diff.py](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/tests/test_cg401_finding_diff.py)
  - Golden Closure: `CG-GOLD-T02` 与 `CG-GOLD-T04` 均晋升为 `SUPPORTED`（全部 16/16 Golden 用例关闭，`0 KNOWN_GAP`）。

---

## 12. 工单签收：CG-402（ProjectManifest、批量校验与 CLI 接入）

- **Status**: `SIGNED_OFF`
- **Owner**: `arch-release`
- **Verified Artifacts**:
  - [cncgate/batch.py](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/cncgate/batch.py) (`ProjectManifest`, 严格工作区路径边界与符号链接逃逸拦截, 确定性排序, 原子写入, `evaluate_batch_policy` 最坏情况折叠, `redacted-index.json` 白名单脱敏)
  - [cncgate/cli.py](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/cncgate/cli.py) (`compare --match counts|findings` 与 `cncgate batch` 子命令)
  - [examples/v04-trial-project/project.toml](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/examples/v04-trial-project/project.toml)
  - [tests/test_cg402_batch_policy.py](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/tests/test_cg402_batch_policy.py)
  - Independent Audit: 在临时目录对 `T13_sensitive_sentinels.nc` 运行 `run_batch(..., redacted=True)`，确认 `redacted-index.json` 零 `FICTIONAL-CUSTOMER-ACME`、零 `FICTIONAL_SECRET_PATH`、零临时目录路径泄漏。

---

## 13. 工单签收：CG-403（策略门禁与最坏情况聚合）

- **Status**: `SIGNED_OFF`
- **Owner**: `arch-release`
- **Verified Artifacts**:
  - [cncgate/policy.py](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/cncgate/policy.py) (`GatePolicy`, `CasePolicyResult`, `BatchPolicyResult`, `evaluate_case_policy`, `evaluate_batch_policy`)
  - 独立确认批量聚合采用最坏情况折叠（无静默平均），`fail_on_warnings` / `fail_on_ambiguous` / `fail_on_partial_coverage` / `require_clean_exit` 语义明确。

---

## 14. 工单签收：CG-404（V0.4 性能与预算基准）

- **Status**: `SIGNED_OFF`
- **Owner**: `arch-release`
- **Verified Artifacts**:
  - [scripts/bench_v04.py](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/scripts/bench_v04.py)
  - [release-evidence/DX/performance.csv](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/release-evidence/DX/performance.csv) (包含 `1000` / `10000` / `100000` 行及 `budget_exhaustion_max_lines=10000` 实测行，独立核验零本机用户路径 `C:\Users\1` 泄漏)

---

## 15. 工单签收：CG-405（V0.4 双 Python 轮子矩阵与发布证据）

- **Status**: `SIGNED_OFF_WITH_ENV_NOTE` (Windows Python `3.11.15` / `3.14.3` 实测通过；Linux 轮子矩阵留待 CI)
- **Owner**: `arch-release`
- **Verified Artifacts**:
  - [release-evidence/manifest.json](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/release-evidence/manifest.json) (17 项文件 SHA-256 独立校验 100% 匹配)
  - [release-evidence/DX/install-smoke.md](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/release-evidence/DX/install-smoke.md) & [release-evidence/QA/execution-matrix.json](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/release-evidence/QA/execution-matrix.json) (`linux-wheel-matrix` 诚实标注 `NOT_EXECUTED_LOCAL (CI-only)`)

---

## 16. V0.4 Batch 3 Final Sign-Off Decision

- **Batch 3 (`CG-401`, `CG-402`, `CG-403`, `CG-404`, `CG-405`, `CG-306 16/16 Closure`)**: **APPROVED** — `281 passed`, `ruff` 全绿，16/16 Golden 用例 (`T01`–`T16`) 全部 `SUPPORTED` (`0 KNOWN_GAP`)，所有发布证据 SHA-256 与脱敏审计通过，唯一未本地执行项为 `linux-wheel-matrix` (`NOT_EXECUTED_LOCAL (CI-only)`)。

---

# Batch 4 Independent QA Sign-Off (`V0.5` / `V0.6`: CG-501 / CG-503 / CG-601 / CG-603 + CG-502/504/602 Dispositions)

- **Reviewer**: `qa-independent` (独立 QA / 领域标注)
- **Date**: 2026-12-30
- **Independent Verification Commands**:
  - `.venv\Scripts\pytest.exe -q` -> **302 passed in 11.02s** (0 failed, 0 skipped, 0 deselected)
  - `.venv\Scripts\ruff.exe check .` -> **All checks passed!**
  - `.venv\Scripts\ruff.exe format --check .` -> **76 files already formatted**

---

## 17. 工单签收：CG-501（10 分钟快速上手、90 秒演示脚本与 CLI 接入）

- **Status**: `SIGNED_OFF`
- **Owner**: `arch-release`
- **Verified Artifacts**:
  - [docs/quickstart-10min.md](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/docs/quickstart-10min.md) & [docs/quickstart-10min.zh-CN.md](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/docs/quickstart-10min.zh-CN.md)
  - [scripts/demo_90s.py](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/scripts/demo_90s.py)
  - [README.md](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/README.md) & [README.zh-CN.md](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/README.zh-CN.md)
  - [release-evidence/DX/performance.csv](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/release-evidence/DX/performance.csv) (5 行实测记录，`peak_rss_kib` 最高 `479800.0` > 0，覆盖 `1000`/`10000`/`100000` 行及 `BUDGET_EXHAUSTED`，零 `C:\Users\1` 本机路径)
  - [release-evidence/manifest.json](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/release-evidence/manifest.json) (20 项文件 SHA-256 独立校验 100% 匹配)

---

## 18. 工单签收：CG-503（静态脱敏 HTML 复核视图）

- **Status**: `SIGNED_OFF`
- **Owner**: `arch-release`
- **Verified Artifacts**:
  - [cncgate/reporters/html_viewer.py](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/cncgate/reporters/html_viewer.py) (`render_batch_html`)
  - [cncgate/batch.py](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/cncgate/batch.py) (`--html`) & [cncgate/cli.py](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/cncgate/cli.py) (`cncgate view`)
  - Independent Audit: 零 `<script` 标签、零 `http://`/`https://` 外部资源链接、严格使用 `html.escape`、保留四轴独立展示与中性 `PASS_SCOPE_ONLY` 语义。

---

## 19. 工单签收：CG-601（内置规则注册表 — 双 Pack）

- **Status**: `SIGNED_OFF`
- **Owner**: `kernel-docs`
- **Verified Artifacts**:
  - [cncgate/rules/registry.py](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/cncgate/rules/registry.py) (`RuleSpec`, `RulePack`, `RuleRegistry`, `get_default_registry`, `format_rules_catalog`)
  - [cncgate/cli.py](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/cncgate/cli.py) (`cncgate rules [--format text|json]`)
  - [tests/test_cg601_cg603_registry_index.py](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/tests/test_cg601_cg603_registry_index.py)
  - Independent Audit: 对照 `cncgate/rules/engine.py` 全部 23 个 `ERR_*`/`WARN_*` 规则 ID，100% 注册于 2 个独立内置 Pack（`cncgate.core.geometry_travel` 与 `cncgate.core.machining_modal`）。

---

## 20. 工单签收：CG-603（多工具独立证据索引）

- **Status**: `SIGNED_OFF`
- **Owner**: `kernel-docs`
- **Verified Artifacts**:
  - [cncgate/evidence_index.py](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/cncgate/evidence_index.py) (`ToolEvidenceEntry`, `SharedEvidenceIndex`, `validate_shared_evidence_index`, `build_shared_evidence_index`)
  - [docs/adr/ADR-04-shared-evidence-index.md](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/docs/adr/ADR-04-shared-evidence-index.md)
  - Independent Audit: 实测失败关闭拦截 `overall_green`/`unified_verdict`/`machine_approved` 等统一绿灯键、`raw_gcode`/`raw_line` 源码键、绝对/UNC/`..` 路径及非法 SHA-256。

---

## 21. 诚实处置说明：CG-502、CG-504 与 CG-602

- **CG-502 & CG-504 (外部人工盲测协议与评分工具)**: `READY_FOR_REAL_TRIAL — awaiting external human users; not simulated`
  - 已核验 [docs/trial-protocol.md](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/docs/trial-protocol.md)、[examples/v05-trial-kit/scoring-template.csv](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/examples/v05-trial-kit/scoring-template.csv) 及 [scripts/score_trial.py](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/scripts/score_trial.py)（对空白模板运行返回 `INSUFFICIENT_DATA`，零伪造外部人工试验数据）。
- **CG-602 (第三方外部规则插件加载)**: `DEFERRED_BY_POLICY — pending real external maintainer demand`
  - 依 [ADR-04-shared-evidence-index.md](file:///c:/Users/1/Downloads/牛马工作/cnc-gate/docs/adr/ADR-04-shared-evidence-index.md) 明确延后至 V0.5 外部试用确认真实外部维护者需求后再行评估。

---

## 22. Batch 4 Final Sign-Off Decision

- **Batch 4 (`CG-501`, `CG-503`, `CG-601`, `CG-603`, plus `CG-502/504` ready-for-trial & `CG-602` deferred)**: **APPROVED** — `302 passed`, `ruff` 全绿，20/20 清单哈希匹配，`linux-wheel-matrix` 诚实保留为 `NOT_EXECUTED_LOCAL (CI-only)`。
