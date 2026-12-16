# CAB-VA：下落式定轨音游难度算法一致性与准确性基准测试

**Consistency and Accuracy Bench for VSRG Algorithm (`cab`)**

**English Version**: [README_EN.md](./README_EN.md)

> **在线交互式排行榜与诊断可视化站**：**[https://inuiyumegan.github.io/consistency_and_accuracy_bench_for_vsrg_algorithm/](https://inuiyumegan.github.io/consistency_and_accuracy_bench_for_vsrg_algorithm/)**
> 跨算法排行总榜（`排行总榜 LEADERBOARD`，覆盖全部 **43 个**参评算法/版本）、原始指标与擅长领域画像、全量 **1444 张** RC 谱面物理结构地形校准图（`ACC`）、倍速倒吸相图（`AIN`）、短面与长条断崖分析（`ASLN`）、局部连续性脉冲突变图（`CT`）、段位算力评测（`SP`）以及微抖动与排列门控图谱（`AJ`）均已迁移至 GitHub Pages 主页集中展示，README 本页仅保留基准方法论与本地运行指南。

---

CAB-VA 是一套面向下落式定轨音乐游戏（VSRG，当前聚焦 osu!mania 4K）难度评级算法的标准化黑盒基准测试框架，旨在通过真实玩家标定真值与高强度物理扰动探针，系统暴露算法中的四类反直觉工程缺陷：

- **倍速倒吸 (Rate Inversion)**：加速后客观物理要求增加，算法输出反而下降；
- **分段断崖 (Cliffing)**：硬阈值切分导致细微扰动下难度断崖式跳变；
- **抖动过敏 (Jitter Sensitivity)**：数毫秒的时间偏移引起评级剧烈震荡；
- **短面虚高 (Short LN Inflation)**：49–59ms 的短面被按完整长键计量，导致膨胀。

## 缘起（作者的话）

现在 mania 谱面算法越来越多，不仅限于 MSD 和 [Interlude](https://github.com/YAVSRG/Interlude) 这种由开发者牵头制作的，或者 [SunnyXXY Rework](https://github.com/sunnyxxy/Star-Rating-Rebirth) 等其他 rework 一样多年磨一剑做出来的算法，许多更有针对性的、迭代更快的算法如 [Companella](https://github.com/leyna64/companella)、[Daniel](https://github.com/TheBagelOfMan/Daniel)、[ISOR](https://github.com/acarranzao1a-png/Dan-Overlay) 开始涌现。

训练算法的方式也不仅限于根据训练集使用线性或决策树的方式来制作“二级算法”，ppy.sb 服的服主阿日（[Arily](https://github.com/arily)）最先使用大量回放做出来了效果不错的 pp 系统，后续也有可能会有其他玩家想到这种办法，勃勃生机，万物竞发……

社区越来越迫切地需要更加权威的、来形容自己的算法有多牛逼的方式。

那么由我这个退坑透明小资历制作的 Consistency and Accuracy Bench for VSRG Algorithm（简称 CAB-VA），随便你喜欢叫什么，唐唐发布。

> **注**：不推荐学习某些 LLM，直接用决策树猛猛蹬这个 benchmark 来刷高分，容易过拟合，到时候你的算法修都修不好。
> 本基准的总分 (CAB-Score) 更能体现的是一个算法的综合能力，一般玩家看哪个算法 **ISACC** 更高就行了。
> 收录与否纯看心情，如果火了欢迎提交 PR。

*后面基本都是 AI 写的了，将就着看吧。*

## 在线榜单与可视化平台

所有参评算法的最新横评结果与诊断图表均维护在 **[CAB-VA 交互式主页](https://inuiyumegan.github.io/consistency_and_accuracy_bench_for_vsrg_algorithm/)**（部署自本仓库 [`site/`](./site/) 目录）：

- **排行总榜 (`LEADERBOARD`)**：包含全部参评算法（含不同版本、分支与体系分组）的 `CAB 总分`、`ACC`、`ISACC`、`SCP 声明范围`、`AIN`、`ASLN`、`CT`、`SP`、`AJ`、未百分制原始指标、分键型擅长领域画像以及开源仓库/提交追踪。
- **六维诊断图谱 (`ACC / AIN / ASLN / CT / SP / AJ`)**：支持按算法体系切换对比，直接检视每张谱面的预测偏差、倍速崩溃相图、短面等效倍速分布、局部脉冲断崖与段位算力倍率。

## 快速开始

环境要求：Python 3.10+（依赖 `numpy` / `scipy` / `pandas` / `matplotlib` / `rich` / `PyYAML`）。

```bash
# 安装
pip install -e .

# 查看全部参数
./cab_run.sh run --help
```

基准不附带任何算法，用以下任一方式指定要测的算法：

```bash
# 方式一：直接给命令（{input} 会被替换为谱面路径）
./cab_run.sh run --cmd "./my_algorithm --file {input}" --mode quick --output-dir results_quick

# 方式二：先写进 ~/.config/cab/algorithms.yaml，再按名字调用
./cab_run.sh run --algorithm myalgo --mode standard --output-dir results_myalgo_standard
```

`quick` 为分层抽样的开发模式（数十秒）；`standard` 为正式模式，ACC 使用全量 **1735 张**谱面，扰动测试使用均匀分层的标准探针清单，SP 单独使用 **33 张**段位探针。协议完整说明、注册表格式与并发建议见 [使用指南 §2](CAB_VA_USAGE_GUIDE.md#2-快速上手-quick-start) 与 [§5](CAB_VA_USAGE_GUIDE.md#5-算法标准接入协议算法兼容基准-algorithm-compatible-benchmark-protocol)。

## 评测体系与方法论

### 1. 六维结构（ACC 主干 + 五维乘性折扣）

| 维度 | 折扣 β | 核心指标 |
| :--- | :---: | :--- |
| 基准准确性 (ACC) | **主干** | **双边际均衡 ND-RMSE**（子键型边际 × 1.0-ND 封顶难度分段边际，各占 50%）、MAE、**难度分段封顶加权 Spearman ρ**、同级相对离散度 WTD；含结构倒挂惩罚与**键型覆盖率折扣**（拒测的键型按权重扣分） |
| 抗倍速倒吸 (AIN) | 15% | 1.0倍速 ~ 2.0倍速 逐档缩放下的单调性包络违例（1ms 量化容忍阈值） |
| 抗短面虚高 (ASLN) | 15% | 49 ~ 59ms 短面注入；**等效倍速偏差**（目标 r\* ≈ 1.0，双侧对称）+ **长条连续探针门控**（忽略或暴力剥离长条者归零） |
| 局部连续性 (CT) | 10% | 高密微步进采样 + 局部李普希茨断崖与平滑粗糙度检测 |
| 计算速度 (SP) | 5% | 相对 **MinaCalc 0.72.3** 的同机串行耗时比（33 张段位探针；锚定 Hill 曲线：**基准自身 = 90 分**，快于基准仍可加分） |
| 抗抖动与排列 (AJ) | 5% | **OD 自适应微观抖动**（9 ~ 11ms，判定窗内）+ **同密度局部排列变形探针门控**（惩罚对排列不敏感的粗暴密度算法） |

$$\text{Total} = \text{ACC} \times \prod_{i}\left[1 - \beta_i\left(1 - \frac{s_i}{100}\right)\right]$$

### 2. 难度档位划分（四档切片）

| 档位 | 难度区间 | 评测维度 |
| :--- | :---: | :--- |
| 全域段 (All Range) | ≥ -2.5 | 六维全量 |
| 数字段 (Number Dan) | [-2.5, 10.5) | 静态三维 (ACC / ASLN / AJ) |
| 字母段 (Greek Dan) | [10.5, 15.5] | 静态三维 |
| 非人类段 (Inhuman Dan) | > 15.5 | 静态三维 |

### 3. 跨标尺校准与 ACC 双边际均衡

- **ND (Numeric Difficulty)**：将 Alpha (11.0)、Beta (12.0) 至 Theta (18.0) 等希腊字母段位表达为连续数值标尺，作为本基准真值空间。非 ND 标尺算法（星数 SR、MSD 等）通过**群组质心锚定 + 带权保序回归 (PAVA)** 映射至 ND 空间统一计算校准 RMSE，并忠实记录宏观层级倒挂。
- **ACC 双边际均衡与难度分段封顶加权**：由「子键型边际（区分同键型内亚类，固定键型权重）」与「难度分段边际（自 −2.5 起按 **1.0 宽 ND 分段**，每桶采用封顶权重 $w_b = \min(n_b, 20)$）」各占 50% 合成：
  $$\text{RMSE}_{scored} = 0.5 \times \text{RMSE}_{subpattern} + 0.5 \times \text{RMSE}_{segment}$$
  同时，**Spearman ρ** 也采用同一套 1.0 宽 ND 封顶桶权（每张谱面权重 $w_b / n_b$）计算加权秩相关，消除样本在高难段扎堆导致的分布偏置（完整推导见 [使用指南 §1.10](CAB_VA_USAGE_GUIDE.md#110-acc-双边际均衡的完整推导)）。
- **领域适配画像**：相关性计算始终涵盖全量数据集，同时按 `比值 = 该键型 RMSE / 各键型 RMSE 中位数` 判定 **擅长 (≤ 0.80x)**、**达标 (0.80 ~ 1.20x)**、**不擅长 (> 1.20x)**（样本不足 20 张时不判定），结果输出到报告及交互式榜单的「擅长领域」视图。

## 黑盒接入与本地测试

基准只做两件事：把 `.osu` 谱面的路径交给算法，从标准输出读回一个数值：

```text
基准 → 算法：/path/to/beatmap.osu（命令行参数）
算法 → 基准：14.852000（单行数值，或 {"difficulty": 14.852}）
```

```bash
# 运行单元测试
pytest
```

协议细节、常驻服务模式与注册表格式见 [使用指南 §5](CAB_VA_USAGE_GUIDE.md#5-算法标准接入协议算法兼容基准-algorithm-compatible-benchmark-protocol)。

## 目录结构

```text
cab/                # 基准核心包
├── algorithms.py   # 算法注册表：短名 -> 适配器（YAML 驱动）
├── algorithms.yaml # 注册表模板（随包发布，默认无条目）
├── parser/         # .osu 解析器与 uuzs_bench.csv 真值加载
├── mutator/        # 倍速缩放 / 高斯抖动 / 短面注入 / HO 探针
├── adapter/        # 适配器抽象：子进程协议 (cli) 与进程内调用 (in_process)
├── metrics/        # 六维指标与保序校准引擎
├── runner/         # 多档位调度、过滤与多进程执行
└── report/         # Markdown / JSON / 图表 / 控制台报告 + 领域适配画像
samples/4k/         # 4K 基准样本集（1735 张谱面 + uuzs_bench.csv 真值，随仓库发布）
site/               # GitHub Pages 在线榜单与六维诊断交互式可视化站点
scripts/            # 站点静态数据构建脚本（build_*.py）
tests/              # 单元测试
```

样本集按键型分类：叠键 `jack`、面条 `ln`、乱键 `speed`、切换 `stamina`、技巧 `tech`，另含段位目录 `course` 与未分类的新手段位单曲目录 `unsigned`（键型记为 `Unsigned`）。

## 评测产物

每次运行在输出目录（默认 `results/`）生成：

- `CAB_MULTI_TIER_SUMMARY.md`：四档位横向对比总报告（含各档位领域适配画像）；
- `CAB_BENCHMARK_REPORT.md`：全域段详细评测报告（含分键型明细与领域适配画像）；
- `cab_multi_tier_summary.json` / `cab_benchmark_result.json`：机读结果（含 `domain_profile` 字段）；
- `predictions.csv`：逐谱面预测明细（默认导出，含声明难度域三列；见 [使用指南 §6.3](CAB_VA_USAGE_GUIDE.md#63-逐谱面预测明细与声明难度域过滤)）；
- 诊断图表：雷达图、校准曲线、倒吸图谱、档位对比图。

## 致谢

本基准的部分谱面难度数据由以下玩家提供：

| 贡献者 | 提供内容 |
| :--- | :--- |
| [晓泽2718](https://osu.ppy.sh/users/24530137) | 部分数字段（number dan）**叠键**谱面的难度 |
| [未来lk](https://osu.ppy.sh/users/24038353) | 部分谱面的难度 |
| [雨洛](https://osu.ppy.sh/users/36113882) | 部分**乱键**（speed）和**技巧**（tech）谱面的难度 |
| [Tsumikiyuzu](https://osu.ppy.sh/users/15288539) | 大量 **delta** 谱面的难度 |
| [Hx032](https://osu.ppy.sh/users/11603156) | 大量 **delta** 谱面的难度 |

## 文档索引

- [在线交互式排行榜与六维诊断站（GitHub Pages）](https://inuiyumegan.github.io/consistency_and_accuracy_bench_for_vsrg_algorithm/)
- [使用指南与调试手册](./CAB_VA_USAGE_GUIDE.md)
