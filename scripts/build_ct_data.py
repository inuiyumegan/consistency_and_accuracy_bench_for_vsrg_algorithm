#!/usr/bin/env python3
"""Build static CT (Local Continuity & Cliffing) dataset JSON for site/ct_data.json."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cab.metrics.continuity import evaluate_continuity  # noqa: E402
from scripts.build_landscape_site import ALGO_DISPLAY_MAP, resolve_run_dir  # noqa: E402
from selfcheck.tools.rescore_from_ledger import (  # noqa: E402
    DEFAULT_RATE_MAX_GREEK,
    DEFAULT_RATE_MAX_INHUMAN,
    Ledger,
    _flag,
    _num,
    filter_dynamic_rate_curves,
)

N_BINS = 50
BIN_START = 1.00
BIN_STEP = 0.02


def _resolve_run_dir(folder: str) -> Path:
    d = ROOT / folder
    if (d / "all" / "rate_curves.csv").is_file() and (d / "all" / "metric_scalars.csv").is_file():
        return d / "all"
    return d


def _compute_map_continuity(
    curve: List[Tuple[float, float]],
    z_threshold: float = 3.5,
    rel_jump_threshold: float = 0.06,
) -> Optional[Dict[str, Any]]:
    """Mirror cab/metrics/continuity.py per-step impulses & cliff detections."""
    pts = [
        (float(r), float(d))
        for r, d in curve
        if float(r) >= 1.0 - 1e-9 and math.isfinite(float(r)) and math.isfinite(float(d))
    ]
    if len(pts) < 3:
        return None
    pts.sort(key=lambda x: x[0])

    rates = np.array([p[0] for p in pts], dtype=float)
    diffs = np.array([p[1] for p in pts], dtype=float)
    delta_r = np.maximum(rates[1:] - rates[:-1], 1e-6)
    delta_d = diffs[1:] - diffs[:-1]
    gradients = delta_d / delta_r

    d_min, d_max = float(np.min(diffs)), float(np.max(diffs))
    floor_shift = min(0.0, d_min)
    mean_shifted = float(np.mean(diffs - floor_shift))
    scale_m = max(mean_shifted, d_max - d_min, 1.0)
    norm_grads = gradients / scale_m

    denom_step = np.maximum(diffs[:-1] - floor_shift, 1.0)
    rel_jumps = delta_d / denom_step
    step_factor = np.minimum(delta_r, 0.02)
    eq_jumps = np.abs(norm_grads) * step_factor

    mids = 0.5 * (rates[:-1] + rates[1:])
    n_pts = len(norm_grads)
    impulses = np.zeros(n_pts, dtype=float)
    env_lo = np.zeros(n_pts, dtype=float)
    env_hi = np.zeros(n_pts, dtype=float)

    for i in range(n_pts):
        g_i = float(norm_grads[i])
        left_slice = norm_grads[max(0, i - 3) : i]
        right_slice = norm_grads[i + 1 : min(n_pts, i + 4)]
        if len(left_slice) > 0 and len(right_slice) > 0:
            g_left = float(np.median(left_slice))
            g_right = float(np.median(right_slice))
            hi, lo = max(g_left, g_right), min(g_left, g_right)
        elif len(right_slice) >= 2:
            denom_m = max(float(mids[2] - mids[1]), 1e-6)
            g_ext = float(norm_grads[1] - ((mids[1] - mids[0]) / denom_m) * (norm_grads[2] - norm_grads[1]))
            g_r = float(np.median(right_slice))
            hi, lo = max(g_ext, g_r), min(g_ext, g_r)
        elif len(left_slice) >= 2:
            denom_m = max(float(mids[-2] - mids[-3]), 1e-6)
            g_ext = float(norm_grads[-2] + ((mids[-1] - mids[-2]) / denom_m) * (norm_grads[-2] - norm_grads[-3]))
            g_l = float(np.median(left_slice))
            hi, lo = max(g_ext, g_l), min(g_ext, g_l)
        else:
            hi, lo = g_i, g_i
        env_lo[i], env_hi[i] = lo, hi
        if g_i > hi:
            impulses[i] = g_i - hi
        elif g_i < lo:
            impulses[i] = lo - g_i

    map_rough = float(np.sqrt(np.mean(impulses ** 2)))
    cliffs = np.zeros(n_pts, dtype=bool)
    for i in range(n_pts):
        others = np.delete(norm_grads, i)
        med_other = float(np.median(others)) if len(others) > 0 else 0.0
        mad_other = float(np.median(np.abs(others - med_other))) if len(others) > 0 else 0.0
        robust_sigma = max(1.4826 * mad_other, 0.25 * abs(med_other), 0.20)
        imp = float(impulses[i])
        z_imp = imp / robust_sigma
        eq_j = float(eq_jumps[i])
        imp_j = imp * float(step_factor[i])
        cliffs[i] = (
            (z_imp > z_threshold and eq_j > rel_jump_threshold and imp_j > 0.75 * rel_jump_threshold)
            or (imp > 2.5 and eq_j > 1.5 * rel_jump_threshold)
        )

    r_max = float(rates[-1])
    imp_bins: List[int] = []
    cliff_bins: Dict[str, int] = {}

    for b in range(N_BINS):
        b0 = BIN_START + b * BIN_STEP
        b1 = b0 + BIN_STEP
        b_mid = 0.5 * (b0 + b1)
        if b_mid > r_max + 1e-6:
            imp_bins.append(-1)
            continue

        # Steps overlapping this [b0, b1] bin
        hits = [
            i for i in range(n_pts)
            if rates[i] < b1 - 1e-6 and rates[i + 1] > b0 + 1e-6
        ]
        if hits:
            max_imp = max(float(impulses[i]) for i in hits)
            imp_bins.append(int(round(max_imp * 100)))
            cliff_hits = [i for i in hits if cliffs[i]]
            if cliff_hits:
                best_i = max(cliff_hits, key=lambda idx: abs(float(rel_jumps[idx])))
                # Signed jump in 0.1% units so >0 = upward step, <0 = downward cliff
                cliff_bins[str(b)] = int(round(float(rel_jumps[best_i]) * 1000))
        else:
            imp_bins.append(0)

    return {
        "imp_bins": imp_bins,
        "cliff_bins": cliff_bins,
        "roughness": round(map_rough, 4),
        "max_norm_lip": round(float(np.max(np.abs(norm_grads))), 3),
        "cliff_count": int(np.sum(cliffs)),
        "steps": [
            [
                round(float(mids[i]), 3),
                round(float(norm_grads[i]), 3),
                round(float(env_lo[i]), 3),
                round(float(env_hi[i]), 3),
                round(float(impulses[i]), 3),
                1 if cliffs[i] else 0,
                round(float(rel_jumps[i]) * 100.0, 2),
            ]
            for i in range(n_pts)
        ],
    }


def main() -> None:
    ain_path = ROOT / "site" / "ain_data.json"
    if not ain_path.is_file():
        raise FileNotFoundError("Run scripts/build_ain_site_data.py first so chart indices match ain_data.json")
    ain_data = json.loads(ain_path.read_text(encoding="utf-8"))
    charts_out = ain_data["charts"]
    name_to_idx = {c["name"]: i for i, c in enumerate(charts_out)}

    steps_dir = ROOT / "site" / "ct_steps"
    steps_dir.mkdir(parents=True, exist_ok=True)

    algos_out: List[Dict[str, Any]] = []
    for folder, display_name in ALGO_DISPLAY_MAP.items():
        algo_id = folder.removeprefix("results_").removesuffix("_standard")
        rd = resolve_run_dir(folder)
        if not (rd / "rate_curves.csv").is_file():
            continue

        ledger = Ledger(rd)
        s = ledger.scalars
        curves = ledger.rate_curves()
        dyn = (
            filter_dynamic_rate_curves(
                curves,
                ledger.expected_by_name(),
                rate_max=_num(s.get("rate_max")) or 2.00,
                rate_max_greek=_num(s.get("rate_max_greek")) or DEFAULT_RATE_MAX_GREEK,
                rate_max_inhuman=_num(s.get("rate_max_inhuman")) or DEFAULT_RATE_MAX_INHUMAN,
                tier_rate_bounds=True,
            )
            if _flag(s, "tier_rate_bounds")
            else curves
        )
        ct_res = evaluate_continuity(dyn)

        per_map: Dict[str, Dict[str, Any]] = {}
        for nm, curve in dyn.items():
            if nm not in name_to_idx:
                continue
            prof = _compute_map_continuity(curve)
            if prof is not None:
                per_map[nm] = prof

        # 50-bin aggregate metrics across evaluated maps
        bin_mean_imp: List[float] = []
        bin_cliff_pct: List[float] = []
        bin_cliff_cnt: List[int] = []
        bin_max_imp: List[float] = []

        for b in range(N_BINS):
            imps: List[float] = []
            c_cnt = 0
            for nm in per_map:
                v = per_map[nm]["imp_bins"][b]
                if v < 0:
                    continue
                imps.append(v / 100.0)
                if str(b) in per_map[nm]["cliff_bins"]:
                    c_cnt += 1
            n_act = len(imps)
            bin_mean_imp.append(round(sum(imps) / n_act, 3) if n_act else 0.0)
            bin_cliff_cnt.append(c_cnt)
            bin_cliff_pct.append(round(c_cnt / n_act * 100.0, 2) if n_act else 0.0)
            bin_max_imp.append(round(max(imps), 2) if imps else 0.0)

        imp_matrix: List[Optional[List[int]]] = []
        cliff_sparse: Dict[str, Dict[str, int]] = {}
        map_roughness: List[Optional[float]] = []
        steps_payload: Dict[str, Any] = {}

        for idx, ch in enumerate(charts_out):
            nm = ch["name"]
            prof = per_map.get(nm)
            if not prof:
                imp_matrix.append(None)
                map_roughness.append(None)
                continue
            imp_matrix.append(prof["imp_bins"])
            map_roughness.append(prof["roughness"])
            if prof["cliff_bins"]:
                cliff_sparse[str(idx)] = prof["cliff_bins"]
            steps_payload[str(idx)] = {
                "rough": prof["roughness"],
                "max_lip": prof["max_norm_lip"],
                "cliffs": prof["cliff_count"],
                "steps": prof["steps"],
            }

        with (steps_dir / f"{algo_id}.json").open("w", encoding="utf-8") as sf:
            json.dump(steps_payload, sf, ensure_ascii=False, separators=(",", ":"))

        top_cliffs = []
        for ev in ct_res.cliff_events[:12]:
            if ev.map_name not in name_to_idx:
                continue
            top_cliffs.append(
                {
                    "idx": name_to_idx[ev.map_name],
                    "name": ev.map_name,
                    "r_before": round(ev.rate_before, 3),
                    "r_after": round(ev.rate_after, 3),
                    "d_before": round(ev.diff_before, 3),
                    "d_after": round(ev.diff_after, 3),
                    "jump_pct": round(ev.relative_jump * 100.0, 2),
                    "grad": round(ev.local_gradient, 2),
                }
            )

        top_rough = sorted(
            [
                {"idx": name_to_idx[nm], "name": nm, "rough": per_map[nm]["roughness"], "max_lip": per_map[nm]["max_norm_lip"]}
                for nm in per_map
            ],
            key=lambda x: x["rough"],
            reverse=True,
        )[:6]

        algos_out.append(
            {
                "id": algo_id,
                "name": display_name,
                "total": _num(s.get("computed_total")),
                "ct_score": round(ct_res.smoothness_score, 2),
                "cliff_count": ct_res.cliff_events_count,
                "cliff_rate_pct": round(ct_res.cliff_rate * 100.0, 3),
                "mean_roughness": round(ct_res.mean_roughness, 4),
                "max_norm_lip": round(ct_res.max_normalized_lipschitz, 3),
                "mean_cliff_deficit": round(ct_res.mean_cliff_deficit, 4),
                "evaluated_maps": ct_res.evaluated_maps,
                "bin_mean_imp": bin_mean_imp,
                "bin_cliff_cnt": bin_cliff_cnt,
                "bin_cliff_pct": bin_cliff_pct,
                "bin_max_imp": bin_max_imp,
                "imp_matrix": imp_matrix,
                "cliff_sparse": cliff_sparse,
                "map_roughness": map_roughness,
                "top_cliffs": top_cliffs,
                "top_rough": top_rough,
            }
        )

    out_path = ROOT / "site" / "ct_data.json"
    with out_path.open("w", encoding="utf-8") as f:
        json.dump(
            {"bins": ain_data["bins"], "algorithms": algos_out},
            f,
            ensure_ascii=False,
            separators=(",", ":"),
        )

    kb = out_path.stat().st_size / 1024.0
    print(f"Wrote {out_path} ({kb:.1f} KB) | algos={len(algos_out)}")
    for a in sorted(algos_out, key=lambda x: (x["ct_score"], -x["mean_roughness"])):
        print(
            f"  {a['name']:24s} CT={a['ct_score']:6.2f} cliffs={a['cliff_count']:3d} "
            f"rough={a['mean_roughness']:.4f} maxLip={a['max_norm_lip']:6.2f}"
        )


if __name__ == "__main__":
    main()
