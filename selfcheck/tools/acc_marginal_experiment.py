#!/usr/bin/env python3
"""Compare the current ACC formula with a difficulty-marginal variant (offline).

Reads an existing run's predictions.csv and recomputes accuracy under two
formulations without touching the scoring pipeline:

  current   what the benchmark ships today -- Spearman rho (60) + the
            sub-pattern-balanced calibrated RMSE (40), minus the macro penalty.

  marginal  the proposal: keep the sub-pattern marginal, ADD a difficulty-segment
            marginal, and blend the two, instead of crossing them and living with
            200+ mostly-singleton cells.

Both marginals are scored on the identical monotone-decreasing curve
exp(-decay * max(0, rmse - baseline)) so their units match; the blend weight is
explicit (--seg-weight, 0 reproduces the current formula).

Usage
-----
    PYTHONPATH=. python3 selfcheck/tools/acc_marginal_experiment.py \
        --run results_xdc1_new_standard

    PYTHONPATH=. python3 selfcheck/tools/acc_marginal_experiment.py --all --sweep
"""

from __future__ import annotations

import argparse
import csv
import math
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

import numpy as np
from scipy import stats

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from cab.metrics.accuracy import (  # noqa: E402
    DEFAULT_PATTERN_WEIGHT,
    PATTERN_WEIGHTS,
    normalize_sub_pattern,
    sub_pattern_ratio,
)
from cab.metrics.calibration import ScaleCalibrator  # noqa: E402
from cab.metrics.macro_inversion import macro_inversion_severity  # noqa: E402
from cab.metrics.scoring import (  # noqa: E402
    ACC_RMSE_BASELINE,
    ACC_RMSE_DECAY,
    MACRO_INVERSION_PENALTY_CAP,
    MACRO_INVERSION_PENALTY_SCALE,
)

#: Difficulty bins start at -2.5 and are 1.0 wide, so an edge lands on every
#: .5 and the bins tile the real -2.0..18.3 range without a stray half-width bin.
SEG_ORIGIN = -2.5
SEG_WIDTH = 1.0


def segment_of(expected: float) -> float:
    k = math.floor((expected - SEG_ORIGIN) / SEG_WIDTH)
    return round(SEG_ORIGIN + k * SEG_WIDTH, 1)


@dataclass
class Row:
    path: str
    pattern: str
    sub_pattern: str
    expected: float
    got: float
    calibrated: float = 0.0

    @property
    def segment(self) -> float:
        return segment_of(self.expected)

    @property
    def diff(self) -> float:
        return self.calibrated - self.expected

def load_run(run: Path) -> List[Row]:
    """Read predictions.csv and calibrate into ND space the way the bench does."""
    rows: List[Row] = []
    with (run / "predictions.csv").open(encoding="utf-8-sig") as handle:
        for record in csv.DictReader(handle):
            got = (record.get("got") or "").strip()
            if not got:
                continue
            try:
                rows.append(Row(
                    path=record["path"],
                    pattern=(record.get("pattern") or "").strip().lower(),
                    sub_pattern=normalize_sub_pattern(record.get("subPattern") or ""),
                    expected=float(record["expected"]),
                    got=float(got),
                ))
            except (KeyError, ValueError):
                continue
    if not rows:
        return rows
    expected = np.array([r.expected for r in rows], dtype=float)
    got = np.array([r.got for r in rows], dtype=float)
    result = ScaleCalibrator().calibrate(expected, got, is_nd_native=False, scale_type="auto")
    for row, value in zip(rows, result.predict(got)):
        row.calibrated = float(value)
    return rows


def score_curve(rmse: float) -> float:
    """The 0-100 sub-score the benchmark already uses for one RMSE."""
    return 100.0 * math.exp(-ACC_RMSE_DECAY * max(0.0, rmse - ACC_RMSE_BASELINE))


def sub_pattern_marginal(rows: Sequence[Row]):
    """Family-balanced sub-pattern RMSE (the current scoring value)."""
    buckets: Dict[str, Dict[str, List[float]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        buckets[row.pattern][row.sub_pattern].append(row.diff)

    per_family: Dict[str, Dict[str, float]] = {}
    counts: Dict[str, Dict[str, int]] = {}
    num = den = 0.0
    for family, subs in buckets.items():
        fam_w = PATTERN_WEIGHTS.get(family, DEFAULT_PATTERN_WEIGHT)
        ratios = {}
        for sub, diffs in subs.items():
            rmse = float(np.sqrt(np.mean(np.square(diffs))))
            per_family.setdefault(family, {})[sub] = rmse
            counts.setdefault(family, {})[sub] = len(diffs)
            ratios[sub] = sub_pattern_ratio(sub)
        total = sum(ratios.values())
        if total <= 0:
            continue
        den += fam_w
        for sub, ratio in ratios.items():
            num += fam_w * (ratio / total) * per_family[family][sub]
    return (num / den if den > 0 else float("nan")), per_family, counts


def segment_marginal(rows: Sequence[Row]):
    """Sample-weighted RMSE across 1.0-wide difficulty segments."""
    buckets: Dict[float, List[float]] = defaultdict(list)
    for row in rows:
        buckets[row.segment].append(row.diff)
    per_seg = {seg: float(np.sqrt(np.mean(np.square(d)))) for seg, d in buckets.items()}
    counts = {seg: len(d) for seg, d in buckets.items()}
    total = sum(counts.values())
    if total == 0:
        return float("nan"), per_seg, counts
    weighted = sum(per_seg[seg] * counts[seg] for seg in per_seg) / total
    return weighted, per_seg, counts


def macro_penalty(rows: Sequence[Row]) -> float:
    """Structural-inversion penalty from the run's own anchors."""
    if not rows:
        return 0.0
    expected = np.array([r.expected for r in rows], dtype=float)
    got = np.array([r.got for r in rows], dtype=float)
    result = ScaleCalibrator().calibrate(expected, got, is_nd_native=False, scale_type="auto")
    anchors = result.raw_anchors or result.pava_anchors or {}
    severity = macro_inversion_severity(anchors) or 0.0
    return min(MACRO_INVERSION_PENALTY_CAP, MACRO_INVERSION_PENALTY_SCALE * float(severity))

def evaluate(run: Path, seg_weight: float) -> Dict[str, object]:
    rows = load_run(run)
    if not rows:
        return {"run": run.name, "error": "no usable rows"}

    expected = np.array([r.expected for r in rows], dtype=float)
    got = np.array([r.got for r in rows], dtype=float)
    rho = float(stats.spearmanr(got, expected).statistic)
    if not math.isfinite(rho):
        rho = 0.0

    sub_rmse, per_sub, sub_counts = sub_pattern_marginal(rows)
    seg_rmse, per_seg, seg_counts = segment_marginal(rows)
    penalty = macro_penalty(rows)

    current = 60.0 * max(0.0, rho) ** 2 + 40.0 * math.exp(
        -ACC_RMSE_DECAY * max(0.0, sub_rmse - ACC_RMSE_BASELINE)
    )
    current = max(0.0, min(100.0, current)) - penalty

    sub_pts = score_curve(sub_rmse)
    seg_pts = score_curve(seg_rmse)
    blended = (1.0 - seg_weight) * sub_pts + seg_weight * seg_pts
    marginal = 60.0 * max(0.0, rho) ** 2 + 0.4 * blended
    marginal = max(0.0, min(100.0, marginal)) - penalty

    return {
        "run": run.name,
        "n": len(rows),
        "rho": rho,
        "sub_rmse": sub_rmse,
        "seg_rmse": seg_rmse,
        "penalty": penalty,
        "current": current,
        "marginal": marginal,
        "delta": marginal - current,
        "per_seg": per_seg,
        "seg_counts": seg_counts,
    }


def discover_runs() -> List[Path]:
    return [p for p in sorted(ROOT.glob("results_*_standard"))
            if (p / "predictions.csv").is_file()]


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="ACC marginal experiment (offline).")
    ap.add_argument("--run", action="append", default=[], type=Path,
                    help="results directory (repeatable)")
    ap.add_argument("--all", action="store_true", help="every results_*_standard dir")
    ap.add_argument("--seg-weight", type=float, default=0.4,
                    help="weight of the difficulty marginal (0 reproduces current)")
    ap.add_argument("--sweep", action="store_true", help="sweep several weights")
    ap.add_argument("--segments", action="store_true", help="print the per-segment table")
    args = ap.parse_args(argv)

    runs = list(args.run) if args.run else (discover_runs() if args.all else [])
    if not runs:
        ap.error("give --run DIR and/or --all")
    runs = [r if r.is_absolute() else (ROOT / r) for r in runs]

    if args.sweep:
        weights = [0.0, 0.2, 0.3, 0.4, 0.5, 0.6]
        header = "%-34s " % "run" + " ".join("w=%.1f" % w for w in weights)
        print("ACC under different segment weights (w=0.0 reproduces the current formula)")
        print(header)
        print("-" * len(header))
        for run in runs:
            cells = []
            for weight in weights:
                info = evaluate(run, weight)
                cells.append("%6.2f" % info["marginal"] if "error" not in info else "   ERR")
            print("%-34s " % run.name + " ".join(cells))
        return 0

    head = ("%-32s %5s %7s %7s %7s %6s %8s %9s %7s"
            % ("run", "n", "rho", "sub", "seg", "pen", "current", "marginal", "delta"))
    print(head)
    print("-" * 100)
    deltas = []
    for run in runs:
        info = evaluate(run, args.seg_weight)
        if "error" in info:
            print("%-32s %s" % (run.name, info["error"]))
            continue
        deltas.append(float(info["delta"]))
        print("%-32s %5d %7.4f %7.4f %7.4f %6.2f %8.2f %9.2f %+7.2f" % (
            run.name, info["n"], info["rho"], info["sub_rmse"], info["seg_rmse"],
            info["penalty"], info["current"], info["marginal"], info["delta"]))
    if deltas:
        print("-" * 100)
        print("%-32s %5s %7s %7s %7s %6s %8s %9s %+7.2f" % (
            "MEAN DELTA", "", "", "", "", "", "", "", sum(deltas) / len(deltas)))

    if args.segments:
        for run in runs:
            info = evaluate(run, args.seg_weight)
            if "error" in info:
                continue
            print()
            print("per-segment RMSE -- %s" % run.name)
            for seg in sorted(info["per_seg"]):
                bar = "#" * min(50, int(info["per_seg"][seg] * 25))
                print("  [%5.1f,%5.1f)  n=%3d  rmse=%6.3f  %s" % (
                    seg, seg + 1.0, info["seg_counts"][seg], info["per_seg"][seg], bar))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
