#!/usr/bin/env python3
"""Recompute the in-scope Accuracy (ISACC) column from the current standard runs.

ISACC is the ACC formula evaluated on the charts that survive an algorithm's
declared scope, with calibration anchors **re-fitted on that subset** and the
structural-inversion penalty **recomputed from those in-scope anchors**. It is
derived here from each run's ``predictions.csv`` (raw ``got`` readings) with
exactly the same primitives the benchmark itself uses, so the number can be
re-derived at any time instead of being pasted in by hand.

Scope semantics (2026-10-18): "排除 LN" means no LN content at all — both
``pattern == ln`` and the LN dan courses (``pattern == course`` /
``subPattern == ln course``). At 832 charts the only LN-course chart was still
filed under ``ln`` and was therefore already excluded; once the dan courses
moved to ``course``, a naive ``pattern:ln`` filter started letting 24 hard LN
charts back in and pulled e.g. Dan-Overlay from 96.6 to 90.1. Excluding them
keeps the column comparable across dataset revisions.

Usage:
    python3 selfcheck/scripts/refresh_isacc.py            # print the table
    python3 selfcheck/scripts/refresh_isacc.py --check     # non-zero if SCOPE_INFO drifted
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from cab.metrics.accuracy import evaluate_accuracy  # noqa: E402
from cab.metrics.scoring import score_accuracy  # noqa: E402
from cab.parser.bench_loader import BenchmarkDataset  # noqa: E402

# display name -> (results dir, nd predicate, scope text)
# display name -> (results dir, nd predicate, scope text, excluded families)
#
# An excluded family removes both the family's own pattern and its dan courses
# (`jack` and `jack course`, `ln` and `ln course`). MinaCalc is rice-only by
# construction: it models neither long notes nor jack speed.
SCOPES = {
    "Mixed": ("results_mixed_standard", lambda nd: 11 <= nd < 17, "排除 LN；11 ≤ ND < 17", ("ln",)),
    "Daniel": ("results_daniel_standard", lambda nd: nd >= 10.5, "排除 LN；ND ≥ 10.5", ("ln",)),
    # xdc1 shares Daniel's denominator: it is trained on the same dan coordinate
    # system and does not model anything below ND 10.5, so the two declare the
    # identical scope (excluding LN content as well).
    "xdc1": ("results_xdc1_standard", lambda nd: nd >= 10.5, "排除 LN；ND ≥ 10.5", ("ln",)),
    "Companella": ("results_companella_standard", lambda nd: 2 < nd < 15, "排除 LN；2 < ND < 15", ("ln",)),
    "MinaCalc-0.68.0": ("results_minacalc_0.68_standard", lambda nd: True, "排除 LN、jack", ("ln", "jack")),
    "MinaCalc-0.70.0": ("results_minacalc_0.70_standard", lambda nd: True, "排除 LN、jack", ("ln", "jack")),
    "MinaCalc-0.72.3": ("results_minacalc_standard", lambda nd: True, "排除 LN、jack", ("ln", "jack")),
    "MinaCalc-0.74.0": ("results_minacalc_0.74_standard", lambda nd: True, "排除 LN、jack", ("ln", "jack")),
    "MinaCalc-0.75.0": ("results_minacalc_0.75_standard", lambda nd: True, "排除 LN、jack", ("ln", "jack")),
    "ISOR": ("results_dan-overlay_3.3.1_standard", lambda nd: 10.5 <= nd <= 16.5, "排除 LN；10.5 ≤ ND ≤ 16.5", ("ln",)),
    # Koishi's model hard-refuses readings outside 11 <= ND < 17 (the shipped
    # predictDetails raises BelowScope/AboveScope rather than clamping), so its
    # declared scope is the model's own window -- the same one Mixed declares.
    # Scored from the *clamped* run so the in-scope subset matches what the
    # algorithm is actually willing to rate.
    "Koishi": ("results_koishi_unclamped_standard", lambda nd: 11 <= nd < 17, "排除 LN；11 ≤ ND < 17", ("ln",)),
}


def is_in_family(sample, family: str) -> bool:
    """True when the sample has content from *family*, including its courses.

    A dan course is filed under `pattern == course` but its `sub_pattern` names
    the family it drills (`ln course`, `jack course`, ...). Treating only
    `pattern == <family>` as a match silently keeps those courses inside a scope
    that claims to exclude the family.
    """
    family = family.lower()
    if sample.pattern.lower() == family:
        return True
    return sample.sub_pattern.lower().startswith(family)


def is_ln(sample) -> bool:
    return is_in_family(sample, "ln")


def compute() -> dict:
    dataset = BenchmarkDataset.load_from_csv(str(ROOT / "samples/4k/uuzs_bench.csv"))
    root = (ROOT / "samples/4k").resolve()
    by_path = {s.file_path.resolve().relative_to(root).as_posix(): s for s in dataset}

    out = {}
    for name, (rel, nd_ok, scope_text, excluded) in SCOPES.items():
        run_dir = ROOT / rel
        meta = json.loads((run_dir / "cab_benchmark_result.json").read_text(encoding="utf-8"))
        got = {}
        with (run_dir / "predictions.csv").open(encoding="utf-8-sig", newline="") as fp:
            for row in csv.DictReader(fp):
                if row["path"] in by_path:
                    got[row["path"]] = float(row["got"])
        keys = [
            p for p in got
            if not any(is_in_family(by_path[p], fam) for fam in excluded)
            and nd_ok(by_path[p].expected)
        ]
        result = evaluate_accuracy(
            [by_path[k] for k in keys], [got[k] for k in keys],
            scale_type=meta.get("scale_type", "auto"),
        )
        score, severity, penalty = score_accuracy(result)
        out[name] = dict(n=len(keys), score=score, rho=result.spearman_rho,
                         wrmse=result.weighted_stratified_rmse,
                         severity=severity, penalty=penalty, scope_text=scope_text)
    return out


def current_scope_info() -> dict:
    src = (ROOT / "selfcheck/scripts/generate_scoreboard_tables.py").read_text(encoding="utf-8")
    block = re.search(r"^SCOPE_INFO = \{(.*?)^\}", src, re.M | re.S).group(1)
    return {m[0]: (m[1], m[2]) for m in re.findall(r'^\s*"([^"]+)":\s*\("([^"]+)",\s*"([^"]*)"\)', block, re.M)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="exit 1 if SCOPE_INFO no longer matches")
    args = ap.parse_args()

    new = compute()
    old = current_scope_info()

    print(f"{'算法':<16}{'n':>5}{'rho':>8}{'wRMSE':>9}{'S':>8}{'罚':>7}{'ISACC':>8}")
    drift = False
    for name, v in new.items():
        print(f"{name:<16}{v['n']:>5}{v['rho']:>8.4f}{v['wrmse']:>9.4f}{v['severity']:>8.4f}"
              f"{v['penalty']:>7.2f}{v['score']:>8.2f}")
        if name not in old:
            print(f"    [drift] {name}: not present in SCOPE_INFO")
            drift = True
        elif abs(float(old[name][0]) - v["score"]) > 0.005:
            print(f"    [drift] {name}: SCOPE_INFO {old[name][0]} vs computed {v['score']:.2f}")
            drift = True
        elif old[name][1].strip() != str(v["scope_text"]).strip():
            print(f"    [drift] {name}: scope text differs from SCOPE_INFO")
            drift = True

    # A row that disappeared from SCOPES is drift too: its published ISACC would
    # silently keep an obsolete value forever (CODE_REVIEW P1-42).
    for name in old:
        if name not in new:
            print(f"    [drift] {name}: listed in SCOPE_INFO but no longer computed")
            drift = True

    print("\n# SCOPE_INFO rows (paste into generate_scoreboard_tables.py)")
    for name, v in new.items():
        print(f'    "{name}": ("{v["score"]:.2f}", "{v["scope_text"]}"),')

    if args.check and drift:
        print("\n!! SCOPE_INFO drifts from the current runs")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
