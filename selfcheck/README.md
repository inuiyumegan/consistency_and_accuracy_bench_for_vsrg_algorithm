# cab-va-selfcheck

CAB-VA（Consistency and Accuracy Bench for VSRG Algorithm）的**个人自查空间**。

这个仓库服务于算法作者自查，**不代表 CAB-VA 的官方口径**，也不包含任何维护内容。它挂在正式仓库的 `selfcheck/` 路径下作为 submodule，仅供本人使用。

## 定位

| 是 | 不是 |
|----|------|
| 个人笔记、草稿、灵感 | 官方文档 |
| 本地调试与维护脚本 | 可复现的基准结果 |
| 实验性结论、待验证假设 | 对外发布的口径 |

正式仓库：[consistency_and_accuracy_bench_for_vsrg_algorithm](https://github.com/inuiyumegan/consistency_and_accuracy_bench_for_vsrg_algorithm)

## 目录

```
tools/    # 结果维护工具（不重跑算法即可改写产物）
scripts/  # 批处理与数据集构建脚本
tests/    # 随工具一同迁来的单元测试
notes/    # 调研笔记与跨项目对比分析
```

### tools/

| 脚本 | 用途 |
|------|------|
| `backfill_domain_profile.py` | 为旧结果补齐领域适配画像（只补派生产物，幂等，不改算法数值） |
| `backfill_weighted_rmse.py` | 为旧结果补齐 `weighted_stratified_rmse` / `weighted_family_rmse`（从各档 JSON 搬运精确值，不重算；默认 dry-run） |
| `recompute_scores.py` | ACC 口径变更后免重跑重算分数（同时回写 JSON 与 Markdown） |
| `resync_md_scores.py` | 将 Markdown 报告里的分数与其同级 JSON 重新对齐 |
| `remove_grade.py` | 从历史产物中移除已废弃的复合字母等级（`score.grade`） |
| `uppercase_ng.py` | 批量统一文档中的 NG 缩写写法 |
| `audit_bench_csv.py` | **清单体检**：从 `.osu` 文件重算 `key_count`/`bpm`/`length` 并与 CSV 比对，另查路径缺失、pattern 与目录不符、子键型拼写、course 分段碎片、倍速阶梯单调性、两表一致性。`--check` 有硬性问题时退出码 1（可挂 CI） |
| `compare_external_bench.py` | **外部基准比对**：按 `[HitObjects]` 内容指纹（而非文件名）把对方仓库的谱面分成「已收录 / 磁盘有但未入清单 / 本地完全没有」三档，可按时段与名称过滤后导出候选清单 |
| `note_count_split.py` | **分段物量**：照 osu-split 口径重算 `key_count`——默认仅扫 `course` 并按 **4 首**切分（特殊曲数查 [`course_song_counts.csv`](course_song_counts.csv)），多余 `[Events]` 休息段优先按红线 TimingPoint 筛选，不足时退回最宽物件间隔；支持 `--dir`、`--csv`、`--sv2`、`--songs N`（见下） |
| `nd_span_curve.py` | **ND 物理跨度曲线**：由各算法的 `rate_curves.csv` 反解「ND +1.0 需要多少倍率」，按 ND 平滑后取中位数。区分 `mult`（星级，倍增）与 `add`（dan 级，加差）两种标定方式；输出 CSV 与上下双子图 |

### scripts/

| 脚本 | 用途 |
|------|------|
| `run_all_standard_benchmarks.sh` | 顺序跑全部内置算法的 standard 全量基准 |
| `run_all_quick_benchmarks.py` | 跑全部算法的 quick 基准并汇总 |
| `run_bench_remaining.sh` | 中断后续跑剩余批次 |
| `generate_all_algorithms_comparison.py` | 生成算法间对比图 |
| `annotate_bench_csv_paths.py` | 给 `uuzs_bench.csv` 补写文件路径列 |
| `normalize_sample_od.py` | 按 ND 档位归一化基准谱面的 OD（底层脚本，manifest 为覆盖写入） |
| `ingest_new_charts.py` | **新谱面纳入一键脚本**：OD 归一化 + 文档硬编码歌曲数同步（见下） |
| `fetch_malody_dan.py` | 从 Sayobot 镜像站下载 Malody 4K Dan v2/v3/v2(Sample) 谱面集至临时目录，并按整文件 SHA256 与 `[HitObjects]` 哈希与现有 `samples/4k/` 去重 |
| `add_reference_columns.py` | **参考难度填充**：对清单里每张谱跑 Mixed / xdc1 / Dan-Overlay / Daniel / Companella 五个算法，统一换算到 ND 后求平均写入 `reference` 列（见下） |
| `score_one_chart.py` | 单张谱面跑上述五算法并输出 ND 均值，用于给 `data/todo_bench.csv` 补单行 |
| `find_duplicate_charts.py` | 扫描疑似重复（歌名 + 音符数 + BPM 聚类），**只报不改** |
| `dedupe_todo_charts.py` | 按既定规则删重复谱面与 CSV 行，支持 `--dry-run`（规则见 `notes/todo_dedup_rules.md`） |
| `fill_uuzs_metadata.py` | 自动校准/补充 `key_count`、`bpm` 与 `length` 列——`course` 复用 [`note_count_split.py`](tools/note_count_split.py) 分段；`jack course` 全按 `jack`、`ln course` 全按 `ln`、标准四曲 `rc course` 第 3 首按 `speed` 口径校准 BPM |
| `split_reform_intros.py` | 将三张 REFORM INTRO 段位曲拆分为 12 首单曲 |

### 参考难度填充：`add_reference_columns.py`

给「待标注谱面清单」（如 `selfcheck/data/todo_bench.csv`）批量产出横向可比的参考难度。五个算法的原生坐标系互不相同，**原始读数不能直接平均**，脚本按官方口径各自换算到 ND：

| 算法 | 原生输出 | 换算到 ND |
|------|----------|-----------|
| Mixed | 已是 ND | 原样 |
| Companella | 已是 ND | 原样 |
| Daniel | Daniel 标尺（Alpha = 11.5） | `ND = x − 0.5` |
| Dan-Overlay | DP（Alpha = 11.5） | `ND = x − 0.5` |
| xdc1 | points（约 10–100） | `to_dan(points_to_raw(p))` |

**xdc1 的换算是作者官方口径**，来自 `Daniel/src/dan_scale.py`（Daniel v2.x 起引擎就是 XDC1，该文件即权威曲线）。脚本不依赖本地 Daniel 检出的版本，用的是逐字副本 `scripts/vendor/xdc1_dan_scale.py`。

换算正确性已交叉验证：在 856 张 standard 集上，上述换算对真值的 **MAE = 0.4274**（中位 0.2448），与 CAB-VA 自身 PAVA 校准的 ACC MAE 0.4135 吻合——两条独立路径得出同一结论。

输出列（输入 A–E 列保留）：`F reference`（五值均值），`G Mixed`、`H xdc1`、`I Dan-Overlay`、`J Daniel`、`K Companella`（均为 ND）。某个算法失败时该格留空，`reference` 取其余成功值的均值。

```bash
PYTHONPATH=. python3 selfcheck/scripts/add_reference_columns.py --dry-run   # 预览不写盘
PYTHONPATH=. python3 selfcheck/scripts/add_reference_columns.py --limit 5   # 只跑前 5 张
PYTHONPATH=. python3 selfcheck/scripts/add_reference_columns.py            # 全量并写回
```

### 新谱面纳入：`ingest_new_charts.py`

往 `samples/4k/uuzs_bench.csv` 追加新谱面后，有两件事很容易漏，这个脚本一次做完：

1. **OD 归一化** —— 从 `.osz` 解压出来的谱面带着原作者写的 OD，必须按 `expected`（ND）档位改写，否则会干扰读 OD 字段的算法（SRR 的 hit-leniency、Sunny 系估算器）。
2. **硬编码数字同步** —— 文档和注释里嵌着数据集总量与各档位样本量，属散文而非代码，**过期了不会报错**。脚本实时从 CSV 重算并回写。

同步范围（刻意收窄）：

| 文件 | 同步内容 |
|------|----------|
| `CAB_VA_USAGE_GUIDE.md` | 档位表：总量 + 3 个档位样本量 |
| `CAB_VA_USAGE_GUIDE_EN.md` | 同上（英文） |
| `cab/runner/config.py` | `# Full N maps` 注释 |
| `scripts/run_all_standard_benchmarks.sh` | `全量 N 张` 注释 |

**不改 README 横评表**：那里的「787 张」描述的是*历史评测口径*（分数是那批数据跑出来的），不是当前数据集大小，改了就等于伪造分数。表旁另有注脚说明口径。

用法：

```bash
python3 scripts/ingest_new_charts.py            # dry run（只报告）
python3 scripts/ingest_new_charts.py --apply    # 写入（OD + manifest + 文档）
python3 scripts/ingest_new_charts.py --check    # 有陈旧项则退出码 1（可挂 CI）
```

与 `normalize_sample_od.py` 的区别：后者 `--apply` 会把 manifest **覆盖**成只剩本次改动的行，丢掉早先批次的回滚记录；本脚本**合并**新旧记录，回滚能力始终完整。

### 分段物量：`note_count_split.py`

`key_count` 列记录 course 每首歌的物件数（`980-1499-1283-2071`）。它原先由 `fill_uuzs_metadata.py` 用**固定 3000ms 静音阈值**切分，容易在歌与歌衔接紧密时合段、歌内长休息/长音处碎切。

本工具按 osu!mania 社区口径（`uzxn/osu-split` 的 `osu-split.c`，经 `LeoBlackMT/nonebot-plugin-osumania-toolkit` 的 `/acc` 命令流通），并针对基准集段位结构做了三点固定化与改进：

| 规则 | 说明 |
|---|---|
| 曲数来源 | course 默认按 **4 首**切分；非 4 首例外（如 `Cyclone`、`Joker`、除 `I/II/III` 外的 `Stellar` 为 3 首，以及单曲特例或其它 2/5/6/7 曲段位）统一登记在 [`course_song_counts.csv`](course_song_counts.csv)，也可用 `--songs N` 临时指定 |
| 多余休息段筛选 | 当 `[Events]` 的 break 数多于 `songs - 1` 时，优先保留起止附近伴随**新非继承红线 TimingPoint**（新曲 BPM 重置）的 break，再按 break 时长从大到小裁切（避免 `REFORM v3 6th`、`REFORM FINAL Eta`、`Stellar Aither` 等图里较长的歌内休息段反超换歌休息段） |
| 休息段不足 / 计数 | break 数少于 `songs - 1` 时退回最宽物件间隔中点，仍不足时等分可玩时长；RC 计 1，LN 在 `--sv2` 下计 2；单曲默认不切分 |

```bash
# 单张谱面：位于 course/ 下会自动按默认 4 首或查表曲数切分
python3 tools/note_count_split.py 'samples/4k/course/....osu'

# 临时指定歌数（覆盖默认与查表）
python3 tools/note_count_split.py chart.osu --songs 3

# 仅比对 manifest 里 pattern=course 的条目（默认 dry-run）
python3 tools/note_count_split.py --manifest

# 指定待检 CSV（如 data/todo_bench.csv）或指定扫描文件夹
python3 tools/note_count_split.py --manifest --csv ../selfcheck/data/todo_bench.csv
python3 tools/note_count_split.py --dir ../samples/4k/course

# 写回 manifest 的 course key_count（写前自动生成 .bak）
python3 tools/note_count_split.py --manifest --apply
```

## 运行方式

**从正式仓库的 `selfcheck/` 目录内运行**（这些脚本靠 `Path(__file__).resolve().parent.parent.parent` 定位到正式仓库根，从而 import 到 `cab` 包）：

```bash
cd consistency_and_accuracy_bench_for_vsrg_algorithm/selfcheck
python3 tools/recompute_scores.py --dry-run
```

## notes/

| 笔记 | 内容 |
|------|------|
| `benchmark_comparison.md` | CAB-VA 与 [VSRG-DanEstimation-Benchmark](https://github.com/LeoBlackMT/VSRG-DanEstimation-Benchmark) 的对比分析（数据集关系、指标体系、方法论差异、可借鉴项） |

## 说明

- 私有仓库，外界无法访问。
- 内容随时可改，无提交信息规范约束。
- 如需引用到正式仓库，请先确认结论已验证。
