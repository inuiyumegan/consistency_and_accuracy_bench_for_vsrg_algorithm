#!/usr/bin/env python3
"""Fine-grained ND physical span curve (10 algorithms).

For every non-LN, non-course chart, each algorithm's difficulty-vs-rate curve
(``rate_curves.csv``) is combined with an anchor function (kernel-smoothed
expected->got map from ``predictions.csv``) to estimate the rate multiplier
needed to climb +1.0 ND around the chart's ND. Samples are kernel-averaged on
a 0.1 ND grid per algorithm, then the 10-algorithm median / IQR / cumulative
curve (anchored at ND 6) are written out.

Outputs (under selfcheck/notes/):
    nd_rate_curve_01_10algos.csv
    nd_rate_curve_01_10algos.png

Needs selfcheck/notes/nd_rate_curve_01.csv (previous 6-algo curve) for the
comparison line. Run from anywhere; the script chdir()s to the repo root.
"""
import csv
import os
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy.interpolate import PchipInterpolator
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

os.chdir(Path(__file__).resolve().parents[2])

ALGOS = [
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

def build_anchor_fn(pred_csv: Path, mode: str, sigma: float = 0.75):
    xs, ys = [], []
    with pred_csv.open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if (r["pattern"] or "").strip().lower() in ("ln", "course"):
                continue
            try:
                x, y = float(r["expected"]), float(r["got"])
            except ValueError:
                continue
            if np.isfinite(x) and np.isfinite(y) and (mode == "add" or y > 0):
                xs.append(x); ys.append(y)
    xs, ys = np.array(xs), np.array(ys)
    grid = np.arange(-2.5, 19.51, 0.1)
    vals = np.array([float(np.sum(np.exp(-0.5*((xs-g)/sigma)**2)*ys)/np.sum(np.exp(-0.5*((xs-g)/sigma)**2))) for g in grid])
    vals = np.maximum.accumulate(vals)
    return PchipInterpolator(grid, vals, extrapolate=False)

def load_rate_curves(rc_csv: Path):
    curves = defaultdict(list)
    meta = {}
    with rc_csv.open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if (r["pattern"] or "").strip().lower() in ("ln", "course"):
                continue
            key = r["path"]
            meta[key] = float(r["expected"])
            curves[key].append((float(r["rate"]), float(r["difficulty"])))
    for k in curves:
        curves[k].sort(key=lambda t: t[0])
    return meta, curves

d_grid = np.round(np.arange(-1.0, 17.01, 0.1), 1)
tau = 0.55

algo_curves = {}
for algo_name, folder, mode in ALGOS:
    anchor = build_anchor_fn(Path(folder) / "predictions.csv", mode)
    meta, curves = load_rate_curves(Path(folder) / "rate_curves.csv")
    sample_pts = []
    for key, pts in curves.items():
        d_m = meta[key]
        if d_m < -1.5 or d_m > 17.8:
            continue
        s0, s_lo, s_hi = anchor(d_m), anchor(d_m - 0.5), anchor(d_m + 0.5)
        if not (np.isfinite(s0) and np.isfinite(s_lo) and np.isfinite(s_hi) and s_hi > s_lo):
            continue
        if mode == "mult" and not (s_lo > 0 and s0 > 0):
            continue
        rates = np.array([p[0] for p in pts])
        diffs = np.array([p[1] for p in pts])
        idx1 = np.argmin(np.abs(rates - 1.0))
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
            sample_pts.append((d_m, r_hi / r_lo))

    sd = np.array([p[0] for p in sample_pts])
    sr = np.array([p[1] for p in sample_pts])
    curve = []
    for g in d_grid:
        w = np.exp(-0.5 * ((sd - g) / tau) ** 2)
        curve.append(np.nan if np.sum(w) < 0.5 else float(np.exp(np.sum(w * np.log(sr)) / np.sum(w))))
    algo_curves[algo_name] = np.array(curve)
    print(f"  {algo_name:14s}: valid sample_pts={len(sample_pts)}")

mat10 = np.vstack([algo_curves[a[0]] for a in ALGOS])
med10 = np.nanmedian(mat10, axis=0)
p25 = np.nanpercentile(mat10, 25, axis=0)
p75 = np.nanpercentile(mat10, 75, axis=0)
iqr10 = p75 - p25
med_01 = med10 ** 0.1

idx6 = int(np.argmin(np.abs(d_grid - 6.0)))
cum_log = np.zeros_like(d_grid)
for i in range(idx6 + 1, len(d_grid)):
    cum_log[i] = cum_log[i - 1] + 0.1 * 0.5 * (np.log(med10[i - 1]) + np.log(med10[i]))
for i in range(idx6 - 1, -1, -1):
    cum_log[i] = cum_log[i + 1] - 0.1 * 0.5 * (np.log(med10[i]) + np.log(med10[i + 1]))
cum6 = np.exp(cum_log)

old_med6 = []
with open("selfcheck/notes/nd_rate_curve_01.csv", encoding="utf-8-sig") as f:
    for r in csv.DictReader(f):
        old_med6.append(float(r["r_per_1_nd_median"]))
old_med6 = np.array(old_med6)

out_csv = Path("selfcheck/notes/nd_rate_curve_01_10algos.csv")
headers = ["nd", "r_per_1_nd_median", "r_per_01_nd_median", "iqr_1_nd", "cum_rate_from_6"] + [a[0] for a in ALGOS]
with out_csv.open("w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f)
    w.writerow(headers)
    for i, g in enumerate(d_grid):
        w.writerow([
            f"{g:.1f}", f"{med10[i]:.5f}", f"{med_01[i]:.6f}", f"{iqr10[i]:.5f}", f"{cum6[i]:.5f}",
            *[f"{algo_curves[a[0]][i]:.5f}" for a in ALGOS],
        ])

fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12.5, 8.8), dpi=140, sharex=True)
for algo_name, _, _ in ALGOS:
    ax1.plot(d_grid, algo_curves[algo_name], linewidth=1.1, alpha=0.55, label=algo_name)
ax1.plot(d_grid, old_med6, color="crimson", linestyle="--", linewidth=2.0, label="Prev 6-Algo Median")
ax1.plot(d_grid, med10, color="black", linewidth=2.6, label="10-Algo Ensemble Median")
ax1.fill_between(d_grid, p25, p75, color="gray", alpha=0.20, label="IQR (25%-75%)")
ax1.set_ylabel("Instantaneous Rate per +1.0 ND (r)")
ax1.set_title("Fine-Grained ND Physical Span Curve (10 Algos: +Dan-Overlay, Daniel, Mixed, Treestar-v4)")
ax1.set_ylim(1.01, 1.25)
ax1.grid(True, linestyle="--", alpha=0.4)
ax1.legend(loc="upper right", fontsize=8, ncol=3)

ax2.plot(d_grid, (med_01 - 1.0) * 100.0, color="navy", linewidth=2.2, label="10-Algo Growth per +0.1 ND (%)")
ax2.plot(d_grid, ((old_med6**0.1) - 1.0) * 100.0, color="crimson", linestyle="--", linewidth=1.6, label="Prev 6-Algo (%)")
ax2.fill_between(d_grid, ((p25**0.1) - 1.0)*100.0, ((p75**0.1) - 1.0)*100.0, color="steelblue", alpha=0.2)
ax2.set_ylabel("Growth per +0.1 ND (%)")
ax2.set_xlabel("ND (0.1 step)")
ax2.set_xticks(np.arange(-1, 18, 1))
ax2.grid(True, linestyle="--", alpha=0.4)
ax2.legend(loc="upper right", fontsize=9)

plt.tight_layout()
out_png = Path("selfcheck/notes/nd_rate_curve_01_10algos.png")
plt.savefig(out_png)

tv4 = algo_curves["Treestar-v4"]
print("\nComparison at key ND points:")
for g_target in [0.0, 2.0, 4.0, 6.0, 8.0, 10.0, 10.5, 11.0, 12.0, 13.0, 14.0, 15.0, 16.0, 17.0]:
    idx = int(np.argmin(np.abs(d_grid - g_target)))
    print(f"  ND={d_grid[idx]:4.1f} | 6-algo={old_med6[idx]:.4f}x | 10-algo={med10[idx]:.4f}x | Treestar-v4={tv4[idx]:.4f}x | cum(6.0)={cum6[idx]:.4f}x")
