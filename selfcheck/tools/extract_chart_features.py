#!/usr/bin/env python3
"""Extract per-chart physical features for ML experiments.

Every feature here is derived from `[HitObjects]` / `[TimingPoints]` /
`[Difficulty]` only -- never from metadata, never from the filename. That is
what makes a model trained on these features immune to the label leakage
described in `selfcheck/scripts/build_test_dataset.py`.

Usage
-----
    PYTHONPATH=. python3 selfcheck/tools/extract_chart_features.py \
        --dataset selfcheck/test --out /tmp/features.json
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from cab.parser.osu_parser import Beatmap  # noqa: E402

#: Feature names produced per chart, in a stable order.
FEATURE_NAMES: tuple[str, ...] = (
    "n", "dur", "nps",
    "nps_p50", "nps_p90", "nps_p99", "nps_max", "nps_sd",
    "chord1", "chord2", "chord3", "chord4", "chord_mean", "chord_max",
    "col_sd",
    "jack_p10", "jack_med", "jack_share_fast",
    "gap_p5", "gap_p25", "gap_med",
    "ln_ratio", "ln_len_med", "ln_len_max", "ln_short_share",
    "hand_switch",
)


def extract(beatmap: Beatmap) -> dict[str, float] | None:
    """Compute the feature dict for one parsed beatmap."""
    objs = sorted(beatmap.hit_objects, key=lambda o: o.time)
    n = len(objs)
    if n == 0:
        return None

    duration = max(beatmap.duration_seconds, 1.0)
    times = np.array([o.time for o in objs], dtype=float)
    cols = np.array([o.column for o in objs], dtype=int)
    is_ln = np.array([o.is_ln for o in objs], dtype=bool)
    lens = np.array(
        [(o.end_time - o.time) if o.is_ln else 0 for o in objs], dtype=float
    )

    f: dict[str, float] = {"n": n, "dur": duration, "nps": n / duration}

    # --- density, in one-second buckets -------------------------------------
    bins = np.arange(times[0], times[-1] + 1000.0, 1000.0)
    if len(bins) > 1:
        hist, _ = np.histogram(times, bins=bins)
        hist = hist.astype(float)
        f["nps_p50"] = float(np.percentile(hist, 50))
        f["nps_p90"] = float(np.percentile(hist, 90))
        f["nps_p99"] = float(np.percentile(hist, 99))
        f["nps_max"] = float(hist.max())
        f["nps_sd"] = float(hist.std())
    else:
        for key in ("nps_p50", "nps_p90", "nps_p99", "nps_max", "nps_sd"):
            f[key] = 0.0

    # --- chord size mix ------------------------------------------------------
    _, counts = np.unique(times, return_counts=True)
    total = len(counts)
    for k in (1, 2, 3, 4):
        f[f"chord{k}"] = float((counts == k).sum()) / total if total else 0.0
    f["chord_mean"] = float(counts.mean()) if total else 0.0
    f["chord_max"] = float(counts.max()) if total else 0.0

    # --- column balance ------------------------------------------------------
    f["col_sd"] = float(np.bincount(cols, minlength=4).astype(float).std())

    # --- jack: same-column repeat gaps --------------------------------------
    jack_gaps: list[float] = []
    for c in range(4):
        tc = np.sort(times[cols == c])
        if len(tc) > 1:
            jack_gaps.extend(np.diff(tc).tolist())
    if jack_gaps:
        jg = np.array(jack_gaps, dtype=float)
        jg = jg[jg < 2000.0]
    if jack_gaps and len(jg):
        f["jack_p10"] = float(np.percentile(jg, 10))
        f["jack_med"] = float(np.median(jg))
        f["jack_share_fast"] = float((jg < 200.0).mean())
    else:
        f["jack_p10"] = f["jack_med"] = f["jack_share_fast"] = 0.0

    # --- global inter-note gaps ---------------------------------------------
    gaps = np.diff(times)
    gaps = gaps[gaps < 2000.0]
    f["gap_p5"] = float(np.percentile(gaps, 5)) if len(gaps) else 0.0
    f["gap_p25"] = float(np.percentile(gaps, 25)) if len(gaps) else 0.0
    f["gap_med"] = float(np.median(gaps)) if len(gaps) else 0.0

    # --- long notes ----------------------------------------------------------
    f["ln_ratio"] = float(is_ln.mean()) if n else 0.0
    if is_ln.any():
        ln = lens[is_ln]
        f["ln_len_med"] = float(np.median(ln))
        f["ln_len_max"] = float(ln.max())
        f["ln_short_share"] = float((ln < 80.0).mean())
    else:
        f["ln_len_med"] = f["ln_len_max"] = f["ln_short_share"] = 0.0

    # --- hand alternation ----------------------------------------------------
    if n > 1:
        hand = (cols >= 2).astype(int)
        f["hand_switch"] = float((np.diff(hand) != 0).mean())
    else:
        f["hand_switch"] = 0.0

    return f


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Extract chart features.")
    ap.add_argument("--dataset", default=str(ROOT / "selfcheck" / "test"),
                    help="directory holding the .osu files (default: selfcheck/test)")
    ap.add_argument("--labels", default=None,
                    help="labels CSV (default: <dataset>/labels.csv)")
    ap.add_argument("--out", default="/tmp/features.json")
    args = ap.parse_args(argv)

    dataset = Path(args.dataset)
    labels_path = Path(args.labels) if args.labels else dataset / "labels.csv"
    if not labels_path.exists():
        print(f"error: labels not found: {labels_path}", file=sys.stderr)
        return 2

    rows = list(csv.DictReader(labels_path.open(encoding="utf-8-sig", newline="")))
    out: list[dict] = []
    failed = 0

    for i, row in enumerate(rows, start=1):
        path = dataset / row["file"]
        try:
            beatmap = Beatmap.parse(str(path))
        except Exception as exc:  # noqa: BLE001 - report and continue
            print(f"  [skip] {row['file']}: {exc}", file=sys.stderr)
            failed += 1
            continue
        feats = extract(beatmap)
        if feats is None:
            failed += 1
            continue
        feats["file"] = row["file"]
        feats["expected"] = float(row["expected"])
        feats["pattern"] = row["pattern"]
        # traceability + grouped CV only
        feats["orig_path"] = row.get("orig_path", "")
        out.append(feats)
        if i % 200 == 0:
            print(f"  {i}/{len(rows)}")

    Path(args.out).write_text(json.dumps(out, ensure_ascii=False))
    print(f"features : {len(out)} charts x {len(FEATURE_NAMES)} features")
    print(f"failed   : {failed}")
    print(f"output   : {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
