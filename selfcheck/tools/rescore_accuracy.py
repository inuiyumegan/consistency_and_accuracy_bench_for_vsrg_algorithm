#!/usr/bin/env python3
"""Recompute ACC-derived scores after a change to the accuracy bucketing.

The 2026-12-01 change blends the sub-pattern marginal with a difficulty-band
marginal (50/50 on the RMSE, see cab/metrics/accuracy.py).  Every published
run was scored under the old sub-pattern-only rule, so both the headline ACC
and the total need re-deriving.

This does NOT re-run any algorithm: it replays accuracy from each run's
predictions.csv through the current evaluate_accuracy, then rewrites the ACC
field of score_summary and the total.  Everything else (AIN/ASLN/CT/SP/AJ) is
untouched, so their discount factors stay exactly as measured.

Usage
-----
    PYTHONPATH=. python3 selfcheck/tools/rescore_accuracy.py --dry-run
    PYTHONPATH=. python3 selfcheck/tools/rescore_accuracy.py --apply
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
from pathlib import Path
from typing import Dict, Optional

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from cab.metrics.accuracy import evaluate_accuracy  # noqa: E402
from cab.metrics.scoring import score_accuracy  # noqa: E402
from cab.parser.bench_loader import BenchmarkDataset  # noqa: E402


def load_dataset() -> Dict[str, object]:
    ds = BenchmarkDataset.load_from_csv(str(ROOT / "samples/4k/uuzs_bench.csv"))
    root = (ROOT / "samples/4k").resolve()
    return {s.file_path.resolve().relative_to(root).as_posix(): s for s in ds}


def read_predictions(run: Path) -> Dict[str, float]:
    out: Dict[str, float] = {}
    with (run / "predictions.csv").open(encoding="utf-8-sig", newline="") as fp:
        for row in csv.DictReader(fp):
            got = (row.get("got") or "").strip()
            if not got:
                continue
            try:
                out[row["path"]] = float(got)
            except (KeyError, ValueError):
                continue
    return out


def recompute(run: Path, by_path: Dict[str, object]) -> Optional[dict]:
    result_path = run / "cab_benchmark_result.json"
    if not result_path.is_file() or not (run / "predictions.csv").is_file():
        return None
    meta = json.loads(result_path.read_text(encoding="utf-8"))
    got = read_predictions(run)
    usable = {path: value for path, value in got.items() if path in by_path}
    if not usable:
        return None

    keys = list(usable)
    result = evaluate_accuracy(
        [by_path[k] for k in keys],
        [usable[k] for k in keys],
        scale_type=meta.get("scale_type", "auto"),
    )
    acc_score, severity, penalty = score_accuracy(result)

    summary = meta.get("score_summary") or {}
    dims = summary.get("dimensions") or {}
    old_acc = None
    for name in list(dims):
        if "ccuracy" in name:
            old_acc = dims[name]
            dims[name] = round(acc_score, 2)
    if old_acc is None:
        return None

    # The stored total was built from the *rounded* dimension scores (see
    # "round before multiply" in the scoring notes), so reproduce that: use the
    # freshly rounded ACC and the discounts exactly as measured.
    discounts = summary.get("discounts") or {}
    total = round(acc_score, 2)
    for name, factor in discounts.items():
        if name == "Ground-Truth Accuracy":
            continue          # the backbone itself, discount is always 1.0
        if isinstance(factor, (int, float)):
            total *= float(factor)
    old_total = summary.get("total_score")
    summary["total_score"] = round(total, 2)
    summary["dimensions"] = dims
    meta["score_summary"] = summary

    # The scoreboard reads cab_multi_tier_summary.json rather than the flat
    # result, so the "all" tier has to be updated too or the table keeps
    # quoting the pre-change numbers.
    summary_path = run / "cab_multi_tier_summary.json"
    if summary_path.is_file():
        mts = json.loads(summary_path.read_text(encoding="utf-8"))
        all_tier = (mts.get("tiers") or {}).get("all")
        if isinstance(all_tier, dict):
            dims_t = all_tier.get("dimension_scores") or {}
            for name in list(dims_t):
                if "ccuracy" in name:
                    dims_t[name] = round(acc_score, 2)
            all_tier["dimension_scores"] = dims_t
            all_tier["total_score"] = summary["total_score"]
            acc_block = all_tier.get("accuracy") or {}
            acc_block["weighted_stratified_rmse"] = round(result.weighted_stratified_rmse, 4)
            acc_block["weighted_subpattern_rmse"] = round(result.weighted_subpattern_rmse, 4)
            acc_block["weighted_segment_rmse"] = round(result.weighted_segment_rmse, 4)
            acc_block["stratified_segment_rmse"] = {
                str(k): round(v, 4) for k, v in result.stratified_segment_rmse.items()
            }
            all_tier["accuracy"] = acc_block
            mts["tiers"]["all"] = all_tier
            meta["_multi_tier"] = mts

    return {
        "run": run.name,
        "algorithm": meta.get("algorithm"),
        "old_acc": old_acc,
        "new_acc": round(acc_score, 2),
        "old_total": old_total,
        "new_total": round(total, 2),
        "meta": meta,
        "sub_rmse": result.weighted_subpattern_rmse,
        "seg_rmse": result.weighted_segment_rmse,
        "n": len(keys),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Recompute ACC after a bucketing change.")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)

    by_path = load_dataset()
    print("%-30s %8s %8s %8s %8s" % ("算法", "旧ACC", "新ACC", "旧总分", "新总分"))
    print("-" * 72)
    changed = 0
    for run in sorted(ROOT.glob("results_*_standard")):
        info = recompute(run, by_path)
        if not info:
            continue
        changed += 1
        print("%-30s %8s %8s %8s %8s" % (
            str(info["algorithm"])[:30], info["old_acc"], info["new_acc"],
            info["old_total"], info["new_total"]))
        if args.apply:
            path = run / "cab_benchmark_result.json"
            shutil.copy2(path, path.with_suffix(".json.bak"))
            payload = dict(info["meta"])
            mts = payload.pop("_multi_tier", None)
            path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            if mts is not None:
                sp = run / "cab_multi_tier_summary.json"
                shutil.copy2(sp, sp.with_suffix(".json.bak"))
                sp.write_text(json.dumps(mts, ensure_ascii=False, indent=2), encoding="utf-8")
    print("-" * 72)
    print("%d run(s) %s" % (changed, "rewritten" if args.apply else "inspected; pass --apply to write"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())