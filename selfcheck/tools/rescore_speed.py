#!/usr/bin/env python3
"""Recompute the Speed (SP) dimension after a change to its scoring curve.

The 2026-12-01 change replaced the Hill curve on the relative speed ratio with
a straight line in log space (25 points per decade, full marks at or below the
baseline).  Every published run carries its own measured ``baseline_ratio``, so
SP can be re-derived without touching the algorithms.

Recomputed here: the speed dimension score, its discount, and the total.

Usage
-----
    PYTHONPATH=. python3 selfcheck/tools/rescore_speed.py --dry-run
    PYTHONPATH=. python3 selfcheck/tools/rescore_speed.py --apply
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from cab.metrics.speed_metric import calculate_speed_score_relative  # noqa: E402
from cab.metrics.scoring import BETA  # noqa: E402

BETA_SPEED = BETA["Computation Speed"]


def rescore_tier(tier: dict, ratio_hint: float | None = None) -> tuple[float, float]:
    """Return (old_score, new_score) for one tier's speed block.

    The ratio comes from ``baseline_ratio`` when the speed block carries it, and
    otherwise from the per-run scalars (median speed / baseline speed).  The
    multi-tier summary stores the former only for runs produced after the field
    was added, so the scalar path is what makes older runs rescorable.
    """
    speed = tier.get("speed") or {}
    ratio = speed.get("baseline_ratio")
    if not isinstance(ratio, (int, float)):
        ratio = ratio_hint
    old = speed.get("speed_score")
    if not isinstance(ratio, (int, float)) or not isinstance(old, (int, float)):
        return (float("nan"), float("nan"))
    new = calculate_speed_score_relative(float(ratio))
    speed["speed_score"] = new
    speed["baseline_ratio"] = float(ratio)
    tier["speed"] = speed
    return (float(old), new)


def recompute(run: Path) -> dict | None:
    summary_path = run / "cab_multi_tier_summary.json"
    result_path = run / "cab_benchmark_result.json"
    if not summary_path.is_file():
        return None
    mts = json.loads(summary_path.read_text(encoding="utf-8"))
    result = json.loads(result_path.read_text(encoding="utf-8")) if result_path.is_file() else {}

    # Derive the relative ratio from the per-run scalars when the tier block
    # does not carry it.
    ratio_hint = None
    scalars_path = run / "metric_scalars.csv"
    if scalars_path.is_file():
        scalars = {}
        with scalars_path.open(encoding="utf-8-sig", newline="") as fp:
            for row in csv.DictReader(fp):
                scalars[(row.get("key") or row.get("name") or "").strip()] = (row.get("value") or "").strip()
        try:
            median = float(scalars["sp_median_ms_per_s"])
            baseline = float(scalars["sp_baseline_ms_per_s"])
            if baseline > 0:
                ratio_hint = median / baseline
        except (KeyError, ValueError):
            ratio_hint = None

    all_tier = (mts.get("tiers") or {}).get("all")
    if not isinstance(all_tier, dict):
        return None
    old_score, new_score = rescore_tier(all_tier, ratio_hint)
    if old_score != old_score:  # NaN
        return None

    # Recompute the total from the rounded dimension scores and stored discounts,
    # replacing only the speed factor.
    dims = all_tier.get("dimension_scores") or {}
    for name in list(dims):
        if "peed" in name:
            dims[name] = round(new_score, 2)
    all_tier["dimension_scores"] = dims

    total = 1.0
    for name, value in dims.items():
        if not isinstance(value, (int, float)):
            continue
        if "ccuracy" in name:
            total = float(value)
            break
    for name, value in dims.items():
        if "ccuracy" in name or not isinstance(value, (int, float)):
            continue
        beta = BETA.get(name)
        if beta is None:
            continue
        total *= 1.0 - beta * (1.0 - float(value) / 100.0)
    old_total = all_tier.get("total_score")
    all_tier["total_score"] = round(total, 2)
    mts["tiers"]["all"] = all_tier

    if isinstance(result.get("score_summary"), dict):
        rdims = result["score_summary"].get("dimensions") or {}
        for name in list(rdims):
            if "peed" in name:
                rdims[name] = round(new_score, 2)
        result["score_summary"]["dimensions"] = rdims
        result["score_summary"]["total_score"] = round(total, 2)

    return {
        "algorithm": mts.get("algorithm"),
        "old_sp": old_score,
        "new_sp": new_score,
        "old_total": old_total,
        "new_total": round(total, 2),
        "mts": mts,
        "result": result,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Recompute SP after a curve change.")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)

    print("%-30s %9s %9s %9s %9s" % ("算法", "旧SP", "新SP", "旧总分", "新总分"))
    print("-" * 72)
    n = 0
    for run in sorted(ROOT.glob("results_*_standard")):
        info = recompute(run)
        if not info:
            continue
        n += 1
        print("%-30s %9.2f %9.2f %9s %9s" % (
            str(info["algorithm"])[:30], info["old_sp"], info["new_sp"],
            info["old_total"], info["new_total"]))
        if args.apply:
            sp = run / "cab_multi_tier_summary.json"
            shutil.copy2(sp, sp.with_suffix(".json.spbak"))
            sp.write_text(json.dumps(info["mts"], ensure_ascii=False, indent=2), encoding="utf-8")
            rp = run / "cab_benchmark_result.json"
            if rp.is_file() and info["result"]:
                shutil.copy2(rp, rp.with_suffix(".json.spbak"))
                rp.write_text(json.dumps(info["result"], ensure_ascii=False, indent=2), encoding="utf-8")
    print("-" * 72)
    print("%d run(s) %s" % (n, "rewritten" if args.apply else "inspected; pass --apply"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())