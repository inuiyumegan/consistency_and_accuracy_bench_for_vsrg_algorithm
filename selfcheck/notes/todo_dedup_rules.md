# 待入库谱面的去重规则与执行记录（2026-11-25）

## 背景

`samples/4k/todo_bench.csv` 收的是待入库谱面（Malody Dan + REFORM 各版本），
来源是 `_staging_malody_dan/` 与 `_staging_all_zip/`。这两批谱面来自不同的段位体系，
**同一首曲子会被多个包重复打包**，因此入库前需要去重。

文件名看不出重复——`jack/Chocolate Disco(rg6v3).osu` 这种名字完全没有 Malody 字样，
真正的来源信息在 `.osu` 的 `[Metadata]` 里。所以判定必须读文件内容，不能看文件名。

## 判定手段

按可靠性从高到低：

| 手段 | 说明 | 可靠性 |
| :--- | :--- | :--- |
| 整文件 SHA256 | 字节级完全相同 | 最高，但几乎不命中（各包会重写元数据） |
| `[TimingPoints]` + `[HitObjects]` 哈希 | 忽略元数据差异 | 高 |
| **音符数 + 时长** | 最实用的判据 | 高（实测足够） |
| **音符间隔模式哈希** | 把相邻间隔归一化后哈希，对整体倍速与分段加速都鲁棒 | 高，能识别"前奏加速"这种变体 |
| BeatmapID | 同一谱的不同副本 | 中（REFORM 各包共享 ID） |
| 歌曲名 | 只在 Title 是原曲名时可靠 | 低（段位包的 Title 是包名） |

**教训**：一开始想用"歌曲名匹配"自动找重复，结果在 257 张里误匹配 94 张
（`1st marathon`、`d`、`t` 这类噪声全命中）。歌曲名匹配在段位包场景下**不可用**，
必须配合音符数与 BPM。

## 已确认的去重规则

### 1. 已记录的优先

主库 `uuzs_bench.csv` 里已有的谱面，staging 里的副本一律删除。

**但倍速变体不算重复**：主库的 `Dusk(mintapril)` 有 1.0x/1.1x/1.2x/1.3x 四张，
它们的 `expected` 各不相同（8 / 11 / 12.6 / 13.6），是有效数据，保留。
只有 staging 里的**同倍速副本**才删。

### 2. 前奏加速/减速不算独立版本

**这是最容易误判的一类。** 某些包会在开头插一段变速段落，导致：

- 音符数**完全相同**
- 时长**完全相同**
- 首段 BPM 不同
- **主 BPM 相同**

典型例子：

| 谱面 | 音符 | 时长 | 首段 BPM | 主 BPM |
| :--- | ---: | ---: | ---: | ---: |
| `jack/Sweet Cherry X.osu`（主库，保留） | 1487 | 106.9s | 135.23 | 135.23 |
| `Malody Regular-6 Sweet Cherry X`（删） | 1487 | 106.9s | **155.44** | 135.23 |
| `tech/WAVE.osu`（主库，保留） | 1777 | 110.8s | 130.00 | 130.00 |
| `Malody Regular-7 Wave`（删） | 1777 | 110.8s | **105.91** | 130.00 |
| `jack/Scorpion Dance.osu`（主库，保留） | 1952 | 131.6s | 134.00 | 134.00 |
| `Malody Sp1 - Scorpion Dance`（删） | 1952 | 131.6s | **99.96** | 134.00 |

判据：**主 BPM 相同 + 音符数相同 → 同一张谱**，首段 BPM 差异只是前奏处理。

### 3. REFORM 版本优先级

REFORM 各包互相收录同一批段位曲。同一张谱（音符数 + 时长相同）出现在多个包时，
保留**最新**的包。版本从旧到新：

```
Dan - Pre-v1  <  sample v3  <  sample v2  <  v2  <  v1  <  pre-v1  <  extra.Dan  <  ultra.Dan
```

**注意 `Dan - Pre-v1` 要特殊处理**：它名字带 "Pre-v1" 但实际是**最早的总集包**
（含完整 1st–10th 段位曲），后来的 `1st Pack - v1` / `2nd Pack - v1` 都是它的子集重发，
所以优先级要排在 v1 之前，而不是按名字排在 pre-v1 之后。

对应 `selfcheck/scripts/dedupe_todo_charts.py` 里的 `PACK_RANK`。

### 4. 上传错误

`Boulafacet` 在 Malody 两个包里各出现一次，音符数相同（2460）但 BPM 不同：

- `Malody 4K Extra Dan v2-Tech [Extra-7 Boulafacet]` — 170.00 BPM（保留）
- `Malody v2 Sample-Speed+Tech [Sp7 - Boulafacet-tech]` — 154.13 BPM（删除）

170 / 154.13 = 1.103，Sample 包是错误上传。

### 5. 愚人节谱面

`Inner Universe` 的 `[Extra-Final (1.45x)]` 是愚人节谱面，**难度极不平衡**，不适合做基准。
（与主库 `Inner Universe x1.885` 也构成重复：5061 vs 5060 音符，时长/BPM 全同。）

## 跨来源重复的确凿判据

主库 `course/` 里的 REFORM 段位课（Thaumiel 版）与 staging 的 REFORM 包（DDMythical 版）
**内容完全相同**——同样的音符数、时长、间隔模式。这类共 11 张，
按规则 1 删 staging 版，保留主库 `course/` 版。

用音符间隔模式哈希（`[HitObjects]` 的相邻间隔归一化后取 SHA256）可以稳定识别，
即使元数据、BPM 段、作者全都不一样。

## 执行结果

| 轮次 | 操作 | 数量 |
| :--- | :--- | ---: |
| 1 | 删除 CSV 中的全空行 | 6 |
| 2 | Dusk 重复（主库已有） | 2 |
| 3 | Boulafacet 上传错误 | 1 |
| 4 | REFORM 同段位重复（保留新版） | 7 |
| 5 | 主库 course 已有（A 类） | 11 |
| 6 | Scorpion Dance 前奏加速（B 类） | 1 |
| 7 | staging 内部重复（C 类） | 1 |
| 8 | Inner Universe / Sweet Cherry X / Wave | 3 |
| — | **合计删除** | **32** |
| — | **还原**（4th Pack 的 EXTRA-ZETA，之前误删） | **1** |

最终：`todo_bench.csv` **237 行**，磁盘 staging **237 个 `.osu`**，零孤儿、零缺失。

## 工具

| 脚本 | 用途 |
| :--- | :--- |
| `selfcheck/scripts/find_duplicate_charts.py` | 扫描候选重复（歌名 + 音符数 + BPM 聚类），只报不改 |
| `selfcheck/scripts/dedupe_todo_charts.py` | 按上述规则去重，支持 `--dry-run` |
| `selfcheck/scripts/score_one_chart.py` | 给单张谱面算五算法 ND 均值，用于补行 |
| `selfcheck/scripts/add_reference_columns.py` | 批量填充 `reference` 与五个算法列 |

## 遗留

- 主库 `uuzs_bench.csv`（855 张）内部也有 29 组"同底谱多张"，但那些是**同一首歌的不同倍速版本**，
  `expected` 各不相同，属于有效数据，不应去重。
- `Otenba Renjyo` 在主库有两张（`speed/` 下，2154 音符，BPM 157.94 / 159.62），
  按"倍速不同"保留——但两张的 `pattern` 都标成 `speed`，且 `expected` 相差 0.8（10.4 vs 11.2），
  实际是同一底谱的 0.95x 关系。日后如果要严格去重需再议。
