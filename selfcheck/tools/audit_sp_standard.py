#!/usr/bin/env python3
"""Audit that every run measured Speed under the *same* standard.

Why
---
SP (Computation Speed) is only comparable across algorithms if every reading
uses the same probe set, the same aggregation, the same curve and -- crucially
-- the same denominator.  The standard is:

    rho  = v_algo / v_MinaCalc-0.72.3     (same 33-chart probe, same session)
    SP   = 100 / (1 + (rho / rho0) ** gamma)

MinaCalc-0.72.3 is the one algorithm allowed to be its own baseline (rho = 1,
SP = 84.80); everything else must be timed against it, in the same batch, so
machine speed and current load state cancel.

This tool re-derives SP from the recorded median and baseline for every result
directory and compares it with the stored ``computed_s_sp``.  A non-zero drift
means the stored score no longer follows the declared curve (curve edited
without a rescore, or a hand-patched number); a missing baseline means the
reading is absolute and therefore machine-dependent.

Usage
-----
    python3 selfcheck/tools/audit_sp_standard.py
    python3 selfcheck/tools/audit_sp_standard.py --glob 'results_*_standard'
    python3 selfcheck/tools/audit_sp_standard.py --backfill-json

``--backfill-json`` adds the provenance fields (baseline_ms_per_s,
baseline_ratio, baseline_algorithm) to ``cab_benchmark_result.json`` for runs
produced before those fields existed.  It is a pure metadata addition: no
score is touched.

Exit codes: 0 = consistent, 1 = drift / missing baseline, 2 = nothing to audit.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cab.metrics.speed_metric import (  # noqa: E402
    SP_HILL_GAMMA,
    SP_HILL_RHO0,
    calculate_speed_score_relative,
)

BASELINE_ALGO = "MinaCalc-0.72.3"
DRIFT_TOL = 0.02  # one hundredth of a point on a 0-100 scale

# Which runs are *entitled* to compare against themselves: the baseline engine
# itself.  Comparing any other version against its own timing would silently
# pin it to 84.80 and hide real speed differences between versions.
def may_self_compare(algo: str) -> bool:
    name = (algo or "").strip().lower()
    # "minacalc" is the CAB-registered build of 0.72.3 (estimator_cli.mjs
    # defaults etternaVersion to 0.72.3); the explicit 0.72.3 label is what
    # --algo-name records for it.
    return name == "minacalc" or "0.72.3" in name


def read_scalars(path: Path) -> Dict[str, str]:
    out: Dict[str, str] = {}
    if not path.exists():
        return out
    with path.open(encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            out[(row.get("key") or "").strip()] = (row.get("value") or "").strip()
    return out


def as_float(raw: Optional[str]) -> Optional[float]:
    if raw in (None, ""):
        return None
    try:
        val = float(raw)
    except ValueError:
        return None
    return val if val == val and abs(val) != float("inf") else None


def audit_one(run_dir: Path) -> Dict[str, Any]:
    scalars = read_scalars(run_dir / "metric_scalars.csv")
    js_path = run_dir / "cab_benchmark_result.json"
    algo = scalars.get("algorithm") or ""
    speed_json: Dict[str, Any] = {}
    if js_path.exists():
        try:
            data = json.loads(js_path.read_text(encoding="utf-8"))
            algo = data.get("algorithm") or algo
            speed_json = data.get("dimension_6_speed") or {}
        except (json.JSONDecodeError, OSError):
            pass

    median = as_float(scalars.get("sp_median_ms_per_s"))
    stored = as_float(scalars.get("computed_s_sp"))
    if stored is None:
        stored = as_float(str(speed_json.get("speed_score", "")))
    # Prefer the ledger; fall back to the JSON for runs written before the
    # ledger existed.
    baseline = as_float(scalars.get("sp_baseline_ms_per_s"))
    if baseline is None:
        baseline = as_float(str(speed_json.get("baseline_ms_per_s", "")))
    ratio_json = as_float(str(speed_json.get("baseline_ratio", "")))
    baseline_algo = (
        scalars.get("sp_baseline_algorithm")
        or str(speed_json.get("baseline_algorithm") or "")
    )

    is_self = median is not None and baseline is not None and abs(median - baseline) < 1e-9
    ratio = (median / baseline) if (median and baseline) else ratio_json
    expected = calculate_speed_score_relative(ratio) if ratio else None
    drift = (expected - stored) if (expected is not None and stored is not None) else None

    return {
        "dir": run_dir.name,
        "algo": algo,
        "median": median,
        "baseline": baseline,
        "ratio": ratio,
        "ratio_json": ratio_json,
        "baseline_algo": baseline_algo,
        "stored": stored,
        "expected": expected,
        "drift": drift,
        "self": is_self,
        "json_has_fields": "baseline_ratio" in speed_json,
    }


def backfill_json(run_dir: Path, info: Dict[str, Any]) -> bool:
    js_path = run_dir / "cab_benchmark_result.json"
    if not js_path.exists() or info["json_has_fields"]:
        return False
    try:
        data = json.loads(js_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return False
    speed = data.get("dimension_6_speed")
    if not isinstance(speed, dict):
        return False
    speed["baseline_ms_per_s"] = (
        round(info["baseline"], 5) if info["baseline"] is not None else None
    )
    speed["baseline_ratio"] = (
        round(info["ratio"], 4) if info["ratio"] is not None else None
    )
    speed["baseline_algorithm"] = BASELINE_ALGO if info["baseline"] is not None else None
    tmp = js_path.with_suffix(".json.tmp")
    tmp.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    tmp.replace(js_path)
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--glob",
        default="results_*_standard",
        help="Directory pattern to audit (default: all standard runs)",
    )
    ap.add_argument(
        "--backfill-json",
        action="store_true",
        help="Add the SP provenance fields to runs written before they existed",
    )
    ap.add_argument(
        "--all",
        action="store_true",
        help="Audit every result dir, not just standard runs",
    )
    args = ap.parse_args()

    pattern = "*" if args.all else args.glob
    dirs: List[Path] = sorted(p for p in ROOT.glob(pattern) if p.is_dir())
    dirs = [d for d in dirs if (d / "metric_scalars.csv").exists()]
    if not dirs:
        print(f"No result directories matched '{pattern}'.")
        return 2

    infos = [audit_one(d) for d in dirs]

    print(
        f"SP standard: probe = 33 dan-course marathons, median, "
        f"curve rho0={SP_HILL_RHO0} gamma={SP_HILL_GAMMA}"
    )
    print(f"Reference denominator: {BASELINE_ALGO}\n")

    header = (
        f"{'run':34s} {'median':>8s} {'baseline':>8s} {'rho':>8s} "
        f"{'SP':>6s} {'rederived':>9s} {'drift':>6s}  basis"
    )
    print(header)
    print("-" * len(header))

    bad: List[Dict[str, Any]] = []
    filled = 0
    for info, run_dir in zip(infos, dirs):
        if args.backfill_json and backfill_json(run_dir, info):
            filled += 1
        median = f"{info['median']:.4f}" if info["median"] is not None else "-"
        base = f"{info['baseline']:.4f}" if info["baseline"] is not None else "-"
        ratio = f"{info['ratio']:.4f}" if info["ratio"] is not None else "-"
        stored = f"{info['stored']:.2f}" if info["stored"] is not None else "-"
        exp = f"{info['expected']:.2f}" if info["expected"] is not None else "-"
        drift = f"{info['drift']:+.2f}" if info["drift"] is not None else "-"

        notes = []
        if info["baseline"] is None:
            notes.append("ABSOLUTE (no baseline)")
        elif info["self"]:
            notes.append("self-comparison")
        else:
            notes.append("relative")
        if not info["json_has_fields"]:
            notes.append("json-lacks-provenance")
        if info["drift"] is not None and abs(info["drift"]) > DRIFT_TOL:
            notes.append("DRIFT")

        print(
            f"{info['dir']:34s} {median:>8s} {base:>8s} {ratio:>8s} "
            f"{stored:>6s} {exp:>9s} {drift:>6s}  {', '.join(notes)}"
        )

        problem = info["baseline"] is None or (
            info["drift"] is not None and abs(info["drift"]) > DRIFT_TOL
        )
        if info["self"] and not may_self_compare(info["algo"]):
            problem = True
            print(
                f"    ! {info['algo']} compared against itself -- only "
                f"{BASELINE_ALGO} may do that (rho = 1 pins it to 84.80)"
            )
        if problem:
            bad.append(info)

    print()
    if bad:
        print(f"FAIL: {len(bad)} run(s) deviate from the declared standard:")
        for info in bad:
            print(f"  - {info['dir']} ({info['algo']})")
        return 1

    print(f"OK: {len(infos)} run(s) all follow the same SP standard.")
    if args.backfill_json and filled:
        print(f"Backfilled SP provenance into {filled} result JSON file(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
