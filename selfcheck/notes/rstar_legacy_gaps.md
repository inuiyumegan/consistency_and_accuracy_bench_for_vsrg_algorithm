# 旧结果里 r\* 逐谱列的历史空缺（2026-10-22 之前的 runs）

## 现象

`metric_inputs.csv` 的 `rstar_jitter` / `rstar_sln` 两列，在 2026-10-22 之前生成的目录里，
只有"落在采样网格内"的谱面有值，补测过的谱面是空格（每列最多 300 行，对应 300 张探针谱）：

| 目录 | `rstar_jitter` 非空 | `rstar_sln` 非空 |
| :--- | ---: | ---: |
| `results_minacalc_0.70_standard`（22 日重跑，对照） | **300** | **300** |
| `results_minacalc_standard`（0.72.3） | 223 | 300 |
| `results_minacalc_0.75_standard` | 213 | 300 |
| `results_minacalc_0.74_standard` | 212 | 300 |
| `results_companella_standard` | 255 | 300 |
| `results_mixed_standard` | 297 | 295 |
| `results_dan-overlay_standard` | 300 | 296 |
| `results_treestar_standard` | 296 | 296 |

## 原因

r\* 的目标读数若落在 `D(0.9)…D(2.0)` 之外，`suite._resolve_rstar()` 会用 0.8 / 0.7（低端）
或 3.0 / 4.0（高端）补测一次再插值。**补测读数不会并入 `rate_curves.csv`**（3.0/4.0 会污染
AIN——AIN/CT 都以 `min_rate=1.0` 过滤），而账本当时是"重新反查曲线"来填这一列的，
所以恰好把需要补测的那批谱写成了空。

22 日的修复：`BenchmarkRunResult` 带上 `rstar_jitter` / `rstar_sln` 映射，
`metric_ledger.build_metric_input_rows()` 优先读映射、读不到才退回反查。

## 影响面

**不影响任何分数。** 中位数等聚合量存在 `metric_scalars.csv` 的 `aj_rstar_median` /
`sln_rstar_median` 里，`rescore_from_ledger.py --check` 对上述目录均复现 +0.00。

受影响的只是"逐谱可核对性"：想验证某张谱为什么得到那个 r\*，会在 CSV 里看到空格。

## 补齐方式

重跑对应目录即可（确定性，分数不变，只是把列写全）。7 个目录实测约 1.5 小时，
其中 `results_treestar_standard` 单独占约 50 分钟。

若不重跑，核对时可以按曲线手工复算：低端越界的谱，其真实 r\* 落在 0.7–0.9 之间。
