#!/usr/bin/env python3
"""Render the ND physical-span figure in the published style.

The data comes from nd_span_curve.py; this script only draws. It exists so the
figure can be regenerated without re-running the numeric pipeline, and to keep
one canonical look: pale thin lines per algorithm, a black ensemble median, a
grey IQR band, and a Koishi overlay on top so a single algorithm can be read
against the ensemble.

Usage
-----
    PYTHONPATH=. python3 selfcheck/tools/plot_nd_span.py \
        --csv selfcheck/notes/nd_rate_curve_01_11algos.csv \
        --out /tmp/span_with_koishi.png

    # highlight a different algorithm
    PYTHONPATH=. python3 selfcheck/tools/plot_nd_span.py \
        --csv ... --highlight Daniel
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path
from typing import Dict, List, Sequence

import numpy as np

ROOT = Path(__file__).resolve().parents[2]

#: Columns that are metrics, not per-algorithm curves.
_METRIC_COLUMNS = ("nd", "r_per_1_nd_median", "r_per_01_nd_median",
                   "iqr_1_nd", "cum_rate_from_6", "cum_rate_from_10")


def load_frame(path: Path) -> tuple[np.ndarray, Dict[str, np.ndarray]]:
    """Read the span CSV into an ND grid plus one array per column."""
    nd: List[float] = []
    columns: Dict[str, List[float]] = {}
    with path.open(encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        fieldnames = list(reader.fieldnames or [])
        for row in reader:
            try:
                nd.append(float(row["nd"]))
            except (KeyError, ValueError):
                continue
            for name in fieldnames:
                if name == "nd":
                    continue
                columns.setdefault(name, []).append(
                    float(row[name]) if (row.get(name) or "").strip() else np.nan
                )
    frame = {name: np.array(values, dtype=float) for name, values in columns.items()}
    return np.array(nd), frame


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Plot the ND physical-span curve.")
    ap.add_argument("--csv", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--highlight", default="Koishi",
                    help="algorithm drawn on top in colour (default: Koishi)")
    ap.add_argument("--title", default=None)
    ap.add_argument("--baseline", type=Path, default=None,
                    help="older span CSV to draw as a dashed reference")
    ap.add_argument("--baseline-label", default="Previous ensemble")
    ap.add_argument("--ymax", type=float, default=1.30)
    args = ap.parse_args(argv)

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    nd, frame = load_frame(args.csv)
    algos = [name for name in frame if name not in _METRIC_COLUMNS]
    if not algos:
        raise SystemExit(f"no algorithm columns found in {args.csv}")

    med = frame["r_per_1_nd_median"]
    # The export stores iqr_1_nd but not the two quartiles separately, and
    # iqr = p75 - p25 cannot be split back.  Recomputing both from the
    # per-algorithm columns is exact, so derive them instead of reconstructing.
    matrix = np.vstack([frame[name] for name in algos])
    with np.errstate(all="ignore"):
        p25 = np.nanpercentile(matrix, 25, axis=0)
        p75 = np.nanpercentile(matrix, 75, axis=0)

    highlight = args.highlight if args.highlight in frame else None
    others = [name for name in algos if name != highlight]

    baseline = None
    if args.baseline and args.baseline.is_file():
        b_nd, b_frame = load_frame(args.baseline)
        lookup = dict(zip(np.round(b_nd, 1), b_frame["r_per_1_nd_median"]))
        baseline = np.array([lookup.get(round(float(g), 1), np.nan) for g in nd])

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(13.0, 9.2), dpi=150, sharex=True)

    for name in others:
        ax1.plot(nd, frame[name], linewidth=0.9, alpha=0.35, label=name)
    if baseline is not None:
        ax1.plot(nd, baseline, color="crimson", linestyle="--", linewidth=1.6,
                 alpha=0.9, label=args.baseline_label)
    ax1.plot(nd, med, color="black", linewidth=2.6,
             label="Ensemble median (%d algos)" % len(algos))
    ax1.fill_between(nd, p25, p75, color="gray", alpha=0.20, label="IQR (25%-75%)")
    if highlight:
        ax1.plot(nd, frame[highlight], color="#d62728", linewidth=2.4,
                 label="%s (highlighted)" % highlight, zorder=5)

    ax1.set_ylabel("Instantaneous Rate per +1.0 ND (r)", fontsize=11)
    ax1.set_title(
        args.title or
        "Fine-Grained ND Physical Span Curve (%d algos%s)"
        % (len(algos), ", incl. " + highlight if highlight else ""),
        fontsize=14,
    )
    ax1.set_ylim(1.01, args.ymax)
    ax1.grid(True, linestyle="--", alpha=0.4)
    ax1.legend(loc="upper right", fontsize=8, ncol=3, framealpha=0.9)

    growth_med = (med ** 0.1 - 1.0) * 100.0
    ax2.plot(nd, growth_med, color="navy", linewidth=2.2,
             label="Rate Growth per +0.1 ND (%)")
    ax2.fill_between(nd, (p25 ** 0.1 - 1.0) * 100.0, (p75 ** 0.1 - 1.0) * 100.0,
                     color="steelblue", alpha=0.20)
    if highlight:
        ax2.plot(nd, (frame[highlight] ** 0.1 - 1.0) * 100.0, color="#d62728",
                 linestyle="--", linewidth=1.6, label=f"{highlight} growth (%)")
    if baseline is not None:
        ax2.plot(nd, (baseline ** 0.1 - 1.0) * 100.0, color="crimson",
                 linestyle=":", linewidth=1.4, alpha=0.8,
                 label=f"{args.baseline_label} growth (%)")

    ax2.set_ylabel("Growth per +0.1 ND (%)", fontsize=11)
    ax2.set_xlabel("ND (0.1 step)", fontsize=11)
    ax2.set_xticks(np.arange(-1, 18, 1))
    ax2.grid(True, linestyle="--", alpha=0.4)
    ax2.legend(loc="upper right", fontsize=9)

    plt.tight_layout()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(args.out)
    print("png -> %s" % args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
