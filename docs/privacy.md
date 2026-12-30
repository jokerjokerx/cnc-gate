# CNC-Gate privacy policy (local CLI and stdio MCP)

## Data handled by the software

CNC-Gate is a local open-source tool. The CLI reads supplied G-code and the effective configuration, analyzes them in its process, and returns diagnostics. It can write reports, batch results, or review artifacts to destinations chosen by the caller. Those artifacts may contain program fragments, coordinates, tool/state information, profile identifiers, path information, findings, and configuration fingerprints. This project does not provide a hosted analysis endpoint, require an analysis account, or implement telemetry or an upload of analysis inputs. Installing Python dependencies, accessing GitHub, or using a separate client is outside that analysis boundary.

The optional MCP server requires its Python SDK; the zero-runtime-dependency claim is for the CLI. The declared supported install range is `mcp>=1.30.0,<3`. Targeted development checks exercised SDK 1.30.0 and 2.4.1; this is not a claim that every intervening SDK release has been tested. The integrated candidate's evidence records the exact SDK used.

The optional MCP server communicates with its connected client over stdio when started using the documented local entry point. The client sends the supplied program text, dialect and profile identifier. The current three MCP tools omit raw program lines, modal snapshots, free-form diagnostic text, arbitrary extra fields and input paths from their default responses. They retain documented static calculation results (such as coordinates, tool numbers, timing), public build/dialect/unit labels, and the profile identifier only when explicitly selected or publicly built in. They do not return configuration, input, or package-source fingerprints; a host's custom default alias is omitted. Full local v2 reports retain private provenance for authorized inspection. These can be sensitive. The client necessarily sees the data it sends and receives. A client may relay it to a remote model/service or keep its own transcripts and logs. CNC-Gate cannot control those services or promise their deletion/retention terms. Avoid sending confidential programs to an unapproved client; check its own privacy and retention settings before connecting it.

Registered MCP profiles are supplied by the host; arbitrary `config_path` access is not supported in MCP calls. The documented stdio entry point is intended for a trusted local client. CNC-Gate does not provide a hosted authentication system, tenant isolation, an HTTP request-rate limit, or a managed audit-log/retention service. Analysis budget limits are not authentication or multi-tenant rate limiting.

## Storage and sharing

The caller controls filesystem permissions, output paths, backups, logs and destruction of local artifacts. CNC-Gate has no hosted user-account storage from which it can erase copies. Full JSON/SARIF, finding-level reports, batch and HTML/index outputs must be treated as potentially confidential until reviewed.

Legacy v1 counts-only output retains configured provenance, including the configuration fingerprint. Report v2 redacted summaries instead omit the profile identifier, configuration/input/package fingerprints, detailed coverage locations and raw diagnostic fields; redacted batch output uses synthetic per-run case labels and does not emit SARIF. Public build labels, aggregate line/rule counts and results can still disclose information. The summaries are not interchangeable with full-provenance evidence and strict comparison requires full local v2 reports. A fingerprint may allow correlation; it is not anonymization. Before sharing, inspect the exact serialized output, remove identifying labels and paths, and share only the data authorized by the owner. Do not upload full customer programs or confidential manufacturing data to an issue, directory listing, or demonstration.

For questions about these local software behaviors or to report an unintended data disclosure, use the [project's public issue tracker](https://github.com/jokerjokerx/cnc-gate/issues) with a synthetic minimal reproduction and no confidential inputs.

---

## 中文摘要

CNC-Gate 是本地静态检查工具，不提供托管分析接口、账号、分析输入遥测或自动上传。CLI 读取程序及配置，按调用者指定位置输出报告。本地 MCP 入口通过 stdio 传递程序和响应，当前三工具默认不返回原始程序行、模态快照和自由诊断文字；仍保留坐标、工具、估算、公开标签及明确选择的配置别名，可能敏感；不返回配置/输入/包源码指纹，隐藏未显式请求的私有默认别名；调用端如转交云模型，保存与传输行为由调用端和服务决定，CNC-Gate 无法控制。MCP 不允许任意 `config_path`，但不具备托管认证、租户隔离、请求限流或数据保留服务。分析预算不能替代这些服务。

本地报告由调用者负责文件权限、保存、备份、删除与分享审查。旧 v1 精简报告保留配置指纹；v2 脱敏摘要删除配置、输入、包源码指纹及原始客户标识，批量脱敏使用本次用例序号且不输出 SARIF。所有精简报告均非匿名化。请勿上传客户原始 NC、设计数据及其他机密；公开问题一律使用经授权的合成最小样例。
