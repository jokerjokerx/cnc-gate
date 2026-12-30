"""Stdlib-only performance and budget-stability benchmark for CNC-Gate v0.4."""

from __future__ import annotations

import argparse
import csv
import ctypes
import hashlib
import io
import platform
import random
import statistics
import sys
import time
import tracemalloc
from pathlib import Path

from cncgate import __version__
from cncgate.domain import AnalysisLimits
from cncgate.service import analyze_gcode

CSV_COLUMNS = (
    "scale_lines",
    "seed",
    "fixture_sha256",
    "os",
    "python_version",
    "checker_version",
    "cold_ms",
    "warm_median_ms",
    "warm_min_ms",
    "warm_max_ms",
    "peak_tracemalloc_kib",
    "peak_rss_kib",
    "run_status",
    "gate_decision",
    "budget_policy_note",
)


def _get_peak_rss_kib() -> float:
    """Return process peak resident set size in KiB using stdlib/OS APIs."""
    if sys.platform == "win32":

        class _ProcessMemoryCounters(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_uint32),
                ("PageFaultCount", ctypes.c_uint32),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = _ProcessMemoryCounters()
        counters.cb = ctypes.sizeof(counters)
        kernel32 = ctypes.windll.kernel32
        psapi = ctypes.windll.psapi
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        psapi.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32]
        psapi.GetProcessMemoryInfo.restype = ctypes.c_int
        handle = kernel32.GetCurrentProcess()
        if psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
            return round(counters.PeakWorkingSetSize / 1024.0, 2)
        return 0.0
    import resource

    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if sys.platform == "darwin":
        return round(usage / 1024.0, 2)
    return round(float(usage), 2)


def generate_synthetic_gcode(target_lines: int, seed: int = 20260401) -> str:
    """Deterministically generate a valid synthetic G-code program of `target_lines` lines."""
    if target_lines < 6:
        raise ValueError("target_lines must be >= 6")
    rng = random.Random(seed)
    lines = [
        "G90 G21 G17",
        "G54",
        "T1 M06",
        "S8000 M03",
        "G00 X0.0 Y0.0 Z50.0",
        "G01 Z-1.0 F300.0",
    ]
    body_count = target_lines - len(lines) - 2
    for idx in range(max(0, body_count)):
        x = round(rng.uniform(-100.0, 100.0), 3)
        y = round(rng.uniform(-80.0, 80.0), 3)
        lines.append(f"N{idx + 10} G01 X{x} Y{y} F500.0")
    lines.extend(["G00 Z50.0", "M30"])
    return "\n".join(lines[: target_lines - 1] + ["M30"]) + "\n"


def benchmark_scale(
    target_lines: int,
    *,
    seed: int = 20260401,
    warm_runs: int = 5,
    limits: AnalysisLimits | None = None,
    budget_note: str = "within_default_limits",
) -> dict[str, object]:
    """Run 1 cold + `warm_runs` warm iterations and return a CSV-ready metrics dict."""
    gcode = generate_synthetic_gcode(target_lines, seed=seed)
    fixture_sha256 = hashlib.sha256(gcode.encode("utf-8")).hexdigest()

    tracemalloc.start()
    t0 = time.perf_counter()
    cold_report = analyze_gcode(gcode, limits=limits)
    cold_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    warm_times: list[float] = []
    for _ in range(warm_runs):
        t_start = time.perf_counter()
        analyze_gcode(gcode, limits=limits)
        warm_times.append((time.perf_counter() - t_start) * 1000.0)

    if not warm_times:
        warm_times = [cold_ms]

    return {
        "scale_lines": target_lines,
        "seed": seed,
        "fixture_sha256": fixture_sha256,
        "os": f"{platform.system()} {platform.release()}",
        "python_version": platform.python_version(),
        "checker_version": __version__,
        "cold_ms": round(cold_ms, 3),
        "warm_median_ms": round(statistics.median(warm_times), 3),
        "warm_min_ms": round(min(warm_times), 3),
        "warm_max_ms": round(max(warm_times), 3),
        "peak_tracemalloc_kib": round(peak_bytes / 1024.0, 2),
        "peak_rss_kib": _get_peak_rss_kib(),
        "run_status": cold_report.run_status.value,
        "gate_decision": cold_report.gate_decision.value,
        "budget_policy_note": budget_note,
    }


def run_benchmark_suite(
    scales: list[int],
    *,
    seed: int = 20260401,
    include_budget_exhaustion: bool = True,
) -> list[dict[str, object]]:
    """Run all requested scale benchmarks plus optional throughput and budget-exhaustion checks."""
    rows = [benchmark_scale(scale, seed=seed) for scale in scales]
    if 100_000 in scales:
        rows.append(
            benchmark_scale(
                100_000,
                seed=seed,
                warm_runs=5,
                limits=AnalysisLimits(max_bytes=20_000_000, max_lines=150_000),
                budget_note="expanded_throughput_limits",
            )
        )
    if include_budget_exhaustion:
        rows.append(
            benchmark_scale(
                100_000,
                seed=seed,
                warm_runs=1,
                limits=AnalysisLimits(max_lines=10_000),
                budget_note="budget_exhaustion_max_lines=10000",
            )
        )
    return rows


def format_csv(rows: list[dict[str, object]]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=CSV_COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CNC-Gate v0.4 performance & stability benchmark")
    parser.add_argument(
        "--scales",
        default="1000,10000,100000",
        help="Comma-separated line counts (default: 1000,10000,100000)",
    )
    parser.add_argument("--seed", type=int, default=20260401)
    parser.add_argument("--out", type=Path, default=None, help="Optional CSV output path")
    args = parser.parse_args(argv)

    scales = [int(part.strip()) for part in args.scales.split(",") if part.strip()]
    rows = run_benchmark_suite(scales, seed=args.seed)
    csv_text = format_csv(rows)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(csv_text, encoding="utf-8")
    else:
        print(csv_text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
