#!/usr/bin/env python3
"""Build static AJ & ASLN diagnostic dataset JSON for site/aj_asln_data.json."""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.build_landscape_site import ALGO_DISPLAY_MAP, resolve_run_dir  # noqa: E402
from selfcheck.tools.rescore_from_ledger import Ledger, _num  # noqa: E402

PATTERN_ORDER = {
    "jack": 0,
    "tech": 1,
    "speed": 2,
    "stamina": 3,
    "Unsigned": 4,
    "ln": 5,
    "course": 6,
}


def _resolve_run_dir(folder: str) -> Path:
    d = ROOT / folder
    if (d / "all" / "metric_scalars.csv").is_file():
        return d / "all"
    return d


def _quantiles(vals: List[float]) -> Optional[List[float]]:
    if not vals:
        return None
    arr = np.array(vals, dtype=float)
    return [
        round(float(np.percentile(arr, 10)), 4),
        round(float(np.percentile(arr, 25)), 4),
        round(float(np.median(arr)), 4),
        round(float(np.percentile(arr, 75)), 4),
        round(float(np.percentile(arr, 90)), 4),
    ]


def main() -> None:
    feat_by_name: Dict[str, Dict[str, Any]] = {}
    landscape_path = ROOT / "site" / "data.json"
    if landscape_path.is_file():
        with landscape_path.open("r", encoding="utf-8") as f:
            for ch in json.load(f).get("charts", []):
                feat_by_name[ch["name"]] = ch

    probe_meta: Dict[str, Dict[str, Any]] = {}
    raw_algos: List[Dict[str, Any]] = []

    for folder, display_name in ALGO_DISPLAY_MAP.items():
        algo_id = folder.removeprefix("results_").removesuffix("_standard")
        rd = resolve_run_dir(folder)
        if not (rd / "metric_scalars.csv").is_file():
            continue

        ledger = Ledger(rd)
        s = ledger.scalars
        bench_json = json.loads((rd / "cab_benchmark_result.json").read_text(encoding="utf-8"))
        d4 = bench_json.get("dimension_4_jitter") or {}
        d5 = bench_json.get("dimension_5_short_ln") or {}

        # Read jitter_ledger.csv & short_ln_ledger.csv by map name for exact rel_delta_pct
        jitter_rel: Dict[str, float] = {}
        if (rd / "jitter_ledger.csv").is_file():
            with (rd / "jitter_ledger.csv").open("r", encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    nm = row.get("name", "")
                    rdp = _num(row.get("rel_delta_pct"))
                    if nm and rdp is not None:
                        jitter_rel[nm] = rdp

        sln_rel: Dict[str, float] = {}
        if (rd / "short_ln_ledger.csv").is_file():
            with (rd / "short_ln_ledger.csv").open("r", encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    nm = row.get("name", "")
                    rdp = _num(row.get("rel_delta_pct"))
                    if nm and rdp is not None:
                        sln_rel[nm] = rdp

        per_map: Dict[str, Dict[str, Optional[float]]] = {}
        for row in ledger.inputs:
            nm = row.get("name", "")
            if not nm:
                continue
            j_o = _num(row.get("jitter_orig"))
            j_p = _num(row.get("jitter_perturbed"))
            rj = _num(row.get("rstar_jitter"))
            s_o = _num(row.get("sln_orig"))
            s_p = _num(row.get("sln_perturbed"))
            rs = _num(row.get("rstar_sln"))

            has_j = (j_o is not None and j_p is not None) or (rj is not None)
            has_s = (s_o is not None and s_p is not None) or (rs is not None)
            if not has_j and not has_s:
                continue

            if nm not in probe_meta:
                exp = _num(row.get("expected"))
                pat = row.get("pattern", "") or "Unsigned"
                sub = row.get("subPattern", "") or ""
                feat = feat_by_name.get(nm)
                probe_meta[nm] = {
                    "name": nm,
                    "path": row.get("path", "") or "",
                    "pattern": pat,
                    "sub_pattern": sub,
                    "expected": round(float(exp), 2) if exp is not None else 0.0,
                    "span": feat["span"] if feat else None,
                    "rel_density": feat["rel_density"] if feat else None,
                    "entropy": feat["entropy"] if feat else None,
                }

            j_pct = jitter_rel.get(nm)
            if j_pct is None and j_o is not None and j_p is not None and abs(j_o) > 1e-6:
                j_pct = (j_p - j_o) / abs(j_o) * 100.0

            s_pct = sln_rel.get(nm)
            if s_pct is None and s_o is not None and s_p is not None and abs(s_o) > 1e-6:
                s_pct = (s_p - s_o) / abs(s_o) * 100.0

            per_map[nm] = {
                "rj": round(rj, 4) if rj is not None else None,
                "jp": round(j_pct, 2) if j_pct is not None else None,
                "rs": round(rs, 4) if rs is not None else None,
                "sp": round(s_pct, 2) if s_pct is not None else None,
            }

        cliffs_out = []
        for c in d5.get("duration_cliffs") or []:
            cliffs_out.append(
                {
                    "map": c.get("map_name", ""),
                    "b_ms": c.get("dur_before_ms"),
                    "a_ms": c.get("dur_after_ms"),
                    "d_before": c.get("diff_before"),
                    "d_after": c.get("diff_after"),
                    "jump_pct": c.get("relative_jump_pct"),
                }
            )

        raw_algos.append(
            {
                "id": algo_id,
                "name": display_name,
                "total": _num(s.get("computed_total")),
                "asln_score": _num(s.get("computed_s_asln")),
                "aj_score": _num(s.get("computed_s_aj")),
                "asln": {
                    "rstar_median": d5.get("rstar_median"),
                    "rstar_coverage": d5.get("rstar_coverage"),
                    "ho_delta_pct": d5.get("ho_delta_pct"),
                    "is_brute_force": bool(d5.get("is_brute_force_tap", False)),
                    "ln_excluded": bool(s.get("sln_ln_excluded", "").lower() == "true"),
                    "immunity_grade": d5.get("immunity_grade", ""),
                    "cliff_count": int(d5.get("duration_cliff_count") or 0),
                    "cliff_rate": d5.get("duration_cliff_rate"),
                    "cliff_deficit": d5.get("duration_cliff_deficit"),
                    "dur_gate": d5.get("duration_continuity_gate"),
                    "eval_maps": int(d5.get("num_evaluated_maps") or 0),
                    "expected_maps": int(d5.get("num_expected_maps") or 0),
                    "cliffs": cliffs_out,
                },
                "aj": {
                    "rstar_median": d4.get("rstar_median"),
                    "rstar_coverage": d4.get("rstar_coverage"),
                    "arr_sens_pct": d4.get("arrangement_sensitivity_pct"),
                    "is_arr_blind": bool(d4.get("is_arrangement_blind", False)),
                    "hardening_share": d4.get("hardening_share"),
                    "softening_share": d4.get("softening_share"),
                    "mape": d4.get("mape"),
                    "eval_maps": int(d4.get("num_evaluated_maps") or 0),
                    "expected_maps": int(d4.get("num_expected_maps") or 0),
                },
                "per_map": per_map,
            }
        )

    probe_names = sorted(
        probe_meta.keys(),
        key=lambda nm: (
            PATTERN_ORDER.get(probe_meta[nm]["pattern"], 99),
            probe_meta[nm]["expected"],
            nm.lower(),
        ),
    )
    charts_out = [probe_meta[nm] for nm in probe_names]

    algos_out: List[Dict[str, Any]] = []
    for a in raw_algos:
        pm = a["per_map"]
        rj_arr: List[Optional[float]] = []
        jp_arr: List[Optional[float]] = []
        rs_arr: List[Optional[float]] = []
        sp_arr: List[Optional[float]] = []

        rj_valid: List[float] = []
        rs_valid: List[float] = []
        by_pat_j: Dict[str, List[float]] = {}
        by_pat_jp: Dict[str, List[float]] = {}
        by_pat_s: Dict[str, List[float]] = {}
        by_pat_sp: Dict[str, List[float]] = {}

        for nm in probe_names:
            rec = pm.get(nm)
            pat = probe_meta[nm]["pattern"]
            if rec is None:
                rj_arr.append(None)
                jp_arr.append(None)
                rs_arr.append(None)
                sp_arr.append(None)
                continue
            rj_arr.append(rec["rj"])
            jp_arr.append(rec["jp"])
            rs_arr.append(rec["rs"])
            sp_arr.append(rec["sp"])
            if rec["rj"] is not None:
                rj_valid.append(rec["rj"])
                by_pat_j.setdefault(pat, []).append(rec["rj"])
            if rec["jp"] is not None:
                by_pat_jp.setdefault(pat, []).append(rec["jp"])
            if rec["rs"] is not None:
                rs_valid.append(rec["rs"])
                by_pat_s.setdefault(pat, []).append(rec["rs"])
            if rec["sp"] is not None:
                by_pat_sp.setdefault(pat, []).append(rec["sp"])

        asln_block = dict(a["asln"])
        asln_block["rstar_q"] = _quantiles(rs_valid)
        asln_block["by_pattern"] = {
            pat: {
                "n": len(by_pat_s.get(pat, [])),
                "rstar_q": _quantiles(by_pat_s.get(pat, [])),
                "pct_q": _quantiles(by_pat_sp.get(pat, [])),
            }
            for pat in ("jack", "tech", "speed", "stamina", "Unsigned")
            if pat in by_pat_s or pat in by_pat_sp
        }

        aj_block = dict(a["aj"])
        aj_block["rstar_q"] = _quantiles(rj_valid)
        aj_block["by_pattern"] = {
            pat: {
                "n": len(by_pat_j.get(pat, [])),
                "rstar_q": _quantiles(by_pat_j.get(pat, [])),
                "pct_q": _quantiles(by_pat_jp.get(pat, [])),
                "hard_pct": round(sum(1 for v in by_pat_j.get(pat, []) if v > 1.0001) / max(len(by_pat_j.get(pat, [])), 1) * 100.0, 1),
                "soft_pct": round(sum(1 for v in by_pat_j.get(pat, []) if v < 0.9999) / max(len(by_pat_j.get(pat, [])), 1) * 100.0, 1),
            }
            for pat in ("jack", "tech", "speed", "stamina", "Unsigned")
            if pat in by_pat_j or pat in by_pat_jp
        }

        algos_out.append(
            {
                "id": a["id"],
                "name": a["name"],
                "total": a["total"],
                "asln_score": a["asln_score"],
                "aj_score": a["aj_score"],
                "asln": asln_block,
                "aj": aj_block,
                "rj": rj_arr,
                "jp": jp_arr,
                "rs": rs_arr,
                "sp": sp_arr,
            }
        )

    out_path = ROOT / "site" / "aj_asln_data.json"
    with out_path.open("w", encoding="utf-8") as f:
        json.dump(
            {"charts": charts_out, "algorithms": algos_out},
            f,
            ensure_ascii=False,
            separators=(",", ":"),
        )

    kb = out_path.stat().st_size / 1024.0
    print(f"Wrote {out_path} ({kb:.1f} KB) | probe_charts={len(charts_out)} | algos={len(algos_out)}")


if __name__ == "__main__":
    main()
