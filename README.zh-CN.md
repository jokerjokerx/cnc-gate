# CNC-Gate · 数控 G 代码静态检查

[English](README.md) · [版本下载](https://github.com/jokerjokerx/cnc-gate/releases) · [反馈漏检或误报](https://github.com/jokerjokerx/cnc-gate/issues/new/choose)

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

第 5 行应出现 `ERR_SOFT_LIMIT_EXCEEDED`，最大 X 为 410。退出码 0 表示未发现问题，1 表示有错误或执行失败，2 表示仅有警告。

| 示例 | 预期结果 |
|---|---|
| [常规检查](examples/safe_part.nc) | 0 错误、0 警告 |
| [多项错误](examples/unsafe_part.nc) | 5 错误、2 警告 |

## 接入工作流

```bash
cncgate check examples/safe_part.nc --format json
cncgate check examples/unsafe_part.nc --config .cncgate.toml --format sarif --out report.sarif
python -m pip install ".[mcp]"
cncgate-mcp
```

MCP 通过标准输入输出提供 `validate`、`simulate_trace` 和 `suggest_fix`，分别用于诊断、汇总模拟结果和查看指定行建议。仅连接可信客户端。

### 比较修改前后的两份报告

```bash
cncgate compare baseline.json candidate.json
cncgate compare baseline.json candidate.json --format json
```

两份报告都用 `check --format json` 生成；请使用同一程序、配置、方言和工具版本。报告没有记录这些来源，工具不能代为核验。比较只读报告，按严重等级和规则编号统计差值，不受行号、诊断顺序或消息文字变化影响。例如，`ERROR ERR_UNKNOWN_GCODE: 0 -> 2 (+2)` 表示该规则多报了两个错误。退出码 **0** 表示没有规则计数增加，**1** 表示至少一项增加（即使其他项减少），**2** 表示报告无法读取、格式无效或计数不一致。相同数量可能对应不同位置或问题；计数持平不代表检查通过，更不能证明可以安全上机。

## 适用范围

- 默认读取当前目录的 [.cncgate.toml](.cncgate.toml)。请先核验机床限位、安全高度、参考点、刀具和工件偏移。
- 五种方言共享部分语义，未完整模拟各控制器。支持圆弧极值、旋转轴限位、G92 偏移、G28 中间点和 G17 平面下的 G81 等检查。
- G43 查表、G54.1、G82 至 G89、G93、G95 等未建模指令会报错。详见[模拟范围](README.md#simulation-scope)。
- 反馈问题时请提供脱敏的最小示例、方言、相关配置和预期坐标，不要上传生产图纸或客户程序。
