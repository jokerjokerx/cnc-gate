# Install & Clean-Venv Wheel Smoke Report (`v0.2.1`)

- **Date**: 2026-12-30
- **Host OS**: Microsoft Windows NT `10.0.26320.0` (`Win32NT`)
- **Source Tag / Commit**: `v0.2.1` (`60f523c51ca004168b0ea9fd87a5dc4b8452692b`), `main` HEAD (`ae27e69875c865a8f9006dd68b94f839999b5499`)
- **Official Release Assets** (`jokerjokerx/cnc-gate` tag `v0.2.1`):
  - `cnc_gate-0.2.1-py3-none-any.whl`: SHA-256 `70dc1f8a35ae93a120bd82d1b849c5780a612900ee94f26036e6d69e64ff92b6` (verified against `SHA256SUMS`)
  - `cnc_gate-0.2.1.tar.gz`: SHA-256 `0a598b55f1f7e7a24983f25de19bb84a263048c5b2bd627fe74908bf0d589dca` (verified against `SHA256SUMS`)

## 1. Clean Virtual Environment Matrix

| Environment | Python Version | Install Command | `pip list` Runtime Deps | `.github/scripts/smoke_wheel.py` |
| :--- | :--- | :--- | :--- | :--- |
| Windows (`Win32NT 10.0.26320.0`) | `Python 3.11.15` | `python -m pip install --no-index --no-deps cnc_gate-0.2.1-py3-none-any.whl` | Zero runtime deps (`cnc-gate 0.2.1`, `pip 24.0`, `setuptools 79.0.1`) | Exit `0` (`Wheel smoke passed: offline reports and comparison exit codes 0, 1 and 2.`) |
| Windows (`Win32NT 10.0.26320.0`) | `Python 3.14.3` | `python -m pip install --no-index --no-deps cnc_gate-0.2.1-py3-none-any.whl` | Zero runtime deps (`cnc-gate 0.2.1`, `pip 25.3`) | Exit `0` (`Wheel smoke passed: offline reports and comparison exit codes 0, 1 and 2.`) |
| Linux (`CI-only`) | `N/A` | `NOT_EXECUTED_LOCAL (CI-only)` | `NOT_EXECUTED_LOCAL (CI-only)` | `NOT_EXECUTED_LOCAL (CI-only)` |

## 2. Chinese + Space Working Directory CLI Exercise

Executed in `C:\Users\1\.gemini\antigravity\brain\bf3f3117-3a46-4fc4-bd0c-c53ae89fad1d\scratch\测试 空间` on **both** `Python 3.11.15` and `Python 3.14.3` clean venvs:

| Case | Command | Py 3.11.15 Exit | Py 3.14.3 Exit | Observed Output / Notes |
| :--- | :--- | :---: | :---: | :--- |
| `version` | `cncgate --version` | `0` | `0` | `cncgate 0.2.1` |
| `profile_json` | `cncgate profile --format json` | `0` | `0` | `builtin_example`, `schema: 1`, `config_sha256: 217f2c61...` |
| `check_safe_json` | `cncgate check safe_part.nc --format json` | `0` | `0` | `errors: 0, warnings: 0, exit_code: 0` |
| `check_unsafe_counts` | `cncgate check unsafe_part.nc --format json --counts-only` | `1` | `1` | `errors: 5, warnings: 2, exit_code: 1` |
| `check_arc_sarif` | `cncgate check arc_overtravel.nc --dialect linuxcnc --format sarif` | `1` | `1` | SARIF 2.1.0, `ERR_SOFT_LIMIT_EXCEEDED` |
| `check_missing_file` | `cncgate check missing_file.nc` | `1` | `1` | `Error: File not found: missing_file.nc` |
| `check_bad_config` | `cncgate check safe_part.nc --config bad_config.toml` | `1` | `1` | `Error: Expected '=' after a key in a key/value pair (at line 1, column 6)` |
| `profile_broken_symlink` | `cncgate profile --format json` (dangling `.cncgate.toml`) | `2` | `2` | `Error: Config file not found.` |
| `check_broken_symlink` | `cncgate check safe_part.nc --format json` (dangling `.cncgate.toml`) | `1` | `1` | `Error: Config file not found: .cncgate.toml` |
| `compare_same_req_prov` | `cncgate compare safe.json safe.json --require-provenance --format json` | `0` | `0` | `{"has_increases": false, "changes": []}` |
| `compare_increases_only` | `cncgate compare safe.json unsafe.json --require-provenance --increases-only --format json` | `1` | `1` | Reports increased rules only; exit `1` |
| `compare_version_mismatch` | `cncgate compare safe.json mismatch.json --require-provenance --format json` | `2` | `2` | `Error: Report provenance differs: checker_version (0.2.1 vs 0.2.0). No comparison made.` |
| `compare_duplicate_keys` | `cncgate compare safe.json dup.json --require-provenance --format json` | `2` | `2` | `Error: dup.json: cannot read report: duplicate JSON object key` |
| `compare_output_conflict` | `cncgate compare safe.json unsafe.json --require-provenance --increases-only --format json --out safe.json` | `2` | `2` | `Error: Output path cannot overwrite the input file.` |

---

## 3. Candidate Wheel Smoke Report (`v0.3/batch1-baseline-capability-qa`)

- **Candidate Wheel**: `cnc_gate-0.2.1-py3-none-any.whl` (43,271 bytes, built from `v0.3/batch1-baseline-capability-qa`)
- **Candidate Wheel SHA-256**: `e4e5dc12dd3c874443631ca2f50f59e92fb3b78a12d82da5457b04f54eac79c8`

### Clean Virtual Environment Matrix (Candidate)

| Environment | Python Version | Install Command | `pip list` Runtime Deps | `.github/scripts/smoke_wheel.py` |
| :--- | :--- | :--- | :--- | :--- |
| Windows (`Win32NT 10.0.26320.0`) | `Python 3.11.15` | `python -m pip install --no-index --no-deps cnc_gate-0.2.1-py3-none-any.whl` | Zero runtime deps (`cnc-gate 0.2.1`, `pip 24.0`, `setuptools 79.0.1`) | Exit `0` |
| Windows (`Win32NT 10.0.26320.0`) | `Python 3.14.3` | `python -m pip install --no-index --no-deps cnc_gate-0.2.1-py3-none-any.whl` | Zero runtime deps (`cnc-gate 0.2.1`, `pip 25.3`) | Exit `0` |
| Linux (`CI-only`) | `N/A` | `NOT_EXECUTED_LOCAL (CI-only)` | `NOT_EXECUTED_LOCAL (CI-only)` | `NOT_EXECUTED_LOCAL (CI-only)` |

### Chinese + Space Working Directory v0.3 Feature Exercise (Candidate)

| Case | Command | Py 3.11.15 Exit | Py 3.14.3 Exit | Observed Output / Notes |
| :--- | :--- | :---: | :---: | :--- |
| `version` | `cncgate --version` | `0` | `0` | `cncgate 0.2.1` |
| `check_safe_v2` | `cncgate check safe_part.nc --format json --report-version 2` | `0` | `0` | `run_status=COMPLETED`, `gate_decision=PASS_SCOPE_ONLY`, `coverage.status=FULL` |
| `check_t13_v2_redacted` | `cncgate check T13_sensitive_sentinels.nc --format json --report-version 2 --counts-only` | `2` | `2` | Warning-only; zero `FICTIONAL-CUSTOMER-ACME` or `FICTIONAL_SECRET_PATH` leakage |
| `profile_require_profile_empty` | `cncgate profile --require-profile` | `2` | `2` | Fails in empty dir without `.cncgate.toml` |
| `check_require_profile_empty` | `cncgate check safe_part.nc --require-profile` | `1` | `1` | Fails in empty dir without `.cncgate.toml` |
| `compare_v1_vs_v2` | `cncgate compare v1.json v2.json --format json` | `2` | `2` | Rejects cross-schema v1/v2 comparison |
| `compare_v2_vs_v2` | `cncgate compare v2.json v2.json --require-provenance --format json` | `0` | `0` | `{"has_increases": false, "changes": []}` |

---

## 4. V0.4 Candidate Wheel Smoke Report (`v0.3/batch1-baseline-capability-qa`)

- **V0.4 Candidate Wheel**: `cnc_gate-0.2.1-py3-none-any.whl` (54,734 bytes, built from `v0.3/batch1-baseline-capability-qa`)
- **V0.4 Candidate Wheel SHA-256**: `8407df4abb3483e13467bc88177109559d9a92739ffd5f6d1a20d17fb0d85d34`

### Clean Virtual Environment Matrix (V0.4 Candidate)

| Environment | Python Version | Install Command | `pip list` Runtime Deps | `.github/scripts/smoke_wheel.py` |
| :--- | :--- | :--- | :--- | :--- |
| Windows (`Win32NT 10.0.26320.0`) | `Python 3.11.15` | `python -m pip install --no-index --no-deps cnc_gate-0.2.1-py3-none-any.whl` | Zero runtime deps (`cnc-gate 0.2.1`, `pip 24.0`, `setuptools 79.0.1`) | Exit `0` |
| Windows (`Win32NT 10.0.26320.0`) | `Python 3.14.3` | `python -m pip install --no-index --no-deps cnc_gate-0.2.1-py3-none-any.whl` | Zero runtime deps (`cnc-gate 0.2.1`, `pip 25.3`) | Exit `0` |
| Linux (`CI-only`) | `N/A` | `NOT_EXECUTED_LOCAL (CI-only)` | `NOT_EXECUTED_LOCAL (CI-only)` | `NOT_EXECUTED_LOCAL (CI-only)` |

### Chinese + Space Working Directory v0.4 Feature Exercise

| Case | Command | Py 3.11.15 Exit | Py 3.14.3 Exit | Observed Output / Notes |
| :--- | :--- | :---: | :---: | :--- |
| `version` | `cncgate --version` | `0` | `0` | `cncgate 0.2.1` |
| `compare_t02_findings` | `cncgate compare T02_compare_baseline.json T02_compare_candidate.json --match findings --format json` | `1` | `1` | `summary_counts.new >= 1`, `summary_counts.resolved >= 1` |
| `compare_counts_findings_rejected` | `cncgate compare counts.json counts.json --match findings --format json` | `2` | `2` | Redacted v2 counts-only report rejected fail-closed |
| `batch_v04_trial_findings` | `cncgate batch trial/project.toml --out-dir batch_out_*` | `1` | `1` | `FAIL_FINDINGS`; `batch-index.json`, `review-summary.md`, `redacted-index.json` written |
| `batch_v04_trial_redacted` | `cncgate batch trial/project.toml --out-dir batch_out_red_* --match counts --redacted` | `1` | `1` | `redacted-index.json` written |

---

## 5. V0.5 Candidate Wheel Smoke Report (`v0.3/batch1-baseline-capability-qa`)

- **V0.5 Candidate Wheel**: `cnc_gate-0.2.1-py3-none-any.whl` (63,996 bytes, built from `v0.3/batch1-baseline-capability-qa`)
- **V0.5 Candidate Wheel SHA-256**: `5920f88c2b54a3940622a38779b9546364e79de5050104100f0537a1ee0895ba`

### Clean Virtual Environment Matrix (V0.5 Candidate)

| Environment | Python Version | Install Command | `pip list` Runtime Deps | `.github/scripts/smoke_wheel.py` |
| :--- | :--- | :--- | :--- | :--- |
| Windows (`Win32NT 10.0.26320.0`) | `Python 3.11.15` | `python -m pip install --no-index --no-deps cnc_gate-0.2.1-py3-none-any.whl` | Zero runtime deps (`cnc-gate 0.2.1`, `pip 24.0`, `setuptools 79.0.1`) | Exit `0` |
| Windows (`Win32NT 10.0.26320.0`) | `Python 3.14.3` | `python -m pip install --no-index --no-deps cnc_gate-0.2.1-py3-none-any.whl` | Zero runtime deps (`cnc-gate 0.2.1`, `pip 25.3`) | Exit `0` |
| Linux (`CI-only`) | `N/A` | `NOT_EXECUTED_LOCAL (CI-only)` | `NOT_EXECUTED_LOCAL (CI-only)` | `NOT_EXECUTED_LOCAL (CI-only)` |

### Chinese + Space Working Directory v0.5 Feature Exercise

| Case | Command | Py 3.11.15 Exit | Py 3.14.3 Exit | Observed Output / Notes |
| :--- | :--- | :---: | :---: | :--- |
| `version` | `cncgate --version` | `0` | `0` | `cncgate 0.2.1` |
| `rules_json` | `cncgate rules --format json` | `0` | `0` | 2 built-in packs (`cncgate.core.geometry_travel`, `cncgate.core.machining_modal`) |
| `batch_redacted_html` | `cncgate batch trial/project.toml --out-dir batch_out_* --redacted --match counts --html review_*.html` | `1` | `1` | Zero `<script>`, `REDACTED SUMMARY` HTML generated |
| `view_redacted_index` | `cncgate view batch_out_*/redacted-index.json --out view_*.html` | `0` | `0` | Offline HTML view generated from `redacted-index.json` |
| `demo_90s` | `python scripts/demo_90s.py` | `0` | `0` | All 4 acts completed cleanly |
