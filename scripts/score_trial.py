"""Stdlib-only scorer for CNC-Gate pilot trial CSVs (CG-502 / CG-504)."""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

REQUIRED_COLUMNS = (
    "trial_id",
    "group",
    "reviewer_role",
    "hit",
    "miss",
    "false_positive",
    "unknown_or_ambiguous",
    "review_duration_sec",
    "notes",
)


def _parse_int(raw: str) -> int:
    val = raw.strip()
    return int(val) if val else 0


def _parse_float(raw: str) -> float | None:
    val = raw.strip()
    return float(val) if val else None


def score_trial_csv(csv_path: Path) -> dict[str, object]:
    """Score a pilot trial CSV and evaluate 30/60/90-day stop-loss gates."""
    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None or any(c not in reader.fieldnames for c in REQUIRED_COLUMNS):
            raise ValueError(f"CSV missing required columns: {REQUIRED_COLUMNS}")
        rows = [
            row
            for row in reader
            if any(str(row.get(col, "")).strip() for col in ("trial_id", "hit", "miss"))
        ]

    if not rows:
        return {
            "schema_version": 1,
            "total_trials": 0,
            "gate_status": "INSUFFICIENT_DATA",
            "reason": "No populated human trial rows found in CSV.",
            "groups": {},
        }

    by_group: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        group = row.get("group", "unspecified").strip() or "unspecified"
        by_group[group].append(row)

    group_stats: dict[str, dict[str, object]] = {}
    all_hits = 0
    all_misses = 0
    all_fps = 0
    all_n = 0
    all_durations: list[float] = []

    for group, items in sorted(by_group.items()):
        hits = sum(_parse_int(r.get("hit", "")) for r in items)
        misses = sum(_parse_int(r.get("miss", "")) for r in items)
        fps = sum(_parse_int(r.get("false_positive", "")) for r in items)
        unks = sum(_parse_int(r.get("unknown_or_ambiguous", "")) for r in items)
        durations = [
            d
            for d in (_parse_float(r.get("review_duration_sec", "")) for r in items)
            if d is not None
        ]
        n = len(items)
        denom = hits + misses
        hit_rate = round(hits / denom, 4) if denom > 0 else None
        fp_rate = round(fps / n, 4) if n > 0 else None
        median_sec = round(statistics.median(durations), 2) if durations else None

        group_stats[group] = {
            "n": n,
            "hits": hits,
            "misses": misses,
            "false_positives": fps,
            "unknowns_or_ambiguity": unks,
            "hit_rate": hit_rate,
            "false_positive_rate": fp_rate,
            "median_review_duration_sec": median_sec,
        }
        all_hits += hits
        all_misses += misses
        all_fps += fps
        all_n += n
        all_durations.extend(durations)

    overall_denom = all_hits + all_misses
    overall_hit_rate = round(all_hits / overall_denom, 4) if overall_denom > 0 else None
    overall_fp_rate = round(all_fps / all_n, 4) if all_n > 0 else None

    if all_n < 10:
        gate_status = "INSUFFICIENT_DATA"
        reason = f"Only {all_n} trial row(s) recorded; minimum 10 required for stop-loss gate."
    elif (
        overall_hit_rate is not None
        and overall_fp_rate is not None
        and overall_hit_rate >= 0.90
        and overall_fp_rate <= 0.10
    ):
        gate_status = "PASS"
        reason = "Stop-loss thresholds satisfied (hit_rate >= 0.90 and fp_rate <= 0.10)."
    else:
        gate_status = "STOP_LOSS_TRIGGERED"
        reason = "Stop-loss threshold breached (hit_rate < 0.90 or fp_rate > 0.10)."

    return {
        "schema_version": 1,
        "total_trials": all_n,
        "overall_hit_rate": overall_hit_rate,
        "overall_false_positive_rate": overall_fp_rate,
        "overall_median_review_duration_sec": (
            round(statistics.median(all_durations), 2) if all_durations else None
        ),
        "gate_status": gate_status,
        "reason": reason,
        "groups": group_stats,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Score CNC-Gate pilot trial CSV")
    parser.add_argument("--input", type=Path, required=True, help="Path to trial CSV")
    args = parser.parse_args(argv)
    summary = score_trial_csv(args.input)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
