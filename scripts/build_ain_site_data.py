#!/usr/bin/env python3
"""Build static AIN (Anti-Rate-Inversion) visualization data for site/.

Outputs:
- ``site/ain_data.json``: 21 algorithms' 50-bin (1.00x..2.00x, step 0.02)
  collapse fingerprint matrices + per-map drawdown / step-inversion maps.
- ``site/ain_curves/<algo_id>.json``: per-algorithm raw rate curves (including
  sub-1.0x reference points) and running-peak envelopes for on-demand inspection.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cab.metrics.inversion import (  # noqa: E402
    DEADBAND_ABS,
    DEADBAND_REL,
    evaluate_rate_inversion,
)
from scripts.build_landscape_site import ALGO_DISPLAY_MAP, resolve_run_dir  # noqa: E402
from selfcheck.tools.rescore_from_ledger import (  # noqa: E402
    DEFAULT_RATE_MAX_GREEK,
    DEFAULT_RATE_MAX_INHUMAN,
    Ledger,
    _flag,
    _num,
    filter_dynamic_rate_curves,
)

PATTERN_ORDER = {
    "jack": 0,
    "tech": 1,
    "speed": 2,
    "stamina": 3,
    "Unsigned": 4,
    "ln": 5,
    "course": 6,
}

N_BINS = 50
BIN_START = 1.00
BIN_STEP = 0.02


def _resolve_run_dir(folder: str) -> Path:
    d = ROOT / folder
    if (d / "all" / "rate_curves.csv").is_file() and (d / "all" / "metric_scalars.csv").is_file():
        return d / "all"
    return d


def _compute_map_profile(
    map_name: str,
    curve: List[Tuple[float, float]],
    noise_floors: Optional[Dict[str, Dict[float, float]]],
) -> Optional[Dict[str, Any]]:
    """Compute exact cab/metrics/inversion node drawdowns and step inversions."""
    pts = [
        (float(r), float(d))
        for r, d in curve
        if float(r) >= 1.0 - 1e-9 and np.isfinite(float(r)) and np.isfinite(float(d))
    ]
    if len(pts) < 2:
        return None
    pts.sort(key=lambda x: x[0])

    rates = np.array([p[0] for p in pts], dtype=float)
    diffs = np.array([p[1] for p in pts], dtype=float)

    running_max = np.empty_like(diffs)
    peak_idx = np.empty(len(diffs), dtype=int)
    cur_max = diffs[0]
    cur_idx = 0
    for i, val in enumerate(diffs):
        if val >= cur_max:
            cur_max = val
            cur_idx = i
        running_max[i] = cur_max
        peak_idx[i] = cur_idx

    d_min = float(np.min(diffs))
    floor_shift = min(0.0, d_min)
    denom_nodes = np.maximum(running_max - floor_shift, 1.0)
    denom_steps = denom_nodes[:-1]

    abs_dd = running_max - diffs
    rel_dd = abs_dd / denom_nodes
    valid_dd = (abs_dd > DEADBAND_ABS) & (rel_dd > DEADBAND_REL)

    node_noise = np.zeros(len(rates), dtype=float)
    if noise_floors:
        per_map = noise_floors.get(map_name) or {}
        for i, r in enumerate(rates):
            node_noise[i] = float(per_map.get(float(r), 0.0))
        valid_dd &= abs_dd > (node_noise[peak_idx] + node_noise)

    rel_dd = np.where(valid_dd, rel_dd, 0.0)

    delta_r = np.maximum(rates[1:] - rates[:-1], 0.0)
    step_drops = diffs[:-1] - diffs[1:]
    step_rel_drops = step_drops / denom_steps
    step_scale = np.clip(delta_r / 0.10, 0.2, 1.0)
    is_inv = (
        (step_drops > DEADBAND_ABS * step_scale)
        & (step_rel_drops > DEADBAND_REL * step_scale)
        & valid_dd[1:]
    )
    if noise_floors:
        is_inv &= step_drops > (node_noise[:-1] + node_noise[1:])

    r_max = float(rates[-1])
    dd_bins: List[int] = []
    inv_bins: Dict[str, int] = {}

    for b in range(N_BINS):
        b0 = BIN_START + b * BIN_STEP
        b1 = b0 + BIN_STEP
        b_mid = 0.5 * (b0 + b1)
        if b_mid > r_max + 1e-6:
            dd_bins.append(-1)
            continue

        # Linear interpolation of envelope drawdown at bin midpoint, plus max of interior nodes
        interp_val = float(np.interp(b_mid, rates, rel_dd))
        in_bin = [rel_dd[i] for i, r in enumerate(rates) if (b0 - 1e-6) <= r <= (b1 + 1e-6)]
        val_pct = max([interp_val] + [float(v) for v in in_bin]) * 100.0
        dd_bins.append(int(round(val_pct * 100)))

        # Step inversion overlapping this bin
        step_hits = [
            float(step_rel_drops[i]) * 100.0
            for i in range(len(is_inv))
            if is_inv[i] and rates[i] < b1 - 1e-6 and rates[i + 1] > b0 + 1e-6
        ]
        if step_hits:
            inv_bins[str(b)] = int(round(max(step_hits) * 100))

    map_span_r = float(np.sum(delta_r))
    auc_pct = (
        float(np.sum(0.5 * (rel_dd[:-1] + rel_dd[1:]) * delta_r)) / map_span_r * 100.0
        if map_span_r > 0.0
        else 0.0
    )

    return {
        "dd_bins": dd_bins,
        "inv_bins": inv_bins,
        "max_dd_pct": round(float(np.max(rel_dd)) * 100.0, 2),
        "auc_pct": round(auc_pct, 4),
        "inv_steps": int(np.sum(is_inv)),
        "rate_max": round(r_max, 2),
        "rates_all": curve,
        "rates_eval": rates.tolist(),
        "diffs_eval": diffs.tolist(),
        "run_max_eval": running_max.tolist(),
        "is_inv_eval": [bool(x) for x in is_inv],
    }


def main() -> None:
    landscape_path = ROOT / "site" / "data.json"
    feat_by_name: Dict[str, Dict[str, Any]] = {}
    if landscape_path.is_file():
        with landscape_path.open("r", encoding="utf-8") as f:
            ld = json.load(f)
        for ch in ld.get("charts", []):
            feat_by_name[ch["name"]] = ch

    # First collect canonical union of evaluated AIN probe charts from a 175-map run
    chart_meta: Dict[str, Dict[str, Any]] = {}
    per_algo_raw: List[Dict[str, Any]] = []

    for folder, display_name in ALGO_DISPLAY_MAP.items():
        algo_id = folder.removeprefix("results_").removesuffix("_standard")
        rd = resolve_run_dir(folder)
        if not (rd / "rate_curves.csv").is_file():
            continue
        ledger = Ledger(rd)
        s = ledger.scalars
        curves = ledger.rate_curves()
        noise = ledger.noise_floors()

        # Pull chart pattern / subPattern / expected from rate_curves.csv
        with (rd / "rate_curves.csv").open("r", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                nm = row.get("name", "")
                if not nm or nm in chart_meta:
                    continue
                exp = _num(row.get("expected"))
                pat = row.get("pattern", "") or "Unsigned"
                sub = row.get("subPattern", "") or ""
                path_str = row.get("path", "") or ""
                feat = feat_by_name.get(nm)
                chart_meta[nm] = {
                    "name": nm,
                    "path": path_str,
                    "pattern": pat,
                    "sub_pattern": sub,
                    "expected": round(float(exp), 2) if exp is not None else 0.0,
                    "span": feat["span"] if feat else None,
                    "rel_density": feat["rel_density"] if feat else None,
                    "entropy": feat["entropy"] if feat else None,
                }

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
        inv_res = evaluate_rate_inversion(dyn, noise_floors=noise)

        profiles: Dict[str, Dict[str, Any]] = {}
        for nm, dyn_curve in dyn.items():
            prof = _compute_map_profile(nm, dyn_curve, noise)
            if prof is not None:
                # Attach full curve including <1.0x from raw `curves`
                prof["full_curve"] = [[round(float(r), 3), round(float(d), 4)] for r, d in curves.get(nm, dyn_curve)]
                profiles[nm] = prof

        per_algo_raw.append(
            {
                "id": algo_id,
                "name": display_name,
                "total": _num(s.get("computed_total")),
                "ain": _num(s.get("computed_s_ain")),
                "acc": _num(s.get("computed_s_accuracy")),
                "inv_freq_pct": round(inv_res.inversion_frequency * 100.0, 3),
                "auc_deficit_pct": round(inv_res.auc_deficit * 100.0, 4),
                "max_rel_drop_pct": round(inv_res.max_relative_drop * 100.0, 2),
                "inverted_maps": inv_res.inverted_maps_count,
                "total_maps": inv_res.total_maps_evaluated,
                "worst_maps": inv_res.worst_maps,
                "profiles": profiles,
            }
        )

    # Canonical chart list: only maps evaluated dynamically by at least one algorithm
    eval_names = sorted(
        {nm for a in per_algo_raw for nm in a["profiles"].keys()},
        key=lambda nm: (
            PATTERN_ORDER.get(chart_meta.get(nm, {}).get("pattern", "Unsigned"), 99),
            chart_meta.get(nm, {}).get("expected", 0.0),
            nm.lower(),
        ),
    )
    name_to_idx = {nm: i for i, nm in enumerate(eval_names)}

    charts_out: List[Dict[str, Any]] = []
    for nm in eval_names:
        m = dict(chart_meta[nm])
        # Canonical rate_max inferred from profiles
        rmax = max((a["profiles"][nm]["rate_max"] for a in per_algo_raw if nm in a["profiles"]), default=2.0)
        m["rate_max"] = rmax
        charts_out.append(m)

    # Write per-algorithm on-demand curve JSON + build compact summary payload
    curves_dir = ROOT / "site" / "ain_curves"
    curves_dir.mkdir(parents=True, exist_ok=True)

    algos_out: List[Dict[str, Any]] = []
    for a in per_algo_raw:
        bin_inv_pct = []
        bin_dd_pct = []
        bin_max_drop_pct = []
        bin_mean_drop_pct = []

        for b in range(N_BINS):
            active_dd = []
            step_inv_cnt = 0
            dd_cnt = 0
            for nm in eval_names:
                prof = a["profiles"].get(nm)
                if not prof:
                    continue
                v = prof["dd_bins"][b]
                if v < 0:
                    continue
                val_pct = v / 100.0
                active_dd.append(val_pct)
                if val_pct > 0:
                    dd_cnt += 1
                if str(b) in prof["inv_bins"]:
                    step_inv_cnt += 1
            n_act = len(active_dd)
            bin_inv_pct.append(round(step_inv_cnt / n_act * 100.0, 2) if n_act else 0.0)
            bin_dd_pct.append(round(dd_cnt / n_act * 100.0, 2) if n_act else 0.0)
            bin_max_drop_pct.append(round(max(active_dd), 2) if active_dd else 0.0)
            bin_mean_drop_pct.append(round(sum(active_dd) / n_act, 3) if n_act else 0.0)

        # Compact per-map dd matrix [len(eval_names) x 50] + sparse step inversions
        dd_matrix: List[Optional[List[int]]] = []
        inv_steps_sparse: Dict[str, Dict[str, int]] = {}
        curve_payload: Dict[str, Any] = {}

        for idx, nm in enumerate(eval_names):
            prof = a["profiles"].get(nm)
            if not prof:
                dd_matrix.append(None)
                continue
            dd_matrix.append(prof["dd_bins"])
            if prof["inv_bins"]:
                inv_steps_sparse[str(idx)] = prof["inv_bins"]
            curve_payload[str(idx)] = {
                "full": prof["full_curve"],
                "eval_r": [round(r, 3) for r in prof["rates_eval"]],
                "eval_d": [round(d, 4) for d in prof["diffs_eval"]],
                "run_max": [round(m, 4) for m in prof["run_max_eval"]],
                "inv_step_idx": [i for i, flag in enumerate(prof["is_inv_eval"]) if flag],
                "max_dd_pct": prof["max_dd_pct"],
                "auc_pct": prof["auc_pct"],
            }

        top_worst = []
        for w in a["worst_maps"]:
            if w.map_name not in name_to_idx or w.max_relative_drop <= 0:
                continue
            rp, rt, dp, dt = w.worst_transition
            top_worst.append(
                {
                    "idx": name_to_idx[w.map_name],
                    "name": w.map_name,
                    "max_drop_pct": round(w.max_relative_drop * 100.0, 2),
                    "auc_pct": round(w.auc_deficit * 100.0, 3),
                    "steps_inv": w.steps_inverted,
                    "r_peak": round(rp, 2),
                    "r_trough": round(rt, 2),
                    "d_peak": round(dp, 3),
                    "d_trough": round(dt, 3),
                }
            )

        with (curves_dir / f"{a['id']}.json").open("w", encoding="utf-8") as cf:
            json.dump(curve_payload, cf, ensure_ascii=False, separators=(",", ":"))

        algos_out.append(
            {
                "id": a["id"],
                "name": a["name"],
                "total": a["total"],
                "ain": a["ain"],
                "acc": a["acc"],
                "inv_freq_pct": a["inv_freq_pct"],
                "auc_deficit_pct": a["auc_deficit_pct"],
                "max_rel_drop_pct": a["max_rel_drop_pct"],
                "inverted_maps": a["inverted_maps"],
                "total_maps": a["total_maps"],
                "bin_inv_pct": bin_inv_pct,
                "bin_dd_pct": bin_dd_pct,
                "bin_max_drop_pct": bin_max_drop_pct,
                "bin_mean_drop_pct": bin_mean_drop_pct,
                "dd_matrix": dd_matrix,
                "inv_steps": inv_steps_sparse,
                "top_worst": top_worst,
            }
        )

    # Sort algorithms by AIN ascending? Or keep CAB total order & let UI toggle sort!
    # Keep CAB total descending by default, UI can sort by AIN / Max Drop / CAB.
    bins_meta = [
        [round(BIN_START + b * BIN_STEP, 2), round(BIN_START + (b + 1) * BIN_STEP, 2)]
        for b in range(N_BINS)
    ]

    out_obj = {
        "bins": bins_meta,
        "charts": charts_out,
        "algorithms": algos_out,
    }
    out_path = ROOT / "site" / "ain_data.json"
    with out_path.open("w", encoding="utf-8") as f:
        json.dump(out_obj, f, ensure_ascii=False, separators=(",", ":"))

    kb = out_path.stat().st_size / 1024.0
    print(f"Wrote {out_path} ({kb:.1f} KB) | probe_charts={len(charts_out)} | algos={len(algos_out)}")
    for a in sorted(algos_out, key=lambda x: (x["ain"] if x["ain"] is not None else 999)):
        if a["inverted_maps"] > 0:
            peak_b = max(range(N_BINS), key=lambda b: a["bin_dd_pct"][b])
            r0, r1 = bins_meta[peak_b]
            print(
                f"  {a['name']:24s} AIN={a['ain']:5.2f} inv={a['inverted_maps']:3d}/{a['total_maps']} "
                f"maxDrop={a['max_rel_drop_pct']:5.2f}% peakBin=[{r0:.2f},{r1:.2f}) ({a['bin_dd_pct'][peak_b]:.1f}% maps in dd)"
            )


if __name__ == "__main__":
    main()
