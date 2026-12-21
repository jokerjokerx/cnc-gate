# Review two counts-only reports offline / 离线审查两份计数报告

A reviewer needs only the two JSON archives and a compatible `cncgate` install, not the
program or its configuration. Install the [v0.2.1 wheel](https://github.com/jokerjokerx/cnc-gate/releases/tag/v0.2.1): `cncgate compare --help`
must list `--increases-only` and `--out`. The published v0.2.0 wheel has neither option.

审查者只需要两份 JSON 和兼容的 `cncgate`，不需要程序或配置。请安装 [v0.2.1 wheel](https://github.com/jokerjokerx/cnc-gate/releases/tag/v0.2.1)；用 `cncgate compare --help` 确认有 `--increases-only` 和 `--out`。已发布的
v0.2.0 wheel 不含这两个选项。

## Try it / 复现

Save [baseline.json](../examples/report-review/baseline.json?raw=1) and
[candidate.json](../examples/report-review/candidate.json?raw=1) in an empty folder
and run the command there. These are hand-written synthetic archives with placeholder
settings metadata, not reports from an actual program.

把 [baseline.json](../examples/report-review/baseline.json?raw=1) 和
[candidate.json](../examples/report-review/candidate.json?raw=1) 保存到一个空目录并在那里运行。
这两份归档是手写的合成示例，配置信息是占位值，不对应任何实际程序。

```bash
cncgate compare baseline.json candidate.json --require-provenance --increases-only --format json --out review.json
```

Both inputs record **3 errors**, but the command exits **1** and writes `review.json`
with `has_increases: true` and these two rows. Neither input is changed.

两份输入都记录 **3 个错误**，但命令退出 **1**，并写入 `review.json`：
`has_increases: true`，以及下列两项。输入文件都保持不变。

| Rule / 规则 | Before / 基线 | After / 候选 | Meaning / 含义 |
| --- | ---: | ---: | --- |
| `ERR_UNKNOWN_GCODE` | 1 | 2 | Existing rule count rose / 已有规则计数上升 |
| `ERR_UNPARSED_TOKEN` | 0 | 1 | Pair absent in baseline / 基线无该严重等级和规则组合 |

The decrease `ERR_DUPLICATE_WORD: 2 → 0` is intentionally hidden. Omit `--increases-only` and
use a different output filename to inspect it. For a real handoff, share only the two
[counts-only JSON exports](../README.md#share-a-smaller-comparison-report) with matching recorded settings,
and use a fresh output path for each review. Exit 0 means no counts increased; exit 2 means no
new result was saved. If the recorded settings differ, keep the old pair intact. To migrate from 0.2.0 to 0.2.1, regenerate **both** reports from their original inputs using the same new checker and settings; do not edit the recorded versions. Matching metadata is not authentication and the counts do not identify individual findings.

`ERR_DUPLICATE_WORD: 2 → 0` 是减少项，因此被隐藏。要看完整变化，请去掉
`--increases-only` 并换一个输出文件名。正式交接只需分享两份检查条件一致的
[精简 JSON 报告](../README.zh-CN.md#分享精简的对比报告)，每次审查使用新的输出路径。
退出 0 表示没有计数增加，退出 2 表示没有保存本次结果。如果检查条件不一致，保留原归档。由 0.2.0 升级至 0.2.1 时，请用新版本和相同配置从各自原始输入重新生成**两份**报告，不要修改记录的版本号。
来源字段一致不证明真伪，计数不指明具体是哪条诊断发生了变化。
