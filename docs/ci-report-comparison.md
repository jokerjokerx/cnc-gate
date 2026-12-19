# Compare this run’s reports in Bash / 用 Bash 比较本次报告

Do not reuse a fixed candidate report path across CI runs. If `check` cannot read an input, it can
exit 1 while leaving yesterday’s valid report untouched. Even a strict comparison can then read
the old report and exit 0. Use a fresh output path, and only compare after verifying that this
invocation produced a report and that its recorded check status matches the actual exit status.

不要在不同 CI 运行间复用候选报告路径。输入不存在时，`check` 可能退出 1，但保留上一次
的有效报告；严格比较也可能读到旧报告并退出 0。每次使用新输出路径，只在本次实际生成
报告、且记录的检查状态与本次退出码一致时，才进入比较。

## Copy-paste example / 可复制示例

Requires **Bash**, Python 3.11+ and CNC-Gate 0.2.0+. Save this block as `compare-this-run.sh`.
The baseline is an archived CNC-Gate JSON report generated with the same checker version and
configuration. The second argument is the current program file to check. The temporary candidate
report is local to this run and is removed on exit.

需要 **Bash**（不是原生 PowerShell）、Python 3.11+ 和 CNC-Gate 0.2.0+。将以下代码保存为
`compare-this-run.sh`。第一个参数是使用相同版本和配置生成并留档的 JSON 报告，第二个是
当前待检查的文件。新的候选报告只用于本次运行，退出时会清理。

```bash
set -euo pipefail

baseline="${1:?Pass the archived baseline JSON report}"
program="${2:?Pass the current input program}"
run_dir="$(mktemp -d)"
report="$run_dir/candidate.json"
trap 'rm -f -- "$report"; rmdir -- "$run_dir"' EXIT

check_status=0
cncgate check "$program" --format json --out "$report" || check_status=$?

if [ ! -s "$report" ]; then
    printf 'This check produced no report (exit %s); not comparing.\n' "$check_status" >&2
    exit 2
fi

python - "$report" "$check_status" <<'PY'
import json
import sys
from pathlib import Path

path, exit_status = sys.argv[1:]
try:
    report = json.loads(Path(path).read_bytes())
    recorded = report["summary"]["exit_code"]
except (OSError, ValueError, TypeError, KeyError):
    print("This run's report is unreadable or has no recorded check status.", file=sys.stderr)
    sys.exit(2)

if type(recorded) is not int or recorded not in (0, 1, 2) or str(recorded) != exit_status:
    print("This run's report does not match the actual check exit status.", file=sys.stderr)
    sys.exit(2)
PY

cncgate compare "$baseline" "$report" --require-provenance --format json
```

```bash
bash compare-this-run.sh baseline.json candidate.nc
```

- A check that produces a valid report continues to comparison, including checks that exit 1
  for errors or 2 for warnings. The script preserves the comparison status: **0** no rule count
  increased, **1** at least one count increased, **2** the reports could not be compared.
- A check that produces no fresh usable report stops with **2**, before any comparison.
- A zero comparison status does **not** say the input passed, identify individual findings, or
  certify a toolpath or machine safety. This is a count comparison of offline static reports.

- 只要本次检查生成有效报告，即使检查因错误退出 1、因警告退出 2，也继续比较。脚本保留比较
  退出码：**0** 无规则计数增加，**1** 至少一项计数增加，**2** 无法比较。
- 未生成本次可用报告时，脚本退出 **2**，不进入比较。
- 比较退出 0 不代表检查通过、诊断位置相同或可以安全上机。这里仅比较离线静态诊断计数。
