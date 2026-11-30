#!/usr/bin/env python3
"""xdc1 的域内准确性 (ISACC)：排除 LN 内容后重拟合锚点、重算倒挂罚分。

口径与 `selfcheck/scripts/refresh_isacc.py` 完全一致：
「排除 LN」= `pattern == ln` 或 `subPattern` 以 `ln` 开头（因此 `ln course`
一并排除，`rc course` 保留）。之所以用离线重算而不是再跑一次
`--declare-scope`：`--declare-scope pattern:ln` 只能整族排除，无法只剔除
`ln course` 而保留 `rc course`，那样会偏离榜单口径。

用法:
    python3 selfcheck/adapters/xdc1/isacc.py [results_dir]
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from cab.metrics.accuracy import evaluate_accuracy  # noqa: E402
from cab.metrics.scoring import score_accuracy  # noqa: E402
from cab.parser.bench_loader import BenchmarkDataset  # noqa: E402

RUN_DIR = "results_xdc1_standard"


def is_ln(sample) -> bool:
    return sample.pattern.lower() == "ln" or sample.sub_pattern.lower().startswith("ln")


def compute(run_dir_name: str = RUN_DIR) -> dict:
    dataset = BenchmarkDataset.load_from_csv(str(ROOT / "samples/4k/uuzs_bench.csv"))
    root = (ROOT / "samples/4k").resolve()
    by_path = {s.file_path.resolve().relative_to(root).as_posix(): s for s in dataset}

    run_dir = ROOT / run_dir_name
    meta = json.loads((run_dir / "cab_benchmark_result.json").read_text(encoding="utf-8"))
    got = {}
    with (run_dir / "predictions.csv").open(encoding="utf-8-sig", newline="") as fp:
        for row in csv.DictReader(fp):
            if row["path"] in by_path:
                got[row["path"]] = float(row["got"])

    rc_keys = [p for p in got if not is_ln(by_path[p])]
    ln_keys = [p for p in got if is_ln(by_path[p])]

    result = evaluate_accuracy(
        [by_path[k] for k in rc_keys], [got[k] for k in rc_keys],
        scale_type=meta.get("scale_type", "auto"),
    )
    score, severity, penalty = score_accuracy(result)
    return dict(
        n_kept=len(rc_keys), n_dropped=len(ln_keys),
        score=score, rho=result.spearman_rho, mae=result.global_mae,
        wrmse=result.weighted_stratified_rmse, rmse=result.global_rmse,
        severity=severity, penalty=penalty,
        stratified={k: round(v, 4) for k, v in result.stratified_rmse.items() if v is not None},
        scale_type=meta.get("scale_type"),
    )


def main() -> int:
    run_dir = sys.argv[1] if len(sys.argv) > 1 else RUN_DIR
    r = compute(run_dir)
    print(f"运行目录          : {run_dir}")
    print(f"标尺             : {r['scale_type']}")
    print(f"保留 (非 LN)     : {r['n_kept']} 张   排除 (LN 内容): {r['n_dropped']} 张")
    print(f"域内 ISACC       : {r['score']:.2f} / 100")
    print(f"  spearman rho   : {r['rho']:.4f}")
    print(f"  global MAE     : {r['mae']:.4f}")
    print(f"  wRMSE (评分用)  : {r['wrmse']:.4f}")
    print(f"  global RMSE    : {r['rmse']:.4f}")
    print(f"  倒挂严重度 S    : {r['severity']:.4f}  (罚 {r['penalty']:.2f})")
    print("  分键型 RMSE    : " + json.dumps(r["stratified"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
