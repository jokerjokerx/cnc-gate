"""Tests for CG-501 demo, CG-503 HTML viewer, trial scorer, and bench_v04 RSS fix."""

from __future__ import annotations

import csv
import sys
from pathlib import Path

from cncgate.reporters.html_viewer import render_batch_html
from scripts.bench_v04 import _get_peak_rss_kib
from scripts.demo_90s import main as demo_main
from scripts.score_trial import REQUIRED_COLUMNS, score_trial_csv

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_render_batch_html_security_and_axes() -> None:
    xss = "<img src=x onerror=alert(1)>"
    payload: dict[str, object] = {
        "project_name": f"proj-{xss}",
        "policy_version": "v0.4-default",
        "gate_decision": "PASS_SCOPE_ONLY",
        "total_cases": 1,
        "redaction": {"mode": "batch_redacted_index", "shareable": True},
        "findings_present": False,
        "coverage_gaps_present": False,
        "ambiguity_present": False,
        "execution_errors_present": False,
        "cases": [
            {
                "case_id": f"case-{xss}",
                "run_status": "COMPLETED",
                "coverage_status": "FULL",
                "error_count": 0,
                "warning_count": 0,
                "gate_decision": "PASS_SCOPE_ONLY",
                "reasons": [f"note-{xss}"],
                "diff_summary": {},
            }
        ],
    }
    html_out = render_batch_html(payload)
    lower = html_out.lower()
    assert "<script" not in lower
    assert "http://" not in lower
    assert "https://" not in lower
    assert xss not in html_out
    assert "&lt;img src=x onerror=alert(1)&gt;" in html_out
    assert "Static Software Review Aid Only" in html_out
    assert "PASS (Declared Static Scope Only)" in html_out
    assert "1. Run Status" in html_out
    assert "2. Findings" in html_out
    assert "3. Coverage &amp; Scope" in html_out
    assert "4. Software Gate Decision" in html_out
    assert "REDACTED SUMMARY" in html_out


def test_demo_90s_runs_cleanly(capsys) -> None:
    assert demo_main() == 0
    out = capsys.readouterr().out
    assert "Act 1" in out and "Act 4" in out
    assert "not physical machining approval" in out.lower()


def test_score_trial_empty_template_and_stop_loss(tmp_path) -> None:
    tpl = REPO_ROOT / "examples" / "v05-trial-kit" / "scoring-template.csv"
    empty_res = score_trial_csv(tpl)
    assert empty_res["gate_status"] == "INSUFFICIENT_DATA"
    assert empty_res["total_trials"] == 0

    pass_csv = tmp_path / "pass.csv"
    with pass_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=REQUIRED_COLUMNS)
        writer.writeheader()
        for i in range(10):
            writer.writerow(
                {
                    "trial_id": f"T-{i}",
                    "group": "group2_swapped",
                    "reviewer_role": "cam_engineer",
                    "hit": "1",
                    "miss": "0",
                    "false_positive": "0",
                    "unknown_or_ambiguous": "0",
                    "review_duration_sec": "45",
                    "notes": "",
                }
            )
    pass_res = score_trial_csv(pass_csv)
    assert pass_res["gate_status"] == "PASS"
    assert pass_res["overall_hit_rate"] == 1.0
    assert pass_res["overall_false_positive_rate"] == 0.0
    assert pass_res["groups"]["group2_swapped"]["median_review_duration_sec"] == 45.0

    fail_csv = tmp_path / "fail.csv"
    with fail_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=REQUIRED_COLUMNS)
        writer.writeheader()
        for i in range(10):
            writer.writerow(
                {
                    "trial_id": f"F-{i}",
                    "group": "group3",
                    "reviewer_role": "cam_engineer",
                    "hit": "1" if i < 5 else "0",
                    "miss": "0" if i < 5 else "1",
                    "false_positive": "1",
                    "unknown_or_ambiguous": "0",
                    "review_duration_sec": "60",
                    "notes": "",
                }
            )
    fail_res = score_trial_csv(fail_csv)
    assert fail_res["gate_status"] == "STOP_LOSS_TRIGGERED"


def test_bench_v04_peak_rss_positive_on_windows() -> None:
    rss = _get_peak_rss_kib()
    if sys.platform == "win32":
        assert rss > 0.0
    else:
        assert rss >= 0.0
