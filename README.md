# CAB-VA：下落式定轨音游难度算法一致性与准确性基准测试

**Consistency and Accuracy Bench for VSRG Algorithm（cab）**

**English Version**: [README_EN.md](./README_EN.md)

CAB-VA 是一套面向下落式定轨音乐游戏（VSRG，当前聚焦 osu!mania 4K）难度评级算法的标准化黑盒基准测试框架。

- **倍速倒吸 (Rate Inversion)**：加速后客观物理要求增加，算法输出反而下降；
- **分段断崖 (Cliffing)**：硬阈值切分导致细微扰动下难度断崖式跳变；
- **抖动过敏 (Jitter Sensitivity)**：数毫秒的时间偏移引起评级剧烈震荡；
- **短面虚高 (Short LN Inflation)**：49-59ms 的短面被按完整长键计量，导致膨胀。

## 缘起（作者的话）

现在 mania 谱面算法越来越多，不仅限于 MSD 和 [Interlude](https://github.com/YAVSRG/Interlude) 这种由开发者牵头制作的，或者 [SunnyXXY Rework](https://github.com/sunnyxxy/Star-Rating-Rebirth) 等其他 rework 一样多年磨一剑做出来的算法，许多更有针对性的、迭代更快的算法如 [Companella](https://github.com/leyna64/companella)、[Daniel](https://github.com/TheBagelOfMan/Daniel)、[ISOR](https://github.com/acarranzao1a-png/Dan-Overlay) 开始涌现。

训练算法的方式也不仅限于根据训练集使用线性或决策树的方式来制作“二级算法”，ppy.sb 服的服主阿日（[Arily](https://github.com/arily)）最先使用大量回放做出来了效果不错的 pp 系统，后续也有可能会有其他玩家想到这种办法，勃勃生机，万物竞发……

社区越来越迫切地需要更加权威的、来形容自己的算法有多牛逼的方式。

那么由我这个退坑透明小资历制作的 Consistency and Accuracy Bench for VSRG Algorithm（简称 CAB-VA），随便你喜欢叫什么，唐唐发布。

> **注**：不推荐学习某些 LLM，直接用决策树猛猛蹬这个 benchmark 来刷高分，容易过拟合，到时候你的算法修都修不好。
本基准的总分 (CAB-Score) 更能体现的是一个算法的综合能力，一般玩家看哪个算法ISACC更高就行了。
收录与否纯看心情，如果火了欢迎提交PR。

*后面基本都是 AI 写的了，将就着看吧。*

## 快速开始

环境要求：Python 3.10+（依赖 numpy / scipy / pandas / matplotlib / rich / PyYAML）。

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

`quick` 为分层抽样的开发模式（数十秒）；`standard` 为正式模式，ACC 使用全量 1106 张谱面，扰动测试最多使用 300 张分层样本，SP 单独使用 33 张段位探针。协议的完整说明、注册表格式与并发建议见 [使用指南 §2](CAB_VA_USAGE_GUIDE.md#2-快速上手-quick-start) 与 [§5](CAB_VA_USAGE_GUIDE.md#5-算法标准接入协议算法兼容基准-algorithm-compatible-benchmark-protocol)。

## 评测维度（ACC 主干 + 五维乘性折扣）

| 维度 | 折扣 β | 核心指标 |
| :--- | :---: | :--- |
| 基准准确性 (ACC) | **主干** | **双边际均衡 ND-RMSE**（子键型边际 × 难度分段边际，各占 50%）、MAE、Spearman ρ、同级相对离散度 WTD；含结构倒挂惩罚与**键型覆盖率折扣**（拒测的键型按权重扣分） |
| 抗倍速倒吸 (AIN) | 15% | 1.0倍速~2.0倍速逐档缩放下的单调性 |
| 抗短面虚高 (ASLN) | 15% | 49~59ms 短面注入；**等效倍速偏差**（目标 r\*≈1.0，双侧对称）+ **长押连续探针门控**（LN-blind / 暴力剥离长押归零） |
| 局部连续性 (CT) | 10% | 高密微步进采样 + 局部李普希茨断崖检测 |
| 计算速度 (SP) | 5% | 相对 **MinaCalc-0.72.3** 的同批算力比（33 张段位探针串行；锚定 Hill 曲线：**基准自身 = 90 分**，满分需零耗时、永不可达，比基准快仍可加分） |
| 抗抖动 (AJ) | 5% | **OD 自适应微观抖动**（9~11ms，判定窗内）+ **同密度局部排列变形探针门控**（惩罚排列不敏感的粗暴密度算法） |

> **总分 = ACC 主干 × 各维折扣**（乘性，非加权平均）：$\text{Total} = \text{ACC}\times\prod_i\left[1-\beta_i\left(1-\frac{s_i}{100}\right)\right]$。
> β、倒挂惩罚与子档位裁剪规则见 [使用指南 §1](CAB_VA_USAGE_GUIDE.md#1-系统概述与评测体系-overview)。

## 跨算法横评总表

下表为**标准模式（Standard）全域段**的横评成绩：**21 款算法**（其中 `osu!mania (pre-#24109)` 为 tag 2023.815.0、`osu!mania (holds-fix)` 为 LN 修正分支），均在同一份 **1106 张谱面**上评测，横向可比。即使某些算法（如 Daniel）另有官方设计域，standard 模式也不对其做任何数据集裁剪。

再次叠甲，分数仅供横向参考，**ISACC 才是真正有意义的一项**。以及，许多**项目**不只有算法这一个功能，还会集成许多有意思的功能，例如Companella的练习谱面生成器之类的，我自己（未退坑时）也在用，算法只是这些项目的其中一个部分而已。

> 数据批次、ISACC 推导、† 标记与「范围」的定义见 [使用指南 §1.9](CAB_VA_USAGE_GUIDE.md#19-榜单口径说明readme-表格的详细注记)。

维度缩写：**Accuracy** 基准准确性、**In Scope Accuracy** 范围内基准准确性、**Scope** 范围、**Anti-Inversion** 抗倍速倒吸、**Anti-Short LN** 抗短面虚高、**Continuity** 局部连续性、**Speed** 计算速度、**Anti-Jitter** 抗抖动。

| 算法 | CAB 总分 | 基准准确性<br>(ACC) | 范围内基准准确性<br>(ISACC) | 范围<br>(SCP) | 抗倍速倒吸<br>(AIN) | 抗短面虚高<br>(ASLN) | 局部连续性<br>(CT) | 计算速度<br>(SP) | 抗抖动<br>(AJ) |
| :--- | :---: | :---: | :---: | :--- | :---: | :---: | :---: | :---: | :---: |
| [xdc1](https://github.com/TheBagelOfMan/xdc1) | **76.03** | **85.27** | 94.44 | 排除 LN；ND ≥ 10.5 | **100.00** | 53.86 | **100.00** | 74.86 | 40.32 |
| [Arily](https://github.com/ppy-sb/rosu-pp) | 74.75 | 81.56 | — | — | 99.82 | 57.07 | **100.00** | 81.27 | 78.22 |
| [Star-Rating-Rebirth](https://github.com/sunnyxxy/Star-Rating-Rebirth) | 73.08 | 81.64 | — | — | **100.00** | 57.18 | **100.00** | 33.84 | **78.53** |
| [Enissay-Experimental](https://github.com/EnissayDev/osu/tree/mania-rework-experimental) | 72.49 | 75.86 | — | — | **100.00** | 94.79 | **100.00** | 70.46 | 55.11 |
| [Enissay-Test](https://github.com/EnissayDev/osu/tree/enissay-mania-sr-rework-test) | 71.86 | 76.10 | — | — | **100.00** | 95.44 | **100.00** | 68.98 | 31.51 |
| [Koishi](https://github.com/AquaStoneLZS/Koishi) † | 61.33 | 77.04 | **98.63** | 排除 LN；11 ≤ ND < 17 | 87.55 | 0.00 | 92.16 | 58.53 | 64.48 |
| [Mixed](https://github.com/LeoBlackMT/osumania_map_analyser) | 58.49 | 77.40 | 95.11 | 排除 LN；11 ≤ ND < 17 | 53.55 | 46.43 | 18.79 | 54.73 | 67.01 |
| [ISOR](https://github.com/acarranzao1a-png/Dan-Overlay) | 57.08 | 69.69 | 98.60 | 排除 LN；10.5 ≤ ND ≤ 16.5 | 90.54 | 38.19 | 60.68 | 46.64 | 58.70 |
| [osu-star-web (Treestar)](https://github.com/sky2002/osu-star-web) | 56.41 | 73.24 | — | — | 72.85 | 21.94 | 81.63 | 19.48 | 30.61 |
| [Daniel](https://github.com/TheBagelOfMan/Daniel) | 55.28 | 67.51 | 91.43 | 排除 LN；ND ≥ 10.5 | **100.00** | 0.00 | **100.00** | 52.33 | 73.89 |
| [MinaCalc-0.70.0](https://github.com/etternagame/etterna) | 47.54 | 57.74 | 76.97 | 排除 LN、jack | 97.47 | 0.00 | 98.70 | 86.90 | 60.02 |
| [MinaCalc-0.68.0](https://github.com/etternagame/etterna) | 46.86 | 60.15 | 83.68 | 排除 LN、jack | 86.87 | 0.00 | 72.64 | **91.30** | 30.69 |
| [osu!mania (holds-fix)](https://github.com/molneya/osu/tree/holds-fix) | 44.86 | 52.21 | — | — | **100.00** | 41.43 | **100.00** | 73.49 | 9.36 |
| [YAVSRG-Interlude](https://github.com/YAVSRG/Interlude) | 43.65 | 53.55 | — | — | **100.00** | 0.00 | **100.00** | 87.21 | 30.50 |
| [MinaCalc-0.72.3](https://github.com/etternagame/etterna) | 42.22 | 53.61 | 78.67 | 排除 LN、jack | 73.92 | 0.00 | 98.40 | 89.99 | 41.17 |
| [osu!lazer (Official)](https://github.com/ppy/osu) | 41.98 | 49.36 | — | — | **100.00** | 33.97 | **100.00** | 75.11 | 11.56 |
| [Companella](https://github.com/leyna64/companella) | 41.54 | 57.18 | 88.26 | 排除 LN；2 < ND < 15 | 27.00 | 52.47 | 7.79 | 69.05 | 65.66 |
| [MinaCalc-0.74.0](https://github.com/etternagame/etterna) | 39.20 | 50.93 | 80.09 | 排除 LN、jack | 58.75 | 0.00 | 90.86 | 90.19 | 57.79 |
| [osu!mania (pre-#24109)](https://github.com/ppy/osu) | 36.95 | 44.59 | — | — | **100.00** | 19.71 | **100.00** | 73.57 | 9.68 |
| [Quaver](https://github.com/Quaver/Quaver) | 30.33 | 33.80 | — | — | 66.30 | **96.06** | 76.36 | 84.67 | 62.47 |
| [MinaCalc-0.75.0](https://github.com/etternagame/etterna) | 29.55 | 38.14 | 80.45 | 排除 LN、jack | 60.45 | 0.00 | 95.06 | 89.91 | 57.46 |

> **†** = 该模型直接拒绝 LN 谱面；其 ACC 已按**键型覆盖率**折算扣分（见 [§1.10.4](CAB_VA_USAGE_GUIDE.md#1104-键型覆盖率折扣2026-12-04)），故与其他行**同口径可比**。† 仅标示存在拒测行为。`pre-#24109` 取自 tag `2023.815.0`、`holds-fix` 为 LN 修正分支。详见 [§1.9.2](CAB_VA_USAGE_GUIDE.md#192-拒绝-ln-的算法-标记)。


### 原始指标（未百分制）

> 六个维度未经百分制换算的原始值，**不参与评分**，仅供查证；↓ 越小越好、↑ 越大越好。各列定义见 [§1.9.4](CAB_VA_USAGE_GUIDE.md#194-原始指标表的各列)。

| 算法 | ND-RMSE ↓ | MAE ↓ | Spearman ρ ↑ | 倒吸指数 ↓ | ITR %（诊断） | 短面 RMSE ↓ | 粗糙度 ↓ | 速度 ms/s ↓ | 抖动 RMSE ↓ |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| 算法 | ND-RMSE ↓ | MAE ↓ | Spearman ρ ↑ | 倒吸指数 ↓ | ITR %（诊断） | 短面 RMSE ↓ | 粗糙度 ↓ | 速度 ms/s ↓ | 抖动 RMSE ↓ |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| xdc1 | 0.5914 | 0.427 | 0.987 | 0.00 | 1.6 | 0.109 | 0.052 | 0.1014 | 1.312 |
| Arily | 0.7228 | 0.464 | 0.986 | 0.00 | 9.8 | 0.511 | 0.059 | 0.0741 | 0.164 |
| Star-Rating-Rebirth | 0.7183 | 0.460 | 0.986 | 0.00 | 10.2 | 0.522 | 0.058 | 1.9858 | 0.165 |
| Enissay-Experimental | 0.7711 | 0.587 | 0.974 | 0.00 | 0.2 | 0.012 | 0.019 | 0.1380 | 0.466 |
| Enissay-Test | 0.7658 | 0.594 | 0.972 | 0.00 | 1.2 | 0.111 | 0.109 | 0.1495 | 0.678 |
| Koishi | 0.4772 | 0.284 | 0.996 | 0.02 | 0.0 | 0.000 | 0.144 | 0.3372 | 0.736 |
| Mixed | 0.8438 | 0.483 | 0.984 | 0.10 | 8.4 | 0.968 | 0.748 | 0.4959 | 0.829 |
| ISOR | 0.9039 | 0.520 | 0.967 | 0.14 | 1.4 | 0.663 | 0.397 | 0.8420 | 0.888 |
| osu-star-web (Treestar) | 0.7995 | 0.633 | 0.971 | 0.03 | 28.2 | 1.187 | 0.316 | 4.1988 | 0.669 |
| Daniel | 1.0282 | 0.670 | 0.963 | 0.00 | 0.0 | 0.000 | 0.069 | 0.6082 | 0.474 |
| MinaCalc-0.70.0 | 1.2333 | 0.831 | 0.943 | 0.01 | 0.0 | 0.000 | 0.110 | 0.0304 | 2.931 |
| MinaCalc-0.68.0 | 1.1263 | 0.770 | 0.949 | 0.03 | 0.0 | 0.000 | 0.158 | 0.0147 | 2.738 |
| osu!mania (holds-fix) | 1.2982 | 1.048 | 0.923 | 0.00 | 9.9 | 0.978 | 0.019 | 0.1059 | 0.052 |
| YAVSRG-Interlude | 1.1939 | 0.910 | 0.940 | 0.00 | 0.0 | 0.000 | 0.041 | 0.0365 | 0.089 |
| MinaCalc-0.72.3 | 1.2341 | 0.902 | 0.935 | 0.03 | 0.0 | 0.000 | 0.227 | 0.0225 | 2.604 |
| osu!lazer (Official) | 1.3439 | 1.071 | 0.918 | 0.00 | 12.3 | 1.141 | 0.019 | 0.0935 | 0.051 |
| Companella | 1.8541 | 1.151 | 0.958 | 0.14 | 7.7 | 0.881 | 0.917 | 0.1897 | 0.682 |
| MinaCalc-0.74.0 | 1.3155 | 0.975 | 0.923 | 0.05 | 0.0 | 0.000 | 0.221 | 0.0188 | 2.583 |
| osu!mania (pre-#24109) | 1.5429 | 1.172 | 0.908 | 0.00 | 17.0 | 1.312 | 0.019 | 0.1137 | 0.053 |
| Quaver | 2.0152 | 1.468 | 0.870 | 0.06 | 0.0 | 0.029 | 0.349 | 0.0375 | 0.898 |
| MinaCalc-0.75.0 | 1.5553 | 1.206 | 0.891 | 0.04 | 0.0 | 0.000 | 0.220 | 0.0198 | 2.471 |

### 参评算法来源与作者

| 算法 | 作者 / 维护团队 | 开源仓库与链接 |
| :--- | :--- | :--- |
| **xdc1** | [TheBagelOfMan](https://github.com/TheBagelOfMan) | [TheBagelOfMan/xdc1](https://github.com/TheBagelOfMan/xdc1) |
| **Arily** | [arily（阿日）](https://github.com/arily) | [ppy-sb/rosu-pp](https://github.com/ppy-sb/rosu-pp) |
| **Star-Rating-Rebirth** | [[Crz]sunnyxxy](https://github.com/sunnyxxy)（Rust 移植：[兔肉](https://github.com/TrueRou)） | [sunnyxxy/Star-Rating-Rebirth](https://github.com/sunnyxxy/Star-Rating-Rebirth) |
| **Enissay-Experimental** | [Enissay](https://github.com/EnissayDev)（`mania-rework-experimental` 分支） | [EnissayDev/osu](https://github.com/EnissayDev/osu/tree/mania-rework-experimental) |
| **Enissay-Test** | [Enissay](https://github.com/EnissayDev)（`enissay-mania-sr-rework-test` 分支） | [EnissayDev/osu](https://github.com/EnissayDev/osu/tree/enissay-mania-sr-rework-test) |
| **Koishi** | [AquaStoneLZS](https://github.com/AquaStoneLZS)（前身 AquaCrest） | [AquaStoneLZS/Koishi](https://github.com/AquaStoneLZS/Koishi) |
| **Mixed** | [Leo_Black (LeoBlackMT)](https://github.com/LeoBlackMT) | [LeoBlackMT/osumania_map_analyser](https://github.com/LeoBlackMT/osumania_map_analyser) |
| **ISOR** | [acarranzao1a-png](https://github.com/acarranzao1a-png) | [acarranzao1a-png/Dan-Overlay](https://github.com/acarranzao1a-png/Dan-Overlay) |
| **osu-star-web (Treestar)** | [sky2002](https://github.com/sky2002) | [sky2002/osu-star-web](https://github.com/sky2002/osu-star-web) |
| **Daniel** | [TheBagelOfMan](https://github.com/TheBagelOfMan) | [TheBagelOfMan/Daniel](https://github.com/TheBagelOfMan/Daniel) |
| **MinaCalc-0.70.0** | [etternagame](https://github.com/etternagame) | [etternagame/etterna](https://github.com/etternagame/etterna) |
| **MinaCalc-0.68.0** | [etternagame](https://github.com/etternagame) | [etternagame/etterna](https://github.com/etternagame/etterna) |
| **osu!mania (holds-fix)** | [molneya](https://github.com/molneya)（LN 修正分支） | [molneya/osu](https://github.com/molneya/osu/tree/holds-fix) |
| **YAVSRG-Interlude** | [YAVSRG 团队 / kbackend](https://github.com/YAVSRG) | [YAVSRG/Interlude](https://github.com/YAVSRG/Interlude) |
| **MinaCalc-0.72.3** | [etternagame](https://github.com/etternagame) | [etternagame/etterna](https://github.com/etternagame/etterna) |
| **osu!lazer (Official)** | [ppy / osu! 团队](https://github.com/ppy) | [ppy/osu](https://github.com/ppy/osu) |
| **Companella** | [Leyna (leyna64)](https://github.com/leyna64) | [leyna64/companella](https://github.com/leyna64/companella) |
| **MinaCalc-0.74.0** | [etternagame](https://github.com/etternagame) | [etternagame/etterna](https://github.com/etternagame/etterna) |
| **osu!mania (pre-#24109)** | [ppy / osu! 团队](https://github.com/ppy)（tag 2023.815.0） | [ppy/osu](https://github.com/ppy/osu) |
| **Quaver** | [Quaver 开发组](https://github.com/Quaver)（Keys 难度处理器 v0.0.5） | [Quaver/Quaver.API](https://github.com/Quaver/Quaver.API) |
| **MinaCalc-0.75.0** | [etternagame](https://github.com/etternagame) | [etternagame/etterna](https://github.com/etternagame/etterna) |

### 各算法擅长领域

各算法在**全域段**下的键型强项与弱项如下（判定规则见「领域适配画像」；比值 = 该键型 RMSE / 各键型 RMSE 中位数，越小越擅长；`—` 表示样本不足或未判定）：

| 算法 | 擅长 | 达标 | 不擅长 |
| :--- | :--- | :--- | :--- |
| xdc1 | 叠键 jack (0.79x)、切换 stamina (0.75x)、技巧 tech (0.77x) | 乱键 speed (1.00x) | 面条 ln (2.37x)、段位 course (1.62x) |
| Arily | 乱键 speed (0.74x)、切换 stamina (0.72x) | 叠键 jack (1.16x)、段位 course (1.00x) | 技巧 tech (1.32x)、面条 ln (1.40x) |
| Star-Rating-Rebirth | 乱键 speed (0.75x)、切换 stamina (0.75x) | 叠键 jack (1.17x)、段位 course (1.00x) | 技巧 tech (1.35x)、面条 ln (1.36x) |
| Enissay-Experimental | 切换 stamina (0.75x) | 叠键 jack (1.05x)、乱键 speed (1.06x)、技巧 tech (1.00x)、段位 course (0.92x) | 面条 ln (1.82x) |
| Enissay-Test | — | 乱键 speed (0.90x)、切换 stamina (1.12x)、技巧 tech (1.00x)、段位 course (0.87x) | 叠键 jack (1.59x)、面条 ln (1.59x) |
| Koishi | 切换 stamina (0.64x) | 叠键 jack (0.92x)、乱键 speed (0.98x)、技巧 tech (1.02x)、段位 course (1.18x) | — |
| Mixed | 叠键 jack (0.73x)、切换 stamina (0.47x) | 乱键 speed (0.84x)、技巧 tech (1.00x) | 面条 ln (1.83x)、段位 course (1.28x) |
| ISOR | 叠键 jack (0.70x) | 乱键 speed (1.00x)、切换 stamina (0.91x)、技巧 tech (0.81x) | 面条 ln (7.87x)、段位 course (3.05x) |
| osu-star-web (Treestar) | 乱键 speed (0.77x)、切换 stamina (0.67x) | 叠键 jack (1.19x)、技巧 tech (0.91x)、段位 course (1.00x) | 面条 ln (1.53x) |
| Daniel | 叠键 jack (0.73x)、技巧 tech (0.65x) | 乱键 speed (0.80x)、切换 stamina (1.00x) | 面条 ln (4.14x)、段位 course (1.48x) |
| MinaCalc-0.70.0 | — | 叠键 jack (0.83x)、乱键 speed (0.85x)、技巧 tech (0.85x) | 切换 stamina (1.29x)、面条 ln (3.90x)、段位 course (1.25x) |
| MinaCalc-0.68.0 | — | 叠键 jack (1.00x)、乱键 speed (0.91x)、切换 stamina (0.99x)、技巧 tech (1.12x) | 面条 ln (4.51x)、段位 course (1.52x) |
| osu!mania (holds-fix) | 叠键 jack (0.68x)、切换 stamina (0.69x) | 乱键 speed (1.00x)、技巧 tech (1.11x)、面条 ln (1.15x) | 段位 course (1.21x) |
| YAVSRG-Interlude | 叠键 jack (0.79x) | 乱键 speed (0.93x)、切换 stamina (1.00x)、技巧 tech (1.13x) | 面条 ln (4.01x)、段位 course (1.55x) |
| MinaCalc-0.72.3 | — | 叠键 jack (1.00x)、乱键 speed (0.91x)、切换 stamina (1.17x)、技巧 tech (0.94x) | 面条 ln (3.75x)、段位 course (1.35x) |
| osu!lazer (Official) | 叠键 jack (0.65x)、切换 stamina (0.67x) | 乱键 speed (1.00x)、技巧 tech (1.11x) | 面条 ln (1.21x)、段位 course (1.29x) |
| Companella | 切换 stamina (0.56x) | 叠键 jack (1.08x)、乱键 speed (0.82x)、技巧 tech (1.02x)、面条 ln (1.00x)、段位 course (1.00x) | — |
| MinaCalc-0.74.0 | 乱键 speed (0.74x)、技巧 tech (0.73x) | 叠键 jack (1.12x)、切换 stamina (1.00x)、段位 course (1.07x) | 面条 ln (3.00x) |
| osu!mania (pre-#24109) | 叠键 jack (0.59x)、切换 stamina (0.59x) | 乱键 speed (1.00x)、技巧 tech (1.07x) | 面条 ln (1.86x)、段位 course (1.59x) |
| Quaver | 技巧 tech (0.66x) | 切换 stamina (0.89x)、段位 course (1.00x) | 叠键 jack (1.65x)、乱键 speed (1.30x)、面条 ln (2.31x) |
| MinaCalc-0.75.0 | — | 乱键 speed (0.85x)、切换 stamina (1.00x)、技巧 tech (0.81x)、段位 course (1.00x) | 叠键 jack (1.21x)、面条 ln (2.46x) |

> **共性观察**：21 个算法中 20 个最弱项是面条（ln）；段位（course）有 11 个不达标；技巧（tech）全员达标。

### 领域适配画像

准确性维度始终基于**全量数据集**计算，不因任何过滤而缩水。为让报告仍能说清「算法擅长什么、不擅长什么」：

| `比值 = 该键型 RMSE / 各键型 RMSE 中位数` | 判定 |
| :---: | :---: |
| ≤ 0.80 | **擅长** |
| 0.80 ~ 1.20 | **达标** |
| > 1.20 | **不擅长** |
| 样本数 < 20 | 样本不足（不判定） |

画像输出到 Markdown 报告的「分键型准确性明细」表（含样本数、相对基线比值、领域判定）与 JSON 的 `domain_profile` 字段。

### 难度档位划分（四档切片）

| 档位 | 难度区间 | 评测维度 |
| :--- | :---: | :--- |
| 全域段 (All Range) | ≥ -2.5 | 六维全量 |
| 数字段 (Number Dan) | [-2.5, 10.5) | 静态三维 (ACC / ASLN / AJ) |
| 字母段 (Greek Dan) | [10.5, 15.5] | 静态三维 |
| 非人类段 (Inhuman Dan) | > 15.5 | 静态三维 |

### 跨标尺校准

**ND** 是 **Numeric Difficulty**（数字化的希腊段位标尺）的缩写，即把 Alpha (11.0)、Beta (12.0) 至 Theta (18.0) 等希腊字母段位以数值形式表达的连续难度标尺，也是本基准的默认真值标尺。

非 ND 标尺算法（如星数评价 SR、MSD）通过**群组质心锚定 + 带权保序回归（PAVA）**映射至 ND 空间，统一计算校准 RMSE，并忠实记录宏观层级倒挂违规。

### ACC：双边际均衡（子键型 50% + 难度分段 50%）

ACC 维度的 RMSE 子分由**两个边际**各占一半合成：

| 边际 | 回答的问题 | 分桶方式 |
| :--- | :--- | :--- |
| **子键型边际** | 能否区分 `high chordjack` 与 `anchor chordjack` | 键型固定权重 × 键型内 3:1（原口径） |
| **难度分段边际** | 能否把 13.x 的谱算成 13.x | 按 1.0 宽 ND 分段（自 −2.5 起），样本数加权 |

$$\text{RMSE}_{scored} = 0.5 \times \text{RMSE}_{subpattern} + 0.5 \times \text{RMSE}_{segment}$$

**为什么各半**：两个边际是同一误差分布的两个投影，但**不是独立证据**，所以混合而非相加；也没有先验说明哪一侧更重要。两者量级一致（实测比值 0.89–1.18），无需额外归一化。

子键型边际的内部规则（键型权重 × 键型内 3:1）、以及为什么不用全局 RMSE 的完整推导，见 [使用指南 §1.10](CAB_VA_USAGE_GUIDE.md#110-acc-双边际均衡的完整推导)。

## 黑盒接入

基准只做两件事：把 `.osu` 谱面的路径交给算法，从标准输出读回一个数值。任何语言编写的算法只要遵守这条约定即可接入，无需改动基准本体：

```text
基准 → 算法：/path/to/beatmap.osu（命令行参数）
算法 → 基准：14.852000（单行数值，或 {"difficulty": 14.852}）
```

```bash
# 直接指定命令
./cab_run.sh run --cmd "python3 my_algo.py {input}" --mode quick

# 或写进算法注册表，之后按名字调用
./cab_run.sh run --algorithm myalgo --mode standard
```

协议细节、常驻服务模式与注册表格式见 [使用指南 §5](CAB_VA_USAGE_GUIDE.md#5-算法标准接入协议算法兼容基准-algorithm-compatible-benchmark-protocol)。

```bash
# 运行单元测试
pytest
```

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
samples/4k/         # 4K 基准样本集（1106 张谱面 + uuzs_bench.csv 真值，随仓库发布）
tests/              # 单元测试
```

样本集按键型分类：叠键 `jack`、面条 `ln`、乱键 `speed`、切换 `stamina`、技巧 `tech`，另含段位目录 `course` 与未分类的新手段位单曲目录 `unsigned`（键型记为 `Unsigned`）。

## 评测产物

每次运行在输出目录（默认 `results/`）生成：

- `CAB_MULTI_TIER_SUMMARY.md`：四档位横向对比总报告（含各档位领域适配画像）；
- `CAB_BENCHMARK_REPORT.md`：全域段详细评测报告（含分键型明细与领域适配画像）；
- `cab_multi_tier_summary.json` / `cab_benchmark_result.json`：机读结果（含 `domain_profile` 字段）；
- `predictions.csv`：逐谱面预测明细（默认导出，含声明难度域三列；见使用指南 §6.3）；
- 诊断图表：雷达图、校准曲线、倒吸图谱、档位对比图。

## 致谢

本基准的部分谱面难度数据由以下玩家提供：

| 贡献者 | 提供内容 |
| :--- | :--- |
| [晓泽2718](https://osu.ppy.sh/users/24530137) | 部分数字段（number dan）**叠键**谱面的难度 |
| [未来lk](https://osu.ppy.sh/users/24038353) | 部分谱面的难度 |
| [雨洛](https://osu.ppy.sh/users/36113882) | 部分**乱键**（speed）和**技巧**（tech）谱面的难度 |

## 文档索引

- [使用指南与调试手册](./CAB_VA_USAGE_GUIDE.md)
