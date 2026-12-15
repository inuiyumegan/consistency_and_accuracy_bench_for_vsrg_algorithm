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


def _shorten_probe_name(name: str) -> str:
    s = name.replace("Various Artists - ", "")
    if "4K LN Dan Courses v2" in s:
        part = s.split("[")[-1].rstrip("]").replace(" (Marathon)", "")
        return f"LN Dan · {part}"
    if "Dan ~ REFORM ~" in s:
        part = s.split("[")[-1].rstrip("]").replace(" (Marathon)", "").replace("~ ", "").replace(" ~", "")
        if "EXTRA ~ THETA" in s:
            return "REFORM · THETA"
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

        sp_samples_rows: List[List[float]] = []
        sp_csv = res_dir / "speed_samples.csv"
        if sp_csv.is_file():
            with sp_csv.open(encoding="utf-8-sig", newline="") as fp:
                for row in csv.DictReader(fp):
                    try:
                        pidx = int(row["index"])
                        ms_s = float(row["speed_ms_per_s"])
                    except (KeyError, TypeError, ValueError):
                        continue
                    if 0 <= pidx < len(probes):
                        tot_ms = ms_s * probes[pidx]["duration_s"]
                        sp_samples_rows.append([pidx, round(ms_s, 5), round(tot_ms, 2)])

        ev_cnt = int(d6.get("evaluated_count") or 0)
        algos.append(
            {
                "id": folder,
                "slug": folder.replace("results_", "").replace("_standard", ""),
                "name": display_name,
                "total": score_sum.get("total_score"),
                "sp_score": d6.get("speed_score"),
                "evaluated_count": ev_cnt,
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
