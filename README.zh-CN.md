# CNC-Gate · 数控 G 代码静态检查

[English](README.md) · [版本下载](https://github.com/jokerjokerx/cnc-gate/releases) · [能力矩阵](docs/capability-matrix.md) · [反馈漏检或误报](https://github.com/jokerjokerx/cnc-gate/issues/new/choose)

**起点和终点都在 X390，为什么仍然会超程？** [示例程序](examples/arc_overtravel.nc)从 (390, −20) 逆时针走半圆到 (390, 20)，途中经过 (410, 0)。示例配置的 X 上限是 400 毫米，因此第 5 行超程 10 毫米。

![圆弧中点超出 X 轴限位 10 毫米](docs/arc-limit.svg)

> [!WARNING]
> 示例仅用于静态测试，严禁上机。检查通过不能证明加工安全。请结合目标控制器、刀具、夹具、工件及真实偏移独立验证。

## 本地复现

使用 Python 3.11 或以上版本。命令行核心无需第三方运行时依赖。

```bash
git clone https://github.com/jokerjokerx/cnc-gate.git
cd cnc-gate
python -m pip install .
cncgate check examples/arc_overtravel.nc --dialect linuxcnc
```

最后一条命令故意触发诊断，预期退出 **1**；设置遇错即停的脚本应把它单独执行。第 5 行应出现 `ERR_SOFT_LIMIT_EXCEEDED`，最大 X 为 410。

| 示例 | 预期结果 |
|---|---|
| [常规检查](examples/safe_part.nc) | 0 错误、0 警告 |
| [多项错误](examples/unsafe_part.nc) | 5 错误、2 警告 |

## 接入工作流

```bash
cncgate check examples/safe_part.nc --format json
cncgate check examples/unsafe_part.nc --config .cncgate.toml --format sarif --out report.sarif
```

程序文件使用 UTF-8，文件开头可以带一个 BOM；非法 UTF-8 字节仍会导致读取失败。 0.2.1 版在终端编码无法表示某个字符时会使用转义：JSON 和 SARIF 解析后内容不变，纯文本用转义显示不能表示的字符；`--out` 仍写 UTF‑8。

0.2.1 版会在目标目录先写入完整报告，再替换 `--out` 指定的文件。因此写入失败不会截断旧报告；普通软链接保留并更新其目标，替换普通硬链接的报告名不会改写其他链接。输入文件与配置文件的任何别名仍不能用作报告目的地。

第二条会写出用于代码扫描平台的 SARIF 报告，并按预期退出 **1**。对 `check` 而言，**0** 表示当前配置的静态检查没有诊断，不是安全认证；**1** 既可能是报告有错误，也可能是输入、配置或写出失败；**2** 可能是报告里只有警告，也可能是命令参数无效、没有生成报告。CI 应保留标准错误，并在比较前[核对本次运行生成的报告](docs/ci-report-comparison.md)，不能仅凭退出码判断。SARIF 不能当作 `compare` 的输入。

若需 MCP，可另行启动：

```bash
python -m pip install ".[mcp]"
cncgate-mcp
```

MCP 通过标准输入输出提供 `validate`、`simulate_trace` 和 `suggest_fix`，分别用于静态诊断、汇总模拟估算和查看指定行建议。MCP 模式通过预注册的 `profile_id`（默认 `builtin_example`）选择配置，禁用直接传入 `config_path`（返回 `ERR_MCP_CONFIG_PATH_FORBIDDEN`）以防止本地路径探测；仅连接可信客户端。CLI `check` 现支持可选 `--report-version 2`（输出 `run_status`、`gate_decision`、`coverage` 等）和 `--require-profile`（要求显式或当前目录 `.cncgate.toml`）；`compare --match findings` 支持对完整报告做归一化锚点级对比；`cncgate batch <manifest.toml> --out-dir <dir>` 支持有界项目清单批量静态检查与策略门控（参见 `docs/ci-batch-policy.md`）；`cncgate rules` 可列出内置规则包，`cncgate view <index.json> --out <review.html>` 可生成离线无脚本 HTML 审阅视图。另见 [10 分钟离线快速上手](docs/quickstart-10min.zh-CN.md) 与 [试点评估协议](docs/trial-protocol.md)。

### 比较修改前后的两份报告

> **0.3.0rc1 本地候选**：公开仓库的徽章不代表此未发布构建已通过。使用[候选版快速上手](docs/quickstart-10min.zh-CN.md)；证据和隐私限制见 [release-evidence](docs/release-evidence.md) 与 [privacy](docs/privacy.md)。

**五分钟走通报告流程（需 0.2.0 或更新版本）。** 原版 v0.1.0 不包含 `profile`、`compare`。按上面步骤从源码安装，或安装 [v0.2.1 的 wheel](https://github.com/jokerjokerx/cnc-gate/releases/tag/v0.2.1)。在仓库根目录执行以下命令，预览配置并在 Git 忽略的 `build/` 下生成、比较两份 JSON 报告。不会修改输入文件。

```bash
cncgate profile
cncgate check examples/safe_part.nc --format json --out build/quickstart/baseline.json
cncgate check examples/safe_part.nc --format json --out build/quickstart/candidate.json
cncgate compare build/quickstart/baseline.json build/quickstart/candidate.json --require-provenance --format json
```

四条命令都应退出 **0**。这里故意用同一个仓库示例跑两次作为对照，预期结果是 `{"has_increases": false, "changes": []}`。实际审查时，把旧版程序的报告存为 baseline，新版存为 candidate，保持检查条件一致。

对同一程序的两个修订版，用 `check --format json` 分别生成报告。比较只读报告，按严重等级和规则编号统计差值，不受行号、诊断顺序或文字变化影响。例如，`ERROR ERR_UNKNOWN_GCODE: 0 -> 2 (+2)` 表示该规则多报了两个错误。

新 CLI 报告的 `provenance` 字段包含工具声明的版本、实际方言（含命令行覆盖）、配置单位和解析后配置的 SHA-256 指纹。指纹包含默认值，不受 TOML 注释、空白、键顺序或存放路径影响；这个字段不写入文件路径和完整配置。它不验证报告真伪、程序身份或具体代码修订，更不是上机安全证明。

- **0**：没有规则计数增加。数量一样也可能是不同的问题。
- **1**：至少一项增加，即使其他项减少。
- **2**：报告无效、无法读取，或两份报告记录的版本、方言、单位、配置指纹不一致。不输出差值，请用相同条件重新检查。
- 旧报告没有来源字段时仍可比较；标准错误会说明哪份报告来源未知，不影响标准输出和原来的计数退出码。
- 用 `check --out` 可直接保存 UTF-8 JSON。0.2.1 版也能比较带字节顺序标记（BOM）的 UTF-16 小端或大端归档，例如 PowerShell 用 `Out-File -Encoding Unicode` 保存的报告。已发布的 v0.2.0 只读取 UTF-8 报告（可带 BOM）。
- 0.2.1 版在普通及严格比较中都会拒绝有重复键的存档 JSON，退出 **2**；请重新生成报告。没有歧义的旧报告仍按上面的规则处理。

若 CI **只接受双方都有且一致的检查条件**，运行
`cncgate compare baseline.json candidate.json --require-provenance --format json`。
任一方缺少来源时退出 **2**，不输出差值，并在标准错误指明是基线还是候选报告缺失；用相同版本和配置重新生成对应报告即可。严格模式下，如报告带 `summary.exit_code`，它还必须是与诊断一致的整数（有错误为 1，否则仅警告为 2，无诊断为 0）；值矛盾或类型错误同样退出 2。缺少该字段本身不是错误。默认的计数比较不变。这些核对不证明报告真伪、程序身份或上机安全。

如果 CI 只想展示计数增加项，0.2.1 版可运行
`cncgate compare baseline.json candidate.json --require-provenance --increases-only --format json`。
`changes` 只列正差值：`before: 0` 指基线里没有这一「严重等级 + 规则编号」组合，
`before > 0` 指已有组合的计数上升。两者都不能指出具体哪条诊断是新的。
JSON 字段、来源核对和退出码不变；去掉这个选项也会显示减少项。已发布的 v0.2.0 不含此选项。

0.2.1 版可以直接把差值保存为文件，不需要 shell 重定向：

```bash
cncgate compare baseline.json candidate.json --require-provenance --format json --out build/comparison.json
```

`--out` 写入 UTF-8 文件，不输出到标准输出，且不会覆盖任何一个输入报告，包括符号链接或硬链接指向同一文件的情况。
退出 **1** 仍表示已保存差值且有计数增加；输出失败也退出 **2**，原有结果文件不变。
CI 每次应使用新路径，避免把旧结果误当成本次输出。已发布的 v0.2.0 不支持 `compare --out`。

### 分享精简的对比报告

[用两份归档走一遍离线审查](docs/offline-review-handoff.md)，不需要程序或配置。

旧 v1 报告支持仅输出计数的 JSON（仅比较计数变化，不证明完整执行、覆盖率或诊断身份）：

```bash
cncgate check program.nc --format json --counts-only --out shareable-counts.json
```

精简报告去掉源码、诊断文字、行号、路径、坐标和状态快照，保留计数、严重级别、规则编号、检查退出码，以及工具版本、方言、单位和配置指纹。检查条件匹配时，可与普通 JSON 做严格比较。它不等同于匿名化，分享前仍应核对保留的信息；普通 JSON 和 SARIF 可能含源码或路径。`--counts-only` 只能配合 `--format json`，格式组合无效时退出 2，不写报告。新 v2 脱敏摘要还会去掉配置、输入、包源码指纹及私有 profile ID，不能作为严格比较的完整本地报告。脱敏不等于匿名化。

### 不提供程序，先核对配置

0.2.0 或更新版本可运行：

```bash
cncgate profile
cncgate profile --config .cncgate.toml --dialect grbl --format json
```

`source` 为 `explicit` 表示使用指定文件，`working_directory` 表示自动读取**当前目录**的 `.cncgate.toml`，`builtin_example` 表示未读取配置文件，仅使用内置示例。指定的文件不存在或配置无效时，不会回退到示例。0.2.1 版还会拒绝断开的配置链接（已发布的 v0.2.0 尚不包含此修复）。`profile` 退出 **2**，`check` 退出 **1**，不会生成新报告；成功预览退出 **0**。输出只显示生效的方言、单位、规则开关和与检查报告一致的来源指纹，不显示路径和原始机床参数。配置文件里没写的项仍继承示例默认值；这不是设备校验，不会连接机床。

## 适用范围

- 完整功能边界、前置条件与未建模域清单见[能力矩阵](docs/capability-matrix.md)及机器可读清单 [capability.csv](docs/capability.csv)。
- 默认读取当前目录的 [.cncgate.toml](.cncgate.toml)。请先核验机床限位、安全高度、参考点、刀具和工件偏移。
- 五种方言共享同一已验证子集（各方言少量语法差异见能力矩阵），未完整模拟各控制器，不构成控制器等效性保证。支持圆弧极值、旋转轴限位、G92 偏移、G28 中间点和 G17 平面下、限定条件内的 G81/G82/G83 循环等检查。
- G43 查表、G54.1、G84 至 G89、G93、G95 等未建模指令会报错；夹具/毛坯/3D 碰撞体、控制器宏与表达式、加减速动力学、精确刀补轨迹与任意 M 代码均未建模。详见[能力矩阵](docs/capability-matrix.md)与[模拟范围](README.md#simulation-scope)。
- 英文主页上的 M8ven 徽章仅反映第三方目录元数据，不构成质量、碰撞检测或上机安全认证。
- 反馈问题时请提供脱敏的最小示例、方言、相关配置和预期坐标，不要上传生产图纸或客户程序。

## MCP 与隐私

MCP 通过本地 stdio 与调用端通信。提供程序的调用端可获知原文和工具响应；如接入云端模型，处理与保留取决于对应客户端和服务。CNC-Gate 不提供托管认证、限流或数据保留服务。详见[隐私政策](docs/privacy.md)；提交任何报告前，请人工核对保留字段。

候选版工件和实测记录请遵循[发布证据流程](docs/release-evidence.md)，不要用历史签收代替新版本证据。
