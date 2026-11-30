#!/usr/bin/env python3
"""Re-derive a run's score from its metric ledger -- no algorithm re-run.

Why
---
The benchmark separates measurement from conversion.  When only the conversion
changes (a β weight, the RMSE decay, the SP Hill anchors, the 0-100 curve of a
dimension), re-running ``--mode standard`` for every algorithm is wasted work:
all the *inputs* are already in ``metric_inputs.csv`` / ``rate_curves.csv`` /
``speed_samples.csv`` and all the *constants* in ``metric_scalars.csv``.

This tool reads those four files, rebuilds every dimension with the **current**
code, and prints old-vs-new.  ``--apply`` patches the run's JSON in place
(atomic write + ``.bak``) so the scoreboard generator sees the new numbers.

Usage
-----
    python3 selfcheck/tools/rescore_from_ledger.py results_arily_standard/all
    python3 selfcheck/tools/rescore_from_ledger.py results_arily_standard/all --check
    python3 selfcheck/tools/rescore_from_ledger.py results_arily_standard/all --apply

Exit codes: 0 = no drift (or applied), 1 = drift detected under ``--check``,
2 = ledger missing/incompatible.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import shutil
import statistics
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cab.metrics.accuracy import evaluate_accuracy  # noqa: E402
from cab.metrics.continuity import evaluate_continuity  # noqa: E402
from cab.metrics.inversion import evaluate_rate_inversion  # noqa: E402
from cab.metrics.jitter_metric import evaluate_jitter  # noqa: E402
from cab.metrics.scoring import calculate_cab_score  # noqa: E402
from cab.metrics.short_ln_metric import evaluate_short_ln  # noqa: E402
from cab.metrics.speed_metric import (  # noqa: E402
    SpeedResult,
    calculate_speed_score,
    calculate_speed_score_relative,
    evaluate_speed,
)
from cab.report.metric_ledger import LEDGER_SCHEMA_VERSION  # noqa: E402

DRIFT_TOLERANCE = 0.005

DIM_LABELS = (
    ("s_accuracy", "ACC"),
    ("s_inversion", "AIN"),
    ("s_short_ln", "ASLN"),
    ("s_continuity", "CT"),
    ("s_speed", "SP"),
    ("s_jitter", "AJ"),
)


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------
def _read_csv(path: Path) -> List[Dict[str, str]]:
    with open(path, encoding="utf-8-sig", newline="") as fp:
        return list(csv.DictReader(fp))


def _num(value: Any) -> Optional[float]:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        number = float(text)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def _flag(scalars: Dict[str, str], key: str, default: bool = False) -> bool:
    raw = str(scalars.get(key, "")).strip().lower()
    if not raw:
        return default
    return raw in ("1", "true", "yes", "on")


class Ledger:
    """The four ledger files of one run, parsed."""

    def __init__(self, run_dir: Path):
        self.dir = run_dir
        self.inputs_path = run_dir / "metric_inputs.csv"
        self.scalars_path = run_dir / "metric_scalars.csv"
        self.rates_path = run_dir / "rate_curves.csv"
        self.speed_path = run_dir / "speed_samples.csv"
        self.noise_path = run_dir / "noise_floors.csv"
        for required in (self.inputs_path, self.scalars_path):
            if not required.is_file():
                raise FileNotFoundError(
                    f"{required} not found -- this run predates the metric ledger "
                    "(schema %d). Re-run it once, or rescore manually."
                    % LEDGER_SCHEMA_VERSION
                )
        self.inputs = _read_csv(self.inputs_path)
        self.scalars = {row["key"]: row.get("value", "") for row in _read_csv(self.scalars_path)}
        schema = _num(self.scalars.get("schema_version"))
        if schema is None or int(schema) != LEDGER_SCHEMA_VERSION:
            raise ValueError(
                f"ledger schema {schema!r} != supported {LEDGER_SCHEMA_VERSION}; refusing to guess"
            )

    # -- pieces ---------------------------------------------------------
    def rate_curves(self) -> Dict[str, List[Tuple[float, float]]]:
        if not self.rates_path.is_file():
            return {}
        curves: Dict[str, List[Tuple[float, float]]] = {}
        for row in _read_csv(self.rates_path):
            rate = _num(row.get("rate"))
            diff = _num(row.get("difficulty"))
            if rate is None or diff is None:
                continue
            curves.setdefault(row["name"], []).append((rate, diff))
        for name in curves:
            curves[name].sort(key=lambda point: point[0])
        return curves

    def noise_floors(self) -> dict | None:
        """1 ms quantization noise floors (``name -> rate -> floor``), if recorded."""
        if not self.noise_path.is_file():
            return None
        out: Dict[str, Dict[float, float]] = {}
        for row in _read_csv(self.noise_path):
            rate = _num(row.get("rate"))
            floor = _num(row.get("floor"))
            if rate is None or floor is None:
                continue
            out.setdefault(row["name"], {})[rate] = floor
        return out or None

    def speed_samples(self) -> List[float]:
        if not self.speed_path.is_file():
            return []
        out: List[float] = []
        for row in _read_csv(self.speed_path):
            speed = _num(row.get("speed_ms_per_s"))
            if speed is not None:
                out.append(speed)
        return out

    def accuracy_inputs(self) -> Tuple[List[Any], List[float]]:
        samples: List[Any] = []
        preds: List[float] = []
        for row in self.inputs:
            expected = _num(row.get("expected"))
            raw = _num(row.get("raw_prediction"))
            if expected is None or raw is None:
                continue
            samples.append(
                SimpleNamespace(
                    expected=expected,
                    pattern=row.get("pattern", "") or "",
                    sub_pattern=row.get("subPattern", "") or "",
                    name=row.get("name", "") or "",
                )
            )
            preds.append(raw)
        return samples, preds

    def pair_arrays(self, prefix: str) -> Tuple[List[float], List[float], List[float]]:
        """``(orig, perturbed, rstar)`` for the ``jitter``/``sln`` probes."""
        orig: List[float] = []
        pert: List[float] = []
        stars: List[float] = []
        for row in self.inputs:
            o = _num(row.get(f"{prefix}_orig"))
            p = _num(row.get(f"{prefix}_perturbed"))
            if o is None or p is None:
                continue
            orig.append(o)
            pert.append(p)
            star = _num(row.get(f"rstar_{prefix}"))
            if star is not None:
                stars.append(star)
        return orig, pert, stars


# ---------------------------------------------------------------------------
# Rescoring
# ---------------------------------------------------------------------------
def rescore(ledger: Ledger) -> Dict[str, Any]:
    """Rebuild every dimension with the current code and return the breakdown."""
    s = ledger.scalars
    scale_type = s.get("scale_type", "auto") or "auto"
    is_subtier = _flag(s, "is_subtier")

    samples, preds = ledger.accuracy_inputs()
    accuracy = evaluate_accuracy(samples, preds, scale_type=scale_type)

    curves = ledger.rate_curves()
    inversion = (
        evaluate_rate_inversion(curves, noise_floors=ledger.noise_floors())
        if curves
        else None
    )
    continuity = evaluate_continuity(curves) if curves else None

    j_orig, j_pert, j_stars = ledger.pair_arrays("jitter")
    arrangement = _num(s.get("aj_arrangement_sensitivity_pct"))
    # Prefer the aggregate the run actually used.  Falling back to a per-map
    # median whenever the scalar is empty would silently switch a legacy
    # (no-r*) run onto the r* curve and change its score.
    if "aj_rstar_median" in s:
        j_rstar = _num(s.get("aj_rstar_median"))
        j_cov = _num(s.get("aj_rstar_coverage")) or 0.0
    else:
        j_rstar = statistics.median(j_stars) if j_stars else None
        j_cov = (len(j_stars) / len(j_orig)) if j_orig else 0.0
    j_expected = int(_num(s.get("aj_num_expected_maps")) or 0)
    jitter = (
        evaluate_jitter(
            j_orig,
            j_pert,
            arrangement_sensitivity_pct=arrangement,
            rstar_median=j_rstar,
            rstar_coverage=j_cov,
            num_expected_maps=j_expected,
        )
        if (j_orig or j_expected > 0)
        else None
    )

    sln_orig, sln_pert, sln_stars = ledger.pair_arrays("sln")
    if "sln_rstar_median" in s:
        sln_rstar = _num(s.get("sln_rstar_median"))
        sln_cov = _num(s.get("sln_rstar_coverage")) or 0.0
    else:
        sln_rstar = statistics.median(sln_stars) if sln_stars else None
        sln_cov = (len(sln_stars) / len(sln_orig)) if sln_orig else 0.0
    sln_expected = int(_num(s.get("sln_num_expected_maps")) or 0)
    short_ln = (
        evaluate_short_ln(
            sln_orig,
            sln_pert,
            is_brute_force_tap=_flag(s, "sln_is_brute_force_tap"),
            ln_excluded=_flag(s, "sln_ln_excluded"),
            ho_delta_pct=_num(s.get("sln_ho_delta_pct")),
            rstar_median=sln_rstar,
            rstar_coverage=sln_cov,
            num_expected_maps=sln_expected,
        )
        if (sln_orig or sln_expected > 0)
        else None
    )

    speed = _rebuild_speed(ledger)

    score = calculate_cab_score(
        accuracy=accuracy,
        inversion=inversion,
        continuity=continuity,
        jitter=jitter,
        short_ln=short_ln,
        speed=speed,
        is_subtier=is_subtier,
        is_out_of_domain=_flag(s, "is_out_of_domain"),
    )
    return {
        "score": score,
        "accuracy": accuracy,
        "inversion": inversion,
        "continuity": continuity,
        "jitter": jitter,
        "short_ln": short_ln,
        "speed": speed,
    }


def _rebuild_speed(ledger: Ledger) -> Optional[SpeedResult]:
    s = ledger.scalars
    baseline = _num(s.get("sp_baseline_ms_per_s"))
    speeds = ledger.speed_samples()

    if speeds:
        # Speeds are stored *after* overhead subtraction (ms/s), so no overhead
        # is re-applied here; (speed, 1.0) yields exactly that speed.
        return evaluate_speed([(value, 1.0) for value in speeds], baseline_ms_per_s=baseline)

    median = _num(s.get("sp_median_ms_per_s"))
    count = int(_num(s.get("sp_evaluated_count")) or 0)
    if median is None or count <= 0:
        return None
    if baseline and baseline > 0:
        ratio = median / baseline
        score = calculate_speed_score_relative(ratio)
    else:
        ratio = None
        score = calculate_speed_score(median)
    return SpeedResult(
        average_speed_ms_per_s=median,
        median_speed_ms_per_s=median,
        realtime_factor=(1000.0 / median) if median > 0 else None,
        speed_score=score,
        evaluated_count=count,
        baseline_ratio=ratio,
        baseline_ms_per_s=baseline,
    )


# ---------------------------------------------------------------------------
# Presentation / apply
# ---------------------------------------------------------------------------
def _stored_scores(ledger: Ledger) -> Dict[str, Optional[float]]:
    s = ledger.scalars
    keys = {
        "s_accuracy": "computed_s_accuracy",
        "s_inversion": "computed_s_ain",
        "s_short_ln": "computed_s_asln",
        "s_continuity": "computed_s_ct",
        "s_speed": "computed_s_sp",
        "s_jitter": "computed_s_aj",
        "total_score": "computed_total",
    }
    return {key: _num(s.get(scalar)) for key, scalar in keys.items()}


def _fmt(value: Optional[float]) -> str:
    return f"{value:.2f}" if value is not None else "—"


def print_report(ledger: Ledger, rebuilt: Dict[str, Any]) -> bool:
    """Print old-vs-new and return True when something drifted."""
    score = rebuilt["score"]
    stored = _stored_scores(ledger)
    new = {
        "s_accuracy": score.s_accuracy,
        "s_inversion": score.s_inversion,
        "s_short_ln": score.s_short_ln,
        "s_continuity": score.s_continuity,
        "s_speed": score.s_speed,
        "s_jitter": score.s_jitter,
        "total_score": score.total_score,
    }
    label = {
        "s_accuracy": "ACC",
        "s_inversion": "AIN",
        "s_short_ln": "ASLN",
        "s_continuity": "CT",
        "s_speed": "SP",
        "s_jitter": "AJ",
        "total_score": "TOTAL",
    }
    print(f"{'dim':<7}{'stored':>9}{'now':>9}{'delta':>9}")
    drifted = False
    for key in ("s_accuracy", "s_inversion", "s_short_ln", "s_continuity", "s_speed", "s_jitter", "total_score"):
        old_v, new_v = stored.get(key), new.get(key)
        if old_v is not None and new_v is not None:
            delta = new_v - old_v
            if abs(delta) > DRIFT_TOLERANCE:
                drifted = True
            print(f"{label[key]:<7}{_fmt(old_v):>9}{_fmt(new_v):>9}{delta:>+9.2f}")
        else:
            print(f"{label[key]:<7}{_fmt(old_v):>9}{_fmt(new_v):>9}{'':>9}")
    if not score.is_evaluated:
        print("! accuracy backbone had no usable sample -> score is N/A")
    return drifted


def _json_path(run_dir: Path) -> Optional[Path]:
    for cand in (run_dir / "cab_benchmark_result.json", run_dir.parent / "cab_benchmark_result.json"):
        if cand.is_file():
            return cand
    return None


def apply_to_json(run_dir: Path, rebuilt: Dict[str, Any]) -> Optional[Path]:
    """Patch ``score_summary`` in the run's JSON (atomic, with .bak)."""
    path = _json_path(run_dir)
    if path is None:
        print("! no cab_benchmark_result.json next to the ledger; nothing applied", file=sys.stderr)
        return None
    doc = json.loads(path.read_text(encoding="utf-8"))
    summary = doc.get("score_summary")
    if not isinstance(summary, dict):
        print("! score_summary missing from JSON; nothing applied", file=sys.stderr)
        return None

    score = rebuilt["score"]
    summary["total_score"] = score.total_score
    summary["dimensions"] = {
        key: (round(value, 2) if value is not None else None)
        for key, value in score.dimension_scores.items()
    }
    summary["discounts"] = getattr(score, "dimension_discounts", {})
    summary["betas"] = getattr(score, "dimension_betas", {})
    summary["is_evaluated"] = score.is_evaluated
    summary["macro_severity"] = getattr(score, "macro_severity", 0.0)
    summary["macro_penalty"] = getattr(score, "macro_penalty", 0.0)

    bak = path.with_name(path.name + ".bak")
    if not bak.exists():
        shutil.copy2(path, bak)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    tmp.replace(path)

    # The same run also publishes the per-tier payload and the <dir>/all/ copy.
    # Patching only the root JSON left three artefacts disagreeing by 0.01, and
    # the scoreboard generator reads the tier summary -- so a rescore would
    # silently not show up in the README (found 2026-10-21).
    _patch_sibling_artifacts(path.parent, summary)
    return path


def _patch_sibling_artifacts(run_dir: Path, summary: Dict[str, Any]) -> None:
    """Mirror a patched score_summary into the tier summary and all/ copy."""
    tier_path = run_dir / "cab_multi_tier_summary.json"
    if tier_path.is_file():
        tier_doc = json.loads(tier_path.read_text(encoding="utf-8"))
        tier = (tier_doc.get("tiers") or {}).get("all")
        if isinstance(tier, dict):
            tier["total_score"] = summary.get("total_score")
            if "dimension_scores" in tier:
                tier["dimension_scores"] = summary.get("dimensions")
            tier["is_evaluated"] = summary.get("is_evaluated")
            tier_bak = tier_path.with_name(tier_path.name + ".bak")
            if not tier_bak.exists():
                shutil.copy2(tier_path, tier_bak)
            tmp = tier_path.with_name(tier_path.name + ".tmp")
            tmp.write_text(
                json.dumps(tier_doc, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                encoding="utf-8",
            )
            tmp.replace(tier_path)

    all_path = run_dir / "all" / "cab_benchmark_result.json"
    if all_path.is_file():
        all_doc = json.loads(all_path.read_text(encoding="utf-8"))
        if isinstance(all_doc.get("score_summary"), dict):
            all_doc["score_summary"].update(summary)
            all_bak = all_path.with_name(all_path.name + ".bak")
            if not all_bak.exists():
                shutil.copy2(all_path, all_bak)
            tmp = all_path.with_name(all_path.name + ".tmp")
            tmp.write_text(
                json.dumps(all_doc, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                encoding="utf-8",
            )
            tmp.replace(all_path)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_dir", help="directory containing metric_inputs.csv / metric_scalars.csv")
    ap.add_argument("--check", action="store_true", help="exit 1 when the stored score differs")
    ap.add_argument("--apply", action="store_true", help="patch score_summary in the run JSON")
    ap.add_argument("--json", action="store_true", help="emit the diff as JSON")
    args = ap.parse_args()

    run_dir = Path(args.run_dir).resolve()
    try:
        ledger = Ledger(run_dir)
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    rebuilt = rescore(ledger)
    drifted = print_report(ledger, rebuilt)

    if args.json:
        score = rebuilt["score"]
        print(json.dumps(
            {
                "run_dir": str(run_dir),
                "total_score": score.total_score,
                "dimensions": score.dimension_scores,
                "is_evaluated": score.is_evaluated,
                "drifted": drifted,
            },
            ensure_ascii=False,
            indent=2,
        ))

    if args.apply:
        patched = apply_to_json(run_dir, rebuilt)
        if patched:
            print(f"applied -> {patched} (backup: {patched.name}.bak)")

    if args.check and drifted:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
