#!/usr/bin/env python3
"""Fine-grained ND physical-span curve, measured through rate scaling.

Answers one question with numbers: how much faster must a chart physically be
for the difficulty to rise by one ND?

For each chart in a run's rate_curves.csv the tool looks up the reading at
rate=1.0, asks the run's own anchor curve what ND+-0.5 corresponds to, and
solves the rate curve for those two targets. The ratio r_hi/r_lo is how much
extra rate one ND of difficulty costs on that chart. Per-algorithm curves are
then smoothed over ND (Gaussian kernel, log domain) and combined by median.

Two ways a rating model scales:
  mult  output is a star rating, so a +1 ND step multiplies it
        (xdc1, SRR, Arily, Enissay, Interlude, Treestar, Koishi)
  add   output is a dan level, so a +1 ND step adds a constant
        (Dan-Overlay, Daniel, Mixed)

Mixing the two without this distinction silently mis-scales every add-type
algorithm.

Usage
-----
    # the ten-algorithm ensemble (default output paths)
    PYTHONPATH=. python3 selfcheck/tools/nd_span_curve.py --preset tenalgo

    # one algorithm, no plotting
    PYTHONPATH=. python3 selfcheck/tools/nd_span_curve.py \
        --algo "Koishi=results_koishi_unclamped_quick:mult" --no-plot

    # Koishi beside the ensemble it is being compared against
    PYTHONPATH=. python3 selfcheck/tools/nd_span_curve.py \
        --algo "Koishi=results_koishi_unclamped_quick:mult" \
        --algo "Daniel=results_daniel_standard:add" \
        --out-csv /tmp/span_koishi.csv --out-png /tmp/span_koishi.png
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

import numpy as np
from scipy.interpolate import PchipInterpolator

ROOT = Path(__file__).resolve().parents[2]

#: name -> (results directory, scaling mode)
PRESET_TENALGO: List[Tuple[str, str, str]] = [
    ("xdc1", "results_xdc1_new_standard", "mult"),
    ("SRR", "results_sunny-rs_standard", "mult"),
    ("Arily", "results_arily_standard", "mult"),
    ("Enissay-Exp", "results_enissay_experimental_standard", "mult"),
    ("Enissay-Test", "results_enissay_test_standard", "mult"),
    ("Interlude", "results_interlude_standard", "mult"),
    ("Treestar-v4", "results_treestar_v4_curve", "mult"),
    ("Dan-Overlay", "results_dan-overlay_standard", "add"),
    ("Daniel", "results_daniel_standard", "add"),
    ("Mixed", "results_mixed_standard", "add"),
]

D_GRID = np.round(np.arange(-1.0, 17.01, 0.1), 1)
TAU = 0.55


def build_anchor_fn(pred_csv: Path, mode: str, sigma: float = 0.75):
    """Smooth ND -> model-reading curve from a run's own predictions.

    Gaussian kernel smoothing over the per-chart (expected, got) pairs, forced
    monotonic, then PCHIP-interpolated. Monotonicisation is not cosmetic: several
    algorithms dip locally, and an anchor that dips would make the +-0.5 ND
    bracket invert sign and produce nonsense spans.
    """
    xs, ys = [], []
    with pred_csv.open(encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            if (row["pattern"] or "").strip().lower() in ("ln", "course"):
                continue
            try:
                x, y = float(row["expected"]), float(row["got"])
            except ValueError:
                continue
            if np.isfinite(x) and np.isfinite(y) and (mode == "add" or y > 0):
                xs.append(x)
                ys.append(y)
    if not xs:
        raise SystemExit(f"no usable rows in {pred_csv}")
    xs, ys = np.array(xs), np.array(ys)
    grid = np.arange(-2.5, 19.51, 0.1)
    vals = np.array([
        float(np.sum(np.exp(-0.5 * ((xs - g) / sigma) ** 2) * ys)
              / np.sum(np.exp(-0.5 * ((xs - g) / sigma) ** 2)))
        for g in grid
    ])
    vals = np.maximum.accumulate(vals)
    return PchipInterpolator(grid, vals, extrapolate=False)


def load_rate_curves(rc_csv: Path):
    curves: Dict[str, List[Tuple[float, float]]] = defaultdict(list)
    meta: Dict[str, float] = {}
    with rc_csv.open(encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            if (row["pattern"] or "").strip().lower() in ("ln", "course"):
                continue
            key = row["path"]
            meta[key] = float(row["expected"])
            curves[key].append((float(row["rate"]), float(row["difficulty"])))
    for key in curves:
        curves[key].sort(key=lambda pair: pair[0])
    return meta, curves


def algorithm_curve(name: str, folder: str, mode: str) -> Tuple[np.ndarray, int]:
    """Return the per-ND span curve for one algorithm, plus its sample count."""
    run = ROOT / folder
    if not (run / "predictions.csv").is_file():
        raise SystemExit(f"{name}: missing {run / 'predictions.csv'}")
    anchor = build_anchor_fn(run / "predictions.csv", mode)
    meta, curves = load_rate_curves(run / "rate_curves.csv")

    sample_points: List[Tuple[float, float]] = []
    for key, points in curves.items():
        d_m = meta[key]
        if d_m < -1.5 or d_m > 17.8:
            continue
        s0 = anchor(d_m)
        s_lo = anchor(d_m - 0.5)
        s_hi = anchor(d_m + 0.5)
        if not (np.isfinite(s0) and np.isfinite(s_lo) and np.isfinite(s_hi) and s_hi > s_lo):
            continue
        if mode == "mult" and not (s_lo > 0 and s0 > 0):
            continue
        rates = np.array([pair[0] for pair in points])
        diffs = np.array([pair[1] for pair in points])
        idx1 = int(np.argmin(np.abs(rates - 1.0)))
        if abs(rates[idx1] - 1.0) > 1e-3:
            continue
        y1 = diffs[idx1]
        if mode == "mult":
            if y1 <= 0:
                continue
            y_lo = y1 * (float(s_lo) / float(s0))
            y_hi = y1 * (float(s_hi) / float(s0))
        else:
            y_lo = y1 + (float(s_lo) - float(s0))
            y_hi = y1 + (float(s_hi) - float(s0))
        y_mono = np.maximum.accumulate(diffs)
        if y_lo < y_mono[0] or y_hi > y_mono[-1]:
            continue
        r_lo = float(np.interp(y_lo, y_mono, rates))
        r_hi = float(np.interp(y_hi, y_mono, rates))
        if r_lo > 0 and r_hi > r_lo:
            sample_points.append((d_m, r_hi / r_lo))

    sd = np.array([pair[0] for pair in sample_points])
    sr = np.array([pair[1] for pair in sample_points])
    curve = []
    for g in D_GRID:
        if len(sd) == 0:
            curve.append(np.nan)
            continue
        w = np.exp(-0.5 * ((sd - g) / TAU) ** 2)
        curve.append(
            np.nan if np.sum(w) < 0.5
            else float(np.exp(np.sum(w * np.log(sr)) / np.sum(w)))
        )
    return np.array(curve), len(sample_points)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="ND physical-span curve from rate scaling.")
    ap.add_argument("--preset", choices=("tenalgo",), default=None,
                    help="bundled algorithm set (tenalgo = the published 10-algorithm ensemble)")
    ap.add_argument("--algo", action="append", default=[],
                    metavar="NAME=DIR:MODE",
                    help="add an algorithm, e.g. 'Koishi=results_koishi_unclamped_quick:mult'")
    ap.add_argument("--out-csv", type=Path, default=None)
    ap.add_argument("--out-png", type=Path, default=None)
    ap.add_argument("--no-plot", action="store_true", help="skip the figure (numpy only)")
    ap.add_argument("--baseline", type=Path, default=None,
                    help="previous nd_rate_curve CSV to overlay as a reference")
    args = ap.parse_args(argv)

    algos: List[Tuple[str, str, str]] = []
    if args.preset == "tenalgo":
        algos.extend(PRESET_TENALGO)
    for spec in args.algo:
        try:
            name, rest = spec.split("=", 1)
            folder, mode = rest.rsplit(":", 1)
        except ValueError:
            ap.error(f"--algo must look like NAME=DIR:MODE, got {spec!r}")
        if mode not in ("mult", "add"):
            ap.error(f"mode must be 'mult' or 'add', got {mode!r}")
        algos.append((name, folder, mode))
    if not algos:
        ap.error("give --preset tenalgo and/or at least one --algo")

    curves: Dict[str, np.ndarray] = {}
    for name, folder, mode in algos:
        try:
            curve, n = algorithm_curve(name, folder, mode)
        except SystemExit as exc:
            print(f"  {name:16s}: skipped ({exc})", file=sys.stderr)
            continue
        curves[name] = curve
        print(f"  {name:16s}: valid sample_pts={n}")
    if not curves:
        print("no algorithm produced a curve", file=sys.stderr)
        return 2

    names = [name for name, _, _ in algos if name in curves]
    matrix = np.vstack([curves[name] for name in names])
    with np.errstate(all="ignore"):
        med = np.nanmedian(matrix, axis=0) if len(names) > 1 else matrix[0]
        p25 = np.nanpercentile(matrix, 25, axis=0) if len(names) > 1 else matrix[0]
        p75 = np.nanpercentile(matrix, 75, axis=0) if len(names) > 1 else matrix[0]
    iqr = p75 - p25

    # Cumulate from ND=6 so the column reads "rate relative to a 6-dan chart".
    with np.errstate(all="ignore"):
        log_med = np.log(med)
        idx6 = int(np.argmin(np.abs(D_GRID - 6.0)))
        cum_log = np.zeros_like(D_GRID)
        for i in range(idx6 + 1, len(D_GRID)):
            if np.isfinite(log_med[i - 1]) and np.isfinite(log_med[i]):
                cum_log[i] = cum_log[i - 1] + 0.1 * 0.5 * (log_med[i - 1] + log_med[i])
            else:
                cum_log[i] = cum_log[i - 1]
        for i in range(idx6 - 1, -1, -1):
            if np.isfinite(log_med[i]) and np.isfinite(log_med[i + 1]):
                cum_log[i] = cum_log[i + 1] - 0.1 * 0.5 * (log_med[i] + log_med[i + 1])
            else:
                cum_log[i] = cum_log[i + 1]
        cum = np.exp(cum_log)

    out_csv = args.out_csv or (ROOT / "selfcheck" / "notes" / "nd_rate_curve_01.csv")
    with out_csv.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["nd", "r_per_1_nd_median", "r_per_01_nd_median",
                         "iqr_1_nd", "cum_rate_from_6", *names])
        for i, g in enumerate(D_GRID):
            writer.writerow([
                f"{g:.1f}",
                f"{med[i]:.5f}", f"{med[i] ** 0.1:.6f}", f"{iqr[i]:.5f}", f"{cum[i]:.5f}",
                *[f"{curves[name][i]:.5f}" for name in names],
            ])
    print(f"\ncsv -> {out_csv}")

    baseline = None
    if args.baseline and args.baseline.is_file():
        # Re-index the reference onto our grid: an older export may span a
        # different ND range (the 10-algorithm file starts at 0.0, this tool at
        # -1.0), so a positional slice would silently shift the overlay.
        base_nd, base_r = [], []
        for row in csv.DictReader(args.baseline.open(encoding="utf-8-sig")):
            try:
                base_nd.append(round(float(row["nd"]), 1))
                base_r.append(float(row["r_per_1_nd_median"]))
            except (KeyError, ValueError):
                continue
        lookup = dict(zip(base_nd, base_r))
        baseline = np.array([lookup.get(round(float(g), 1), np.nan) for g in D_GRID])

    if not args.no_plot:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12.5, 8.8), dpi=140, sharex=True)
        for name in names:
            ax1.plot(D_GRID, curves[name], linewidth=1.1, alpha=0.55, label=name)
        if baseline is not None:
            ax1.plot(D_GRID, baseline, color="crimson", linestyle="--",
                     linewidth=2.0, label="Previous ensemble")
        ax1.plot(D_GRID, med, color="black", linewidth=2.6, label="Ensemble median")
        ax1.fill_between(D_GRID, p25, p75, color="gray", alpha=0.20, label="IQR (25%-75%)")
        ax1.set_ylabel("Instantaneous Rate per +1.0 ND (r)")
        ax1.set_title("Fine-Grained ND Physical Span Curve")
        ax1.set_ylim(1.01, 1.30)
        ax1.grid(True, linestyle="--", alpha=0.4)
        ax1.legend(loc="upper right", fontsize=8, ncol=3)

        ax2.plot(D_GRID, (med ** 0.1 - 1.0) * 100.0, color="navy", linewidth=2.2,
                 label="Growth per +0.1 ND (%)")
        if baseline is not None:
            ax2.plot(D_GRID, (baseline ** 0.1 - 1.0) * 100.0,
                     color="crimson", linestyle="--", linewidth=1.6, label="Previous (%)")
        ax2.set_ylabel("Growth per +0.1 ND (%)")
        ax2.set_xlabel("ND (0.1 step)")
        ax2.set_xticks(np.arange(-1, 18, 1))
        ax2.grid(True, linestyle="--", alpha=0.4)
        ax2.legend(loc="upper right", fontsize=9)

        plt.tight_layout()
        out_png = args.out_png or (ROOT / "selfcheck" / "notes" / "nd_rate_curve_01.png")
        plt.savefig(out_png)
        print(f"png -> {out_png}")

    print("\nComparison at key ND points:")
    for target in (0.0, 2.0, 4.0, 6.0, 8.0, 10.0, 12.0, 13.0, 14.0, 15.0, 16.0, 17.0):
        idx = int(np.argmin(np.abs(D_GRID - target)))
        extra = "".join(f" | {name}={curves[name][idx]:.4f}x" for name in names)
        base = ""
        if baseline is not None and np.isfinite(baseline[idx]):
            base = f" | prev={baseline[idx]:.4f}x"
        print(f"  ND={D_GRID[idx]:4.1f} | r={med[idx]:.4f}x | cum(6)={cum[idx]:.4f}x{base}{extra}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
