# 两个 VSRG 难度基准的对比分析

> 对象：**CAB-VA**（本项目）vs **VSRG-DanEstimation-Benchmark**（[LeoBlackMT](https://github.com/LeoBlackMT/VSRG-DanEstimation-Benchmark)）
> 撰写时间：2026-10-16

---

## 0. 一句话结论

两个项目**共享同一份人工标注真值**（交集内 `expected` 100% 一致），但**测量的是两个不同的东西**：

- **CAB-VA** 测「算法**靠不靠得住**」——黑盒鲁棒性，六维复合分。
- **对方** 测「算法**准不准**」——单一准确度，MAE/RMSE/Bias。

两者**互补而非竞争**。CAB-VA 可以在「准确」之上回答「稳不稳、会不会被扰动骗」。

---

## 1. 基本盘

| 维度 | CAB-VA | DanEstimation-Benchmark |
|---|---|---|
| 作者 | inuiyumegan（本项目） | LeoBlackMT |
| 定位 | 六维黑盒鲁棒性基准 | 单一准确度基准 |
| 最近更新 | 2026-10-16 | 2026-10-14 |
| 许可 | 无 LICENSE（`samples/` 除外声明） | MIT（代码/文档）+ `samples/` 除外 |
| 结果呈现 | 本地 Markdown 报告 + PNG 图表 | **在线网页** https://benchmark.leoblack.top/ |
| 样本分发 | `.osu` 直接入库（832 张，clone 约 96M） | `samples.7z` 压缩包（5.7M）+ 解压产物 gitignore |
| 真值清单 | `samples/4k/uuzs_bench.csv`（832 行） | `samples/data.csv`（756 行 / 774 有效） |
| 收录算法 | Arily / SRR / Interlude / Dan-Overlay / Mixed / Daniel / …（8 款） | Sunny / Daniel / Azusa / Roxy / Companella / Mixed / DanOverlay（7 款） |

> **注意**：对方 README 的「特别鸣谢」里明确写了 **inuiyumegan 提供了大量谱面数据**——这是两个项目同源的直接证据。

---

## 2. 数据集关系（已实测）

用 `name` 归一化（小写去空白）做集合运算：

| 项 | 数量 |
|---|---|
| 对方样本（去重） | 774 |
| 我方样本（去重） | 831 |
| **名称完全一致** | **768** |
| 仅对方有 | 6 |
| 仅我方有 | 63 |
| **交集内 `expected` 不一致** | **0** ✅ |

### 仅对方有的 6 条

```
angel dust                                     (stamina, light handstream, 16.4)
kaguyahime x1.2                                (tech, jacky tech, 14.4)
kizuato x1.3                                   (speed, staircase, 16.2)
luminous memory(super11killer) x0.9            (speed, low stream, 13.4)
strong 280                                     (stamina, dense handstream, 14.4)
vertex beta                                    (jack, mid chordjack, 15.8)
```

> 这 6 条多为「同一谱面的另一版本」——例如我方有 `Vertex Beta(spz cut)`、`Kaguyahime`，对方有它们的另一变体。属**版本选取差异**，不是覆盖缺口。

### 仅我方有的 63 条（构成）

| pattern | 数量 |
|---|---|
| speed | 46 |
| Unsigned | 12 |
| course | 4 |
| tech | 1 |

难度区间：**min −2.0 / max 13.4 / mean 7.69** —— 集中在**中低难度段**，正是对方不覆盖的区域。

> 这 63 条里 **45 条是本次新加的 FSP 练习包**（Alpha/Beta/Gamma/Delta + Regular(8-10)），另有 12 条 `Unsigned` 单曲与 4 条 course。

---

## 3. 指标体系对照

### 3.1 CAB-VA 六维

| 维度 | 缩写 | 权重 | 测什么 |
|---|---|---|---|
| 基准准确性 | ACC | 40% | 分层加权 RMSE（pattern-balanced） |
| 抗倍速倒吸 | AIN | 20% | 倍速缩放后单调性是否崩坏 |
| 抗短面虚高 | ASLN | 15% | 注入 20–100ms 短面，是否被骗高 |
| 局部连续性 | CT | 10% | 高密微步进的李普希茨断崖 |
| 计算速度 | Speed | 5% | ms/s 单位算力开销 |
| 抗抖动 | AJ | 10% | σ=8ms 高斯时序抖动下的稳定性 |

**特点**：复合分 = 六维加权。子档位（number/greek/inhuman）只保留 4 个静态维度（剔除 AIN/CT 两个动态维度并按比例重归一化）。

### 3.2 对方指标

| 指标 | 含义 |
|---|---|
| MAE | 平均绝对误差 = mean(\|Δ\|) |
| RMSE | 均方根误差 |
| Bias | 平均有符号误差（正=低估） |
| Median \|Δ\| | 中位绝对误差 |
| P90 \|Δ\| | 90 分位绝对误差 |
| Max under/overrate | 最大低估/高估 |
| Coverage | 有效行占比 |
| Trend fit % | 1 − SSres/SStot 的 R²（对 expected-got） |
| Accuracy band | Exact ≤0.2 / Close ≤0.5 / Moderate ≤1.0 / Miss >1.0 |
| Head-to-head | 两两算法逐谱对比：胜/负/平 + 一致率 + MAE gap |

### 3.3 关键差异

| 维度 | CAB-VA | 对方 |
|---|---|---|
| 是否测算力 | ✅ Speed 维（5%） | ❌ |
| 是否测扰动鲁棒性 | ✅ AIN/ASLN/CT/AJ（55%） | ❌ |
| 是否测系统偏差方向 | 间接（ACC 内含） | ✅ Bias 直接给出 |
| 是否按键型细分 | ✅ pattern 加权 + 画像 | ✅ pattern/subPattern 表格 |
| 是否分档位 | ✅ 四档（all/number/greek/inhuman） | ❌ 只有难度分桶统计 |
| 是否逐谱对比 | ⚠️ 无 | ✅ head-to-head |
| 是否交互式 | ❌ 静态报告 | ✅ 网页筛选/对比 |

---

## 4. 方法论差异

### 4.1 对方不提供 runner，只提供规范

对方仓库**不分发任何 runner 脚本**，只有一份 `docs/runner.md` 编写指南。算法作者用任意语言自行实现，只要产物符合格式即可。

**优点**：门槛低（PR 一个 CSV + 改 `index.json`），无需理解整套代码。
**代价**：正确性靠作者自律；不同 runner 的谱面匹配、倍速处理可能不一致。

CAB-VA 反过来：**提供完整工具链**（parser/mutator/adapter/metrics/runner），作者写一个 adapter 接入即可。**保证了一致性，但接入成本更高**。

### 4.2 数值化难度的「0.5 惯例陷阱」——对方文档明确警告，CAB-VA 已用校准器处理

对方 `runner.md §3.3` 有一段重要警告：

> 部分其他项目定义的数值化难度 = 本项目定义的数值化难度 + 0.5。
> **DanOverlay 的 DP 就是这一惯例的实例**，它的尺度与本仓库相差 0.5。

其分带定义（DanOverlay 口径）：

| [0,+0.2] | (+0.2,+0.4] | (+0.4,+0.6] | (+0.6,+0.8] | (+0.8,+1.0) |
|---|---|---|---|---|
| Low | Low/Mid | Mid | Mid/High | High |

对方的 Reform 口径（本项目采用）：

| (-0.5,-0.2) | [-0.2,0) | 0 | (0,0.2] | (0.2,0.5] |
|---|---|---|---|---|
| Low | Low/Mid | Mid | Mid/High | High |

**CAB-VA 的应对（已实现，非待办）**：项目通过 adapter 的 `scale_type` 声明尺度，`cab/metrics/calibration.py` 据此处理：

- `scale_type == "daniel"`（daniel − 0.5 = ND）→ 应用**显式换算公式**（`conversion_formula="daniel"`）。
- `scale_type == "non-nd"` → 走**保序校准**（PAVA 单调回归 + PCHIP 插值），把算法原始输出的难度曲线拟合映射到 ND 尺度。
- `scale_type == "nd"` → 原生 ND，直通不校准。

Dan-Overlay 在 `cab/cli.py` 注册为 `scale = "daniel"`（应用显式 `-0.5` 偏移换算）。

> **结论**：CAB-VA 对尺度差异的处理比「加减 0.5」更精细——它对非段位标尺假设算法输出与 ND 之间是**单调但非线性**的关系，用保序回归拟合。这实际上比对方的做法更稳健（对方只是警告作者自行换算，不提供机制）。
>
> 唯一需要注意的是：`non-nd` 的校准依赖样本量足够覆盖难度区间；在样本稀疏的档位（如 inhuman 档 83 张）拟合可能不稳。

### 4.3 倍速处理：两边一致，都是 1.0

对方 `§6.1`：文件名里的 `x1.35` 只是标识，**运行时不施加任何 mod**。
CAB-VA 同理（`name` 里的倍速是谱面固有难度，不额外折算）。**这一点两边一致，可以放心交叉比较。**

---

## 5. CAB-VA 可以借鉴的三件事

### 5.1 `samples.7z` 压缩分发（体积 5.7M vs 96M）

对方把 6 类谱面打进一个 5.7 MB 的 7z，解压产物 gitignore。CAB-VA 刚把 832 张 `.osu` 直接入库（clone 96M）。

| 方案 | clone 体积 | 便利性 |
|---|---|---|
| 直接入库（现状） | 96M | 开箱即用 |
| `.7z` 压缩包 | ~10M | 需一条解压命令 |

**权衡**：如果后续数据集继续膨胀，可以考虑压缩分发；目前 96M 尚可接受。

### 5.2 在线结果页

对方 `results/*.csv` + `index.json` 驱动一个静态站点（`index.html` + `assets/js/`），支持：
- 按算法/键型/难度区间筛选
- 误差分布直方图、散点、趋势图
- 两两算法 head-to-head
- 中英双语切换

CAB-VA 目前是本地 Markdown + PNG。**若要对外传播，这是一个明显更友好的形态。**

### 5.3 降低结果提交门槛

对方：**PR 一个 CSV + 改 `index.json`**，算法作者完全不碰核心代码。
CAB-VA：需要作者实现 adapter 并跑整套工具链。

**可考虑**：为外部贡献者提供一个「只提交结果 CSV」的轻量通道。

---

## 6. 对方可以借鉴 CAB-VA 的地方

- **鲁棒性维度**：对方的 MAE 只看「平均准不准」，**不区分「整体偏移」与「局部失控」**。一个算法可以有很低 MAE 却在倍速缩放时倒吸——CAB-VA 的 AIN/ASLN/CT/AJ 正是补这块。
- **分档位**：对方只按难度分桶统计，没有「数字段/字母段/非人类段」的联合档位报告。
- **域适配画像**：CAB-VA 的程序化「擅长/不擅长」判定，对方没有对应物。

---

## 7. 待办建议

| 优先级 | 事项 |
|---|---|
| 🟡 中 | 评估是否补入对方独有的 6 条样本（多数是同谱面变体，价值有限） |
| 🟡 中 | 评估向对方提交我方独有的 63 条（尤其 45 条 FSP 练习包，填补其低难度段空缺） |
| 🟡 中 | 检查 `non-nd` 保序校准在样本稀疏档位（inhuman 档 83 张）的拟合稳定性 |
| 🟢 低 | 考虑 `.7z` 压缩分发（当前 96M 尚可） |
| 🟢 低 | 考虑在线结果页（传播友好度提升明显） |

---

## 附：数据核对命令

```bash
# 对方数据集
git clone --depth 1 https://github.com/LeoBlackMT/VSRG-DanEstimation-Benchmark

# 交集核对
python3 - <<'PY'
import csv
theirs = {r['name'].strip().lower(): r for r in csv.DictReader(open('VSRG-DanEstimation-Benchmark/samples/data.csv', encoding='utf-8'))}
ours   = {r['name'].strip().lower(): r for r in csv.DictReader(open('consistency_and_accuracy_bench_for_vsrg_algorithm/samples/4k/uuzs_bench.csv', encoding='utf-8'))}
common = set(theirs) & set(ours)
print(f'交集 {len(common)}；expected 不一致 {sum(1 for n in common if theirs[n]["expected"] != ours[n]["expected"])}')
PY
```
