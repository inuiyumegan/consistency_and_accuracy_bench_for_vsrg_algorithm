# 外部快照 (External Snapshots)

本目录存放**第三方项目在特定时间点的数据快照**，用于交叉比对与回归核验。

具体数据的行为、许可与解释权归原作者所有；此处仅为复现对比结论而留存副本。

---

## 文件清单

| 文件 | 来源 | 快照日期 | 说明 |
| :--- | :--- | :--- | :--- |
| `leoblack_Mixed_2026-10-16.csv` | [LeoBlackMT/VSRG-DanEstimation-Benchmark](https://github.com/LeoBlackMT/VSRG-DanEstimation-Benchmark) `results/Mixed.csv` | 2026-10-16 | 对方 Mixed 算法的**逐谱面**结果，776 行 |
| `leoblack_index_2026-10-16.json` | 同上，`results/index.json` | 2026-10-16 | 对方结果目录的元信息（算法清单、文件大小、更新时间、数据来源） |
| `mma_stats_2026-10-16.json` | [ManiaMapAnalyser](https://mma-stats.leoblack.top/) 使用量仪表盘 API | 2026-10-16 | 近 90 天使用分布快照（`modes` 键型占比、`numericHistogram` 数值难度直方图等），供 `--declare-scope` 的用量让渡估算复算 |

---

## `leoblack_Mixed_*.csv` 结构

列：`bid,name,pattern,subPattern,expected,got,delta,deltaAbs`

- `bid`：osu! beatmap ID，**多数为空**，不能作为主键
- 没有独立标尺列，真值以 `expected` 表达
- 776 行，与其目录下其他算法文件同源同构

### 与 CAB-VA 的关系

列名与 CAB-VA 的逐谱面 `predictions.csv` 输出**高度重合**，但有关键差异：

| 列 | 对方 | CAB-VA |
| :--- | :--- | :--- |
| 路径标识 | `bid`（多为空） | `path`（相对 `samples/4k/`，唯一且稳定） |
| 算法读数 | `got`（单一读数） | `got`（原生读数，校准前）+ `numericdifficulty`（换算到 ND 标尺后，与报告 RMSE 同口径） |
| 声明域读数 | 无 | `ndinscope` / `deltainscope` / `deltaAbsinscope`（域外为 `NaN`，需 `--declare-scope`） |

交叉比对时建议以 `name` + `pattern` + `subPattern` 组合对齐，或先将对方数据按名称匹配到 CAB-VA 的 `path`。

### 许可提醒

对方仓库整体为 MIT，但**明确将样本数据排除在 MIT 之外**。本快照仅为内部比对留档，若需再分发请另行确认授权。

---

## 快照统计（2026-10-16 版）

| 指标 | 值 |
| :--- | :--- |
| 样本数 | 776 |
| `expected` 范围 | 1.00 ~ 18.30 |
| `delta` 范围 | −1.96 ~ +4.04 |
| RMSE | 0.6726 |
| MAE | 0.4146 |
| \|delta\| ≤ 0.5 占比 | 76.0% |
| pattern 分布 | tech 111 / stamina 131 / speed 177 / jack 221 / ln 102 / course 34 |

> 复算方式：直接对 `delta` 列取均方根，无需额外换算。
