"""Runnable 4-act offline demo of CNC-Gate using bundled synthetic fixtures only."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from cncgate.batch import run_batch
from cncgate.reporters.compare import compare_findings_with_provenance, compare_with_provenance
from cncgate.reporters.report_v2 import format_v2_json
from cncgate.service import analyze_gcode

REPO_ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    print("=== CNC-Gate 90s Offline Demo (Static Software Linting Only — NOT Machine Safety) ===")

    # Act 1 (0-15s): Arc overtravel detection
    arc_text = (REPO_ROOT / "examples" / "arc_overtravel.nc").read_text(encoding="utf-8")
    arc_rep = analyze_gcode(arc_text, dialect="linuxcnc")
    arc_json = json.loads(format_v2_json(arc_rep))
    print(
        f"\n[Act 1: 0-15s] arc_overtravel.nc -> run_status={arc_json['run_status']} "
        f"gate_decision={arc_json['gate_decision']} errors={arc_json['summary']['errors']}"
    )

    # Act 2 (15-40s): T02 counts vs finding-level diff
    t02_base = REPO_ROOT / "tests" / "fixtures" / "golden" / "T02_compare_baseline.json"
    t02_cand = REPO_ROOT / "tests" / "fixtures" / "golden" / "T02_compare_candidate.json"
    count_changes, _ = compare_with_provenance(t02_base, t02_cand)
    finding_diff = compare_findings_with_provenance(t02_base, t02_cand)
    print(
        f"\n[Act 2: 15-40s] T02 compare -> counts_changes={len(count_changes)} | "
        f"findings_summary={finding_diff.summary_counts} (exit_code={finding_diff.exit_code})"
    )

    # Act 3 (40-70s): T04 duplicate block number detection
    t04_text = (
        REPO_ROOT / "tests" / "fixtures" / "golden" / "T04_duplicate_ambiguous_blocks.nc"
    ).read_text(encoding="utf-8")
    t04_rep = analyze_gcode(t04_text)
    dup_lines = [
        d.line for d in t04_rep.result.diagnostics if d.rule_id == "ERR_DUPLICATE_BLOCK_NUMBER"
    ]
    print(
        f"\n[Act 3: 40-70s] T04 duplicate N10 -> lines={dup_lines} "
        f"coverage={t04_rep.coverage.status.value}"
    )

    # Act 4 (70-90s): Bounded batch run on v04-trial-project
    manifest = REPO_ROOT / "examples" / "v04-trial-project" / "project.toml"
    policy = REPO_ROOT / "examples" / "v04-trial-project" / "policy.toml"
    with TemporaryDirectory(prefix="cncgate-demo-") as tmp:
        batch_res = run_batch(manifest, Path(tmp) / "out", policy_path=policy)
        print(
            f"\n[Act 4: 70-90s] v04-trial-project -> gate_decision={batch_res.decision.gate_decision} "
            f"cases={batch_res.decision.total_cases} exit_code={batch_res.exit_code}"
        )

    print(
        "\nDisclaimer: Static software checks within declared scope only; not physical machining approval."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
