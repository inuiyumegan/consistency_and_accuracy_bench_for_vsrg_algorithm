#!/usr/bin/env python3
"""Measure MinaCalc's **official native** speed and derive its SP score.

Why not just time the adapter: CAB's SP reads wall-clock time per chart through
the shipped adapter, and the shipped adapter is Leo_Black's WebAssembly build.
That conflates the algorithm with its packaging. The official MinaCalc is the
C++ engine (here via Companella's Rust binding, `minacalc_version = 515`), so
this script times that binary directly and reports `v` in ms per second of
chart -- the same unit `cab.metrics.speed_metric` consumes.

One invocation computes **all 14 rates** (0.7-2.0) and then selects the one you
asked for, so the per-chart figure is `elapsed / rates` rather than `elapsed`.

Usage:
    python3 selfcheck/scripts/measure_native_sp.py                 # full dataset
    python3 selfcheck/scripts/measure_native_sp.py --limit 100     # quick check
    python3 selfcheck/scripts/measure_native_sp.py --json out.json # machine-readable
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from cab.metrics.speed_metric import calculate_speed_score  # noqa: E402
from cab.parser.bench_loader import BenchmarkDataset  # noqa: E402
from cab.runner.suite import _is_speed_probe  # noqa: E402

DEFAULT_BIN = ROOT / "test_algorithms/companella/CompanellaTools/msd-calculator/target/release/msd-calculator-515"
RATES_PER_CALL = 14


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--binary", default=str(DEFAULT_BIN))
    ap.add_argument("--limit", type=int, default=0, help="0 = every chart")
    ap.add_argument("--repeat", type=int, default=2, help="timed runs per chart, min is kept")
    ap.add_argument("--json", default="")
    args = ap.parse_args()

    binary = Path(args.binary)
    if not binary.is_file():
        print(f"missing binary: {binary}\nrun selfcheck/scripts/build_companella_msd.sh first", file=sys.stderr)
        return 1

    dataset = BenchmarkDataset.load_from_csv(str(ROOT / "samples/4k/uuzs_bench.csv"))
    samples = list(dataset)
    if args.limit:
        samples = samples[: args.limit]

    total_ms = 0.0
    total_seconds = 0.0
    probe_ms = 0.0
    probe_seconds = 0.0
    probe_count = 0
    per_chart = []
    failures = []
    tiers = {"number": [0.0, 0.0], "greek": [0.0, 0.0], "inhuman": [0.0, 0.0]}
    for i, s in enumerate(samples, 1):
        best = None
        for _ in range(max(1, args.repeat)):
            t0 = time.perf_counter()
            proc = subprocess.run([str(binary), "-r", "1.0", str(s.file_path)],
                                  capture_output=True, text=True)
            if proc.returncode != 0:
                best = None
                failures.append((s.file_path.name, (proc.stderr or proc.stdout).strip().splitlines()[-1:]))
                break
            ms = (time.perf_counter() - t0) * 1000.0
            best = ms if best is None else min(best, ms)
        if best is None:
            continue
        per_call = best / RATES_PER_CALL          # one chart at one rate
        per_chart.append(per_call)
        total_ms += per_call
        total_seconds += s.duration_seconds
        if _is_speed_probe(s):
            probe_ms += per_call
            probe_seconds += s.duration_seconds
            probe_count += 1
        tier = "number" if s.expected < 10.5 else ("greek" if s.expected <= 15.5 else "inhuman")
        tiers[tier][0] += per_call
        tiers[tier][1] += s.duration_seconds
        if i % 100 == 0:
            print(f"  {i}/{len(samples)} …", file=sys.stderr)

    v = total_ms / total_seconds if total_seconds else float("inf")
    sp = calculate_speed_score(v)
    # The MAIN-tier SP is defined on the curated 33-chart speed probe (the same
    # set cab.runner.suite._is_speed_probe selects); the full-set figure is kept
    # for the tier SPs and as a diagnostic.
    v_probe = probe_ms / probe_seconds if probe_seconds else float("inf")
    sp_probe = calculate_speed_score(v_probe)
    payload = dict(
        binary=str(binary.relative_to(ROOT)),
        rates_per_call=RATES_PER_CALL,
        charts=len(per_chart),
        probe_charts=probe_count,
        skipped=len(failures),
        total_chart_seconds=round(total_seconds, 1),
        median_ms_per_rate=round(statistics.median(per_chart), 3),
        ms_per_chart_rate=round(total_ms, 1),
        v_ms_per_s=round(v_probe, 6),
        sp=sp_probe,
        v_full_ms_per_s=round(v, 6),
        sp_full=sp,
    )
    for name, why in failures[:10]:
        print(f"  skip {name}: {why}", file=sys.stderr)
    payload["tiers"] = {
        k: dict(v_ms_per_s=round(a / b, 6) if b else None, sp=calculate_speed_score(a / b) if b else None)
        for k, (a, b) in tiers.items()
    }
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    if args.json:
        Path(args.json).write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
