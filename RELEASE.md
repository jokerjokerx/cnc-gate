## CNC-Gate v0.2.1

Compare two saved reports offline, even when their overall error totals are equal.

- `cncgate compare baseline.json candidate.json --require-provenance --increases-only --format json --out review.json` saves only growing rule counts; it refuses to overwrite either input. Exit 1 means at least one count increased, not a failed write.
- `check --format json --counts-only` exports shareable counts and settings without source lines, positions, or paths. Review the retained fields before sharing.
- `compare` reads BOM-marked UTF-16 and rejects duplicate JSON keys. A failed report write preserves the previous output.

**Install:** download `cnc_gate-0.2.1-py3-none-any.whl` from Assets, verify it against `SHA256SUMS`, then run `python -m pip install --no-index --no-deps ./cnc_gate-0.2.1-py3-none-any.whl`. Python 3.11+; no runtime dependency for the CLI. `cncgate --version` should print `cncgate 0.2.1`.

**Archive migration / 归档迁移:** comparisons between reports recording different checker versions exit **2**, even outside strict mode. Preserve old pairs. To compare after upgrading, regenerate both reports with the same new checker and settings. 保留旧归档，升级后用同一新版本和相同配置重新生成两份报告，不要改写来源字段。

[Two-file example / 双报告示例](https://github.com/jokerjokerx/cnc-gate/blob/v0.2.1/docs/offline-review-handoff.md) · [Full changelog](https://github.com/jokerjokerx/cnc-gate/blob/v0.2.1/CHANGELOG.md) · [简体中文](https://github.com/jokerjokerx/cnc-gate/blob/v0.2.1/README.zh-CN.md)

The examples are for static software tests only, not for use on machinery.
