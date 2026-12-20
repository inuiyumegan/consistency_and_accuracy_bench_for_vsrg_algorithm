#!/usr/bin/env python3
"""Build static dataset JSON (`site/sp_data.json`) for the CAB-VA Computation Speed (SP) view."""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cab.metrics.speed_metric import SP_ANCHOR_GAMMA, SP_ANCHOR_SCORE, SPEED_FLOOR_MS_PER_S
from cab.parser.bench_loader import BenchmarkDataset
from cab.runner.suite import _is_speed_probe
from scripts.build_landscape_site import ALGO_DISPLAY_MAP, resolve_run_dir


def _classify_host_env(env: Dict[str, Any]) -> Dict[str, Any]:
    cpu_model = str(env.get("cpu_model") or "").strip()
    cpu_cores = env.get("cpu_cores")
    os_str = str(env.get("os") or "").strip()

    if "Xeon" in cpu_model and "2.20GHz" in cpu_model:
        short_cpu = "Intel Xeon 2.20GHz"
    elif "EPYC 7B12" in cpu_model:
        short_cpu = "AMD EPYC 7B12"
    elif "EPYC 9B14" in cpu_model:
        short_cpu = "AMD EPYC 9B14"
    elif "i7-14650HX" in cpu_model:
        short_cpu = "Intel i7-14650HX"
    else:
        short_cpu = (
            cpu_model.replace("(R)", "")
            .replace("(TM)", "")
            .replace("Intel Core ", "Intel ")
            .replace("CPU @ ", "")
            .strip()
        )
        short_cpu = " ".join(short_cpu.split()) or "Unknown"

    if "i7-14650HX" in cpu_model or "arch" in os_str.lower():
        host_kind = "local"
    elif "6.6." in os_str or "Xeon" in cpu_model or "EPYC" in cpu_model:
        host_kind = "colab"
    else:
        host_kind = "local"

    return {
        "host_kind": host_kind,
        "host_cpu": short_cpu,
        "cpu_model": cpu_model,
        "cpu_cores": int(cpu_cores) if cpu_cores is not None else None,
        "os": os_str,
    }


def _shorten_probe_name(name: str) -> str:
    s = name.replace("Various Artists - ", "")
    if "4K LN Dan Courses v2" in s:
        part = s.split("[")[-1].rstrip("]").replace(" (Marathon)", "")
        return f"LN Dan · {part}"
    if "Dan ~ REFORM ~" in s:
        part = s.split("[")[-1].rstrip("]").replace(" (Marathon)", "").replace("~ ", "").replace(" ~", "")
        return f"REFORM · {part}"
    return s[:28]


def main() -> None:
    ds = BenchmarkDataset.load_from_csv(ROOT / "samples/4k/uuzs_bench.csv")
    sp_samples = [s for s in ds.get_accuracy_samples() if _is_speed_probe(s)]

    probes: List[Dict[str, Any]] = []
    for idx, s in enumerate(sp_samples):
        bm = s.load_beatmap()
        dur = float(bm.duration_seconds)
        notes = len(bm.hit_objects)
        group = "LN Dan v2" if "4K LN Dan Courses v2" in s.name else "REFORM Dan"
        probes.append(
            {
                "idx": idx,
                "name": s.name,
                "short_name": _shorten_probe_name(s.name),
                "group": group,
                "duration_s": round(dur, 2),
                "notes": notes,
                "nps": round(notes / max(dur, 1.0), 2),
                "expected": round(float(s.expected), 2),
                "sub_pattern": s.sub_pattern or s.pattern,
            }
        )

    algos: List[Dict[str, Any]] = []
    for folder, display_name in ALGO_DISPLAY_MAP.items():
        res_dir = resolve_run_dir(folder)
        res_json = res_dir / "cab_benchmark_result.json"
        if not res_json.is_file():
            continue
        doc = json.loads(res_json.read_text(encoding="utf-8"))
        score_sum = doc.get("score_summary", {})
        d6 = doc.get("dimension_6_speed", {})

        raw_rows: List[tuple[int, float]] = []
        sp_csv = res_dir / "speed_samples.csv"
        if sp_csv.is_file():
            with sp_csv.open(encoding="utf-8-sig", newline="") as fp:
                for row in csv.DictReader(fp):
                    try:
                        pidx = int(row["index"])
                        ms_s = float(row["speed_ms_per_s"])
                    except (KeyError, TypeError, ValueError):
                        continue
                    raw_rows.append((pidx, ms_s))

        # Legacy 34-probe archives included THETA at index 33 (or index 18 in
        # 19-probe rice-only runs that skipped the first 15 LN Dan v2 charts).
        ev_cnt = int(d6.get("evaluated_count") or 0)
        is_legacy_rice_19 = (ev_cnt == 19 and len(raw_rows) == 19 and max((p for p, _ in raw_rows), default=-1) == 18)
        sp_samples_rows: List[List[float]] = []
        for pidx, ms_s in raw_rows:
            if is_legacy_rice_19:
                if pidx == 18:  # exclude legacy REFORM THETA probe
                    continue
                mapped_idx = 15 + pidx
            elif pidx == 33:    # exclude legacy REFORM THETA probe
                continue
            else:
                mapped_idx = pidx
            if 0 <= mapped_idx < len(probes):
                tot_ms = ms_s * probes[mapped_idx]["duration_s"]
                sp_samples_rows.append([mapped_idx, round(ms_s, 5), round(tot_ms, 2)])

        if is_legacy_rice_19:
            ev_cnt = 18
        elif ev_cnt > len(probes):
            ev_cnt = len(probes)
        sp_env = (d6.get("speed_source") or {}).get("environment") or doc.get("environment") or {}
        host_info = _classify_host_env(sp_env)
        algos.append(
            {
                "id": folder,
                "slug": folder.replace("results_", "").replace("_standard", ""),
                "name": display_name,
                "total": score_sum.get("total_score"),
                "sp_score": d6.get("speed_score"),
                "evaluated_count": ev_cnt,
                **host_info,
                "median_ms_per_s": round(float(d6["median_speed_ms_per_s"]), 5) if ev_cnt and d6.get("median_speed_ms_per_s") is not None else None,
                "avg_ms_per_s": round(float(d6["average_speed_ms_per_s"]), 5) if ev_cnt and d6.get("average_speed_ms_per_s") is not None else None,
                "p95_ms_per_s": round(float(d6["p95_speed_ms_per_s"]), 5) if ev_cnt and d6.get("p95_speed_ms_per_s") is not None else None,
                "max_ms_per_s": round(float(d6["max_speed_ms_per_s"]), 5) if ev_cnt and d6.get("max_speed_ms_per_s") is not None else None,
                "realtime_factor": round(float(d6["realtime_factor"]), 1) if ev_cnt and d6.get("realtime_factor") is not None else None,
                "baseline_ratio": round(float(d6["baseline_ratio"]), 4) if ev_cnt and d6.get("baseline_ratio") is not None else None,
                "baseline_ms_per_s": round(float(d6["baseline_ms_per_s"]), 5) if ev_cnt and d6.get("baseline_ms_per_s") is not None else None,
                "duration_seconds": round(float(doc["duration_seconds"]), 2) if doc.get("duration_seconds") is not None else None,
                "samples": sp_samples_rows,
            }
        )

    algos.sort(key=lambda a: (a["sp_score"] if a["sp_score"] is not None else -1.0), reverse=True)
    out = {
        "meta": {
            "probe_count": len(probes),
            "algo_count": len(algos),
            "baseline_name": "MinaCalc 0.72.3",
            "anchor_score": SP_ANCHOR_SCORE,
            "anchor_gamma": SP_ANCHOR_GAMMA,
            "floor_ms_per_s": SPEED_FLOOR_MS_PER_S,
        },
        "probes": probes,
        "algorithms": algos,
    }
    out_file = ROOT / "site/sp_data.json"
    out_file.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {out_file} ({out_file.stat().st_size / 1024:.1f} KB) | probes={len(probes)} | algos={len(algos)}")


if __name__ == "__main__":
    main()
