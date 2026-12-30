"""Runnable static analysis demo using bundled synthetic fixtures only."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from cncgate.batch import run_batch
from cncgate.config import load_config
from cncgate.input_limits import read_program_text
from cncgate.reporters.compare import (
    compare_counts_with_evidence,
    compare_findings_with_provenance,
)
from cncgate.reporters.report_v2 import format_v2_json
from cncgate.service import analyze_gcode

REPO_ROOT = Path(__file__).resolve().parent.parent


def require(condition: bool, explanation: str) -> None:
    if not condition:
        raise RuntimeError(f"Demo verification failed: {explanation}")


def main() -> int:
    print("=== CNC-Gate offline demo (synthetic static checks, NOT machine safety) ===")

    arc_text = read_program_text(REPO_ROOT / "examples" / "arc_overtravel.nc")
    arc = analyze_gcode(arc_text, dialect="linuxcnc")
    require(
        any(d.rule_id == "ERR_SOFT_LIMIT_EXCEEDED" for d in arc.result.diagnostics),
        "expected static arc finding was absent",
    )
    print(
        f"[Act 1] Arc: run_status={arc.run_status.value}, "
        f"gate_decision={arc.gate_decision.value}, errors={arc.result.error_count}"
    )

    trial = REPO_ROOT / "examples" / "v04-trial-project"
    baseline = trial / "baselines" / "rc1" / "swapped_baseline.json"
    candidate = analyze_gcode(
        read_program_text(trial / "programs" / "swapped_candidate.nc"),
        dialect="fanuc",
        config=load_config(trial / ".cncgate.toml"),
        profile_source="explicit",
        strict_source=True,
    )
    candidate_doc = json.loads(format_v2_json(candidate))
    counts, note, coverage_note = compare_counts_with_evidence(
        baseline, candidate_doc, require_provenance=True
    )
    finding_diff = compare_findings_with_provenance(
        baseline, candidate_doc, require_provenance=True
    )
    require(not counts and not note and not coverage_note, "strict count comparison differed")
    require(
        finding_diff.summary_counts["new"] == 1
        and finding_diff.summary_counts["resolved"] == 1
        and not finding_diff.review_required
        and finding_diff.exit_code == 1,
        "expected equal-count finding replacement was not established",
    )
    print(
        f"[Act 2] Equal counts: count_changes={len(counts)}, "
        f"findings={finding_diff.summary_counts}, exit_code={finding_diff.exit_code}"
    )

    duplicate = analyze_gcode(
        read_program_text(
            REPO_ROOT / "tests" / "fixtures" / "golden" / "T04_duplicate_ambiguous_blocks.nc"
        )
    )
    duplicate_lines = [
        d.line for d in duplicate.result.diagnostics if d.rule_id == "ERR_DUPLICATE_BLOCK_NUMBER"
    ]
    require(bool(duplicate_lines), "expected duplicate-block diagnostic was absent")
    print(
        f"[Act 3] Duplicate blocks: lines={duplicate_lines}, "
        f"run_status={duplicate.run_status.value}, coverage={duplicate.coverage.status.value}"
    )

    with TemporaryDirectory(prefix="cncgate-demo-") as tmp:
        out = Path(tmp) / "out"
        batch = run_batch(
            trial / "project.toml",
            out,
            require_provenance=True,
            policy_path=trial / "policy.toml",
            redacted=True,
            html_out=out / "review.html",
        )
        by_id = {case.case_id: case for case in batch.decision.cases}
        require(
            batch.exit_code == 1 and batch.decision.gate_decision == "FAIL_FINDINGS",
            "expected negative synthetic batch was not established",
        )
        require(
            by_id["clean_part"].gate_decision == "PASS_SCOPE_ONLY"
            and by_id["swapped_finding"].gate_decision == "FAIL_FINDINGS"
            and by_id["swapped_finding"].diff_summary.get("new") == 1
            and by_id["swapped_finding"].diff_summary.get("resolved") == 1,
            "unexpected per-case results",
        )
        require((out / "review.html").is_file(), "offline review file missing")
        print(
            f"[Act 4] Batch: gate_decision={batch.decision.gate_decision}, "
            f"cases={batch.decision.total_cases}, exit_code={batch.exit_code}"
        )

    print(
        "Demo checks verified. Synthetic software outcomes only; not physical machining approval."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
