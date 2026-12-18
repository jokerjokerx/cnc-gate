> 早期设计草案，仅供了解设计背景。当前支持范围、示例和限制以 [README](README.md#simulation-scope) 和测试为准。

# CNC-Gate 工程指南与工作文档 (Engineering Guide & MCP Spec)

> **项目定位**：CAM 后处理无头 CLI 数控 G-code 静态安全、刀补与行程校验器（支持 Fanuc / Siemens 840D / Haas / LinuxCNC / Grbl 多方言），并内置标准 MCP Server 接口供 AI 编程/CAM 助手安全调用。

---

## 1. 真实制造痛点与核心安全目标

### 1.1 行业痛点
1. **后处理方言差异导致撞机**：CAM 软件（UG/NX、Mastercam、Fusion 360）导出的 G-code 常因后处理器配置不当，出现 `G28 G91 Z0` 漏写 `G91`、模态未复位（`G90/G91`、`G40/G49/G80`）或主轴未启动即快速下刀（`G00 Z-`）等致命错误。
2. **重型商业仿真软件难以自动化**：Vericut 等商业仿真软件授权昂贵、依赖 GUI，无法嵌入 Git CI/CD 或本地自动化脚本进行秒级批量拦截。
3. **AI 生成 G-code 的幻觉风险**：越来越多工程师尝试用大模型生成或修改 G-code，但缺乏确定性的物理/模态门禁校验。

### 1.2 核心安全目标
- **防撞机（Anti-Collision）**：检测快速移动（`G00`）时 Z 轴是否低于安全高度（Safe Z），以及换刀（`M06`）前是否回到安全换刀点。
- **防超程（Over-Travel）**：追踪绝对/增量坐标（`G90/G91`）与工件坐标系（`G54-G59`），校验 X/Y/Z/A/B 轴是否超出机床软限位。
- **防刀补干涉（Cutter Comp）**：校验 `G41/G42` 启用与 `G40` 取消时的切入/切出矢量、最小圆弧半径与刀具半径匹配关系，防止过切或报警。
- **防断刀（Tool Breakage）**：检测主轴未开启（`M03/M04`）或转速为 0 时的 `G01/G02/G03` 切削进给，以及冷却液（`M08`）缺失策略。

---

## 2. 总体架构与无头状态机引擎

```text
cncgate/
├── dialects/        # 方言解析器 (Fanuc, Siemens 840D, Haas, LinuxCNC, Grbl)
├── state_machine/   # 模态状态机 (G90/91, G17/18/19, G40/41/42, G54-59, T/H/D, S/F/M)
├── rules/           # 安全校验规则引擎 (行程软限位、Safe-Z、刀补、主轴/换刀门禁)
├── reporters/       # JSON / SARIF / 终端高亮 / 修复建议输出
├── cli.py           # 无头 CLI 入口
└── mcp_server.py    # 轻量 MCP Server (stdio / SSE)
```

### 核心数据流
`G-code 文本` → `方言词法/语法解析 (AST)` → `逐行模态状态机推演` → `几何/运动轨迹边界与规则校验` → `诊断报告 (JSON/SARIF/CLI)`

---

## 3. 核心校验规则与算法细节

1. **模态状态机追踪（Modal State Machine）**：
   - 维护完整模态组：运动模式（`G00/G01/G02/G03`）、坐标模式（`G90/G91`）、平面选择（`G17/G18/G19`）、单位（`G20/G21`）、刀补（`G40/G41/G42`）、长度补偿（`G43/G49`）、固定循环（`G80-G89`）、主轴（`M03/M04/M05`）、当前刀具与偏置（`T/H/D`）。
2. **G41/G42 刀补干涉与退刀检查**：
   - 启用 `G41/G42` 时必须处于 `G00` 或 `G01` 线性切入，禁止在 `G02/G03` 圆弧段直接开启或取消刀补。
   - 若圆弧指令（`G02/G03`）的内凹半径 $R < R_{\text{tool}}$（刀具半径），立即触发 `ERR_CUTTER_COMP_INTERFERENCE` 过切报警。
3. **软限位与行程边界校验**：
   - 将所有局部坐标结合当前 `G54-G59` 偏置与 `G90/G91` 增量换算为机床坐标系（MCS）或工件包络，校验 `X_min <= X <= X_max`、`Y_min <= Y <= Y_max`、`Z_min <= Z <= Z_max`。
4. **G00 快速移动与 Safe-Z 检查**：
   - 当 `Z < safe_z` 时若发生跨区域 `G00` 水平移动（$\Delta X \neq 0$ 或 $\Delta Y \neq 0$），触发 `WARN_RAPID_BELOW_SAFE_Z`。
5. **换刀与主轴安全门禁**：
   - `M06` 换刀前必须先执行 `M05`（主轴停）与 `G40/G49/G80` 复位，且 Z 轴位于安全换刀高度。
   - `G01/G02/G03` 切削前必须已执行 `M03/M04` 且 `S > 0`、`F > 0`。

---

## 4. CLI 规范与 `.cncgate.toml` 配置

### 4.1 CLI 命令
```bash
cncgate check part_01.nc --dialect siemens840d --config .cncgate.toml --format json --out report.json
```
- 退出码：`0`（通过）、`1`（存在 Error 级阻断）、`2`（仅存在 Warning）。

### 4.2 `.cncgate.toml` 示例
```toml
[machine]
dialect = "siemens840d" # fanuc | siemens840d | haas | linuxcnc | grbl
units = "mm"
safe_z = 50.0

[limits]
x = [-400.0, 400.0]
y = [-250.0, 250.0]
z = [-300.0, 50.0]

[tools]
# 刀具号 -> 半径 (mm)
T1 = 5.0
T2 = 3.0

[rules]
require_coolant_on_cut = true
strict_cutter_comp = true
```

---

## 5. MCP Server 集成方案

`cnc-gate` 内置标准 MCP Server（基于 Python `mcp` SDK），暴露以下 3 个核心工具，供 AI 编程助手或 CAM Agent 安全调用：

1. **`cncgate_validate`**：输入 `gcode` 字符串、`dialect` 与可选 `config_path`，返回结构化错误列表（行号、规则 ID、严重级别、当前模态快照）。
2. **`cncgate_simulate_trace`**：输入 `gcode`，返回关键节点坐标包络（`min/max X,Y,Z`）、总切削时间估算、换刀清单与模态状态摘要。
3. **`cncgate_suggest_fix`**：针对特定行号的安全告警（如漏写 `G91`、未开主轴 `M03`），返回确定性的修复补丁建议（不直接盲目改写，由人类或上层 Agent 确认）。

---

## 6. 2 周 MVP 开发路线图与测试集

- **Week 1**：完成 `Fanuc` 与 `Siemens 840D` 基础词法解析、模态状态机引擎、软限位与主轴/Safe-Z 核心规则，跑通 CLI。
- **Week 2**：完成 `G41/G42` 刀补几何校验、SARIF/JSON 报告输出、MCP Server 封装，并构建 **15 个典型撞机/超程/刀补错误样本测试集**（含正样本与负样本）进行回归验证。
