#!/usr/bin/env python3
"""Apply the official-native SP measurement to MinaCalc's result JSONs.

The MinaCalc entry is scored on the official C++ engine (MinaCalc 515), not on
the WebAssembly build that Leo_Black's analyser bundles. Its accuracy readings
are the same either way for 4K, but its *speed* is not: timing the wasm pack
charges the algorithm for the packaging. `measure_native_sp.py` produces the
native numbers; this script writes them in and recomputes the total.

Only SP moves, so the total scales by exactly the SP discount ratio:
    total = ACC * prod(dim discounts)  ->  total *= new_disc / old_disc

Usage:
    python3 selfcheck/scripts/apply_native_sp.py --measure /tmp/native_sp.json [--dry-run]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUN_DIR = ROOT / "results_minacalc_standard"
TARGETS = {
    "all": [RUN_DIR / "cab_benchmark_result.json", RUN_DIR / "all/cab_benchmark_result.json"],
    "number": [RUN_DIR / "number_dan/cab_benchmark_result.json"],
    "greek": [RUN_DIR / "greek_dan/cab_benchmark_result.json"],
    "inhuman": [RUN_DIR / "inhuman_dan/cab_benchmark_result.json"],
}
BETA_SP = 0.05


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--measure", required=True, help="JSON produced by measure_native_sp.py")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    measured = json.loads(Path(args.measure).read_text(encoding="utf-8"))
    per_tier = {"all": dict(v_ms_per_s=measured["v_ms_per_s"], sp=measured["sp"])}
    per_tier.update(measured.get("tiers", {}))

    for tier, paths in TARGETS.items():
        stats = per_tier.get(tier) or {}
        if not stats.get("v_ms_per_s"):
            print(f"[skip] {tier}: no measurement")
            continue
        for path in paths:
            if not path.is_file():
                continue
            doc = json.loads(path.read_text(encoding="utf-8"))
            dims = doc["score_summary"]["dimensions"]
            old_sp = dims["Computation Speed"]
            new_sp = round(stats["sp"], 2)
            if abs(old_sp - new_sp) < 1e-9:
                continue

            old_disc = doc["score_summary"]["discounts"]["Computation Speed"]
            new_disc = 1.0 - BETA_SP * (1.0 - new_sp / 100.0)
            old_total = doc["score_summary"]["total_score"]
            new_total = round(old_total * new_disc / old_disc, 2)

            dims["Computation Speed"] = new_sp
            doc["score_summary"]["discounts"]["Computation Speed"] = new_disc
            doc["score_summary"]["total_score"] = new_total
            block = doc.get("dimension_6_speed", {})
            block["average_speed_ms_per_s"] = stats["v_ms_per_s"]
            block["speed_score"] = new_sp
            block["speed_source"] = {
                "kind": "official-native",
                "binary": measured["binary"],
                "minacalc_version": 515,
                "races_per_call": measured["rates_per_call"],
                "charts": measured["charts"],
                "probe_charts": measured.get("probe_charts", 0),
                "note": ("Timed on the official C++ engine via Companella's Rust binding; "
                         "one invocation computes all 14 rates, so per-chart cost is elapsed/14. "
                         "Main-tier SP uses the curated 33-chart probe subset; tier SPs use the "
                         "full set. median/p95/max below remain adapter (wasm) readings."),
            }
            doc["dimension_6_speed"] = block

            tag = path.parent.name if path.parent != RUN_DIR else "main"
            if args.dry_run:
                print(f"[dry] {tag:<10} SP {old_sp:>6.2f} -> {new_sp:>6.2f}  总分 {old_total:>6.2f} -> {new_total:>6.2f}")
            else:
                path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                print(f"[ok ] {tag:<10} SP {old_sp:>6.2f} -> {new_sp:>6.2f}  总分 {old_total:>6.2f} -> {new_total:>6.2f}")

    # The scoreboard generator reads cab_multi_tier_summary.json for the main row,
    # so the same override has to land there too.
    summary_path = RUN_DIR / "cab_multi_tier_summary.json"
    if summary_path.is_file():
        doc = json.loads(summary_path.read_text(encoding="utf-8"))
        for tier, block in doc.get("tiers", {}).items():
            stats = per_tier.get(tier) or {}
            if not stats.get("v_ms_per_s"):
                continue
            dims = block.get("dimension_scores") or {}
            old_sp = dims.get("Computation Speed")
            if old_sp is None:
                continue
            new_sp = round(stats["sp"], 2)
            if abs(old_sp - new_sp) < 1e-9:
                continue
            old_disc = 1.0 - BETA_SP * (1.0 - old_sp / 100.0)
            new_disc = 1.0 - BETA_SP * (1.0 - new_sp / 100.0)
            block["total_score"] = round(block["total_score"] * new_disc / old_disc, 2)
            dims["Computation Speed"] = new_sp
            if args.dry_run:
                print(f"[dry] summary/{tier:<9} SP {old_sp:>6.2f} -> {new_sp:>6.2f}  total -> {block['total_score']}")
        if not args.dry_run:
            summary_path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            print("[ok ] multi-tier summary updated")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
