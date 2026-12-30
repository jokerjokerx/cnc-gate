# 10 分钟离线快速上手 · 0.3.0rc1

> 这是本地候选版，不代表已发布新版 GitHub Release。CNC-Gate 仅做声明范围内的静态检查。示例均为合成软件测试夹具，**禁止发给机床运行**。

## 1. 校验与安装

先进入交付的证据目录（包含 `SHA256SUMS` 和 `artifacts/`）：

```sh
sha256sum -c SHA256SUMS
python -m pip install --no-index --no-deps ./artifacts/cnc_gate-0.3.0rc1-py3-none-any.whl
cncgate --version
```

Windows 可运行 `Get-FileHash -Algorithm SHA256 -LiteralPath .\artifacts\cnc_gate-0.3.0rc1-py3-none-any.whl`，核对 SHA256SUMS 对应条目。CLI 无运行时依赖，可选 MCP 需要其 SDK。以下步骤在匹配的源代码目录或解压的源码包内运行。

## 2. 检查合成样例

```sh
cncgate check examples/safe_part.nc --format json --report-version 2
cncgate check examples/unsafe_part.nc --format json --report-version 2 --counts-only
cncgate check examples/arc_overtravel.nc --dialect linuxcnc --format sarif
```

第一项退出 0，为已声明静态范围内的完整检查通过。后二项故意含诊断，退出 1。原始文件超过 2,000,000 字节上限（不计 UTF-8 BOM）或无法读取/解码时，在文件入口拒绝（退出 1、标准错误明确提示、不产生新报告、不覆盖原输出）。已成功读入的文本若触发核心行数、诊断数量或累计诊断文本预算，则给出不通过的分析结果，Report v2 明示 `BUDGET_EXHAUSTED`。

## 3. 实际对比演示

```sh
python scripts/demo_90s.py
```

只使用内置合成样例。两边诊断数量相同，在同版检查器、同一配置下仍可发现 1 条新诊断及 1 条消除的旧诊断。历史 0.2.1 JSON 独立保留，不能改版本或哈希骗过严格比较。必须用同版检查器及同一配置重新生成真实报告。旧版默认计数比较只报告计数变化，退出 0 不证明执行成功、覆盖完整或诊断没有替换。

## 4. 批量与脱敏审阅

请使用新建或空的输出目录：

```sh
cncgate batch examples/v04-trial-project/project.toml --out-dir build/trial-out-rc1 --match findings --require-provenance --policy examples/v04-trial-project/policy.toml --redacted --html build/trial-out-rc1/review.html
```

两个合成用例故意得到整体 `FAIL_FINDINGS`（退出 1），分别为静态范围内通过的用例与诊断变化用例。打开 `build/trial-out-rc1/review.html`、`review-summary.md`、`redacted-index.json`。脱敏模式在内存中比较完整本地证据，输出仅汇总及本次用例序号，不附原始程序、客户路径标签及配置指纹。不能同时使用 SARIF 输出。汇总并非匿名数据，对外分享前仍须检查实物。

## 5. 独立证据解读

运行状态、诊断、分析覆盖、软件策略结论必须分开。`PARTIAL`、未知或自相矛盾覆盖、缺少比较证据、失败/预算耗尽均不能经宽松策略变成 `PASS_SCOPE_ONLY`。此结论只代表已声明软件门控范围，不代表真实机床安全、控制器等价性或物理防碰撞放行。
