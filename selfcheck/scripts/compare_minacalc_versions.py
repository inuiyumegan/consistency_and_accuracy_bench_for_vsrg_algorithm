#!/usr/bin/env python3
"""Compare CAB-VA benchmark results across MinaCalc versions: 0.68, 0.70, 0.72, 0.74, 0.75."""

from __future__ import annotations

import json
from pathlib import Path
import pandas as pd

from cab.parser.bench_loader import BenchmarkDataset
from cab.metrics.accuracy import evaluate_accuracy
from cab.metrics.scoring import score_accuracy

ROOT = Path(__file__).resolve().parents[2]

VERSIONS = ["0.68", "0.70", "0.72", "0.74", "0.75"]


def load_dataset():
    csv_file = ROOT / "samples/4k/uuzs_bench.csv"
    return BenchmarkDataset.load_from_csv(csv_file).samples


def compute_isacc_excl_ln(res_dir: Path, samples) -> tuple[float, float, float]:
    """Compute ISACC when LN charts are excluded."""
    preds_file = res_dir / "predictions.csv"
    if not preds_file.exists():
        return 0.0, 0.0, 0.0
    preds_df = pd.read_csv(preds_file)
    raw_dict = dict(zip(preds_df["path"], preds_df["got"]))

    sub_samples = [s for s in samples if not s.is_ln]
    sub_raw = [
        raw_dict[s.relative_path if hasattr(s, "relative_path") else str(s.file_path).split("samples/4k/")[-1]]
        for s in sub_samples
    ]
    acc = evaluate_accuracy(sub_samples, sub_raw, scale_type="non-nd")
    final_score, severity, penalty = score_accuracy(acc)
    return final_score, acc.spearman_rho, acc.weighted_stratified_rmse


def main():
    samples = load_dataset()
    rows = []

    for v in VERSIONS:
        res_dir = ROOT / f"results_minacalc_{v}_standard"
        json_file = res_dir / "cab_benchmark_result.json"
        summary_file = res_dir / "cab_multi_tier_summary.json"

        if not json_file.exists():
            print(f"Skipping {v}: {json_file} does not exist yet")
            continue

        with open(json_file, "r", encoding="utf-8") as fp:
            data = json.load(fp)

        # In-scope ACC (excl LN)
        isacc, rho_in, wrmse_in = compute_isacc_excl_ln(res_dir, samples)

        # Multi-tier breakdown
        tier_data = {}
        if summary_file.exists():
            with open(summary_file, "r", encoding="utf-8") as sfp:
                sdata = json.load(sfp)
                tiers_dict = sdata.get("tiers", {})
                if isinstance(tiers_dict, dict):
                    for tkey, tinfo in tiers_dict.items():
                        tier_data[tkey] = {
                            "cab": tinfo.get("total_score", 0.0),
                            "acc": tinfo.get("dimension_scores", {}).get("Ground-Truth Accuracy", 0.0),
                        }

        summary = data.get("score_summary", {})
        dims = summary.get("dimensions", {})
        acc_dim = data.get("dimension_1_accuracy", {})
        rows.append({
            "version": v,
            "cab_score": round(summary.get("total_score", 0.0), 2),
            "acc": dims.get("Ground-Truth Accuracy", 0.0),
            "isacc": round(isacc, 2),
            "ain": dims.get("Anti-Rate-Inversion", 0.0),
            "asln": dims.get("Anti-Short LN", 0.0),
            "ct": dims.get("Local Continuity", 0.0),
            "sp": dims.get("Computation Speed", 0.0),
            "aj": dims.get("Anti-Jitter", 0.0),
            "rho": round(acc_dim.get("spearman_rho", 0.0), 4),
            "wrmse": round(acc_dim.get("weighted_stratified_rmse", 0.0), 4),
            "num_cab": tier_data.get("number", {}).get("cab", "-"),
            "num_acc": tier_data.get("number", {}).get("acc", "-"),
            "grk_cab": tier_data.get("greek", {}).get("cab", "-"),
            "grk_acc": tier_data.get("greek", {}).get("acc", "-"),
            "inh_cab": tier_data.get("inhuman", {}).get("cab", "-"),
            "inh_acc": tier_data.get("inhuman", {}).get("acc", "-"),
        })

    df = pd.DataFrame(rows)
    print("\n" + "=" * 110)
    print("MINACALC VERSION COMPARISON (STANDARD BENCHMARK)")
    print("=" * 110)
    if not df.empty:
        print(df.to_string(index=False))
    print()


if __name__ == "__main__":
    main()
