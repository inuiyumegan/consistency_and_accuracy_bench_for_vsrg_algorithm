# CAB-VA: 下落式定轨音游难度算法一致性与准确性基准使用指南
**Consistency and Accuracy Bench for VSRG Algorithm (CAB-VA) User & Debugging Guide**

**English Version**: [CAB_VA_USAGE_GUIDE_EN.md](./CAB_VA_USAGE_GUIDE_EN.md)

---

## 1. 系统概述与评测体系 (Overview)

CAB-VA 是针对下落式定轨音游（VSRG，如 osu!mania、Malody、BMS、Etterna）难度算法构建的工业级多维量化基准测试框架。基准涵盖六大核心维度（单项满分均为 100 分，总分 100 分）：

1. **维度一：基准准确性与对齐误差 (Ground-Truth Accuracy & Calibration, 分数主干)**
   - 检验算法在基准谱面库中的打分准确性，计算校准后的 ND 均方根误差（ND-RMSE）、全局平均绝对误差（MAE）、难度分段封顶加权斯皮尔曼拓扑秩相关系数（Weighted Spearman $\rho$）、以及同级相对离散度（WTD）。
   - **RMSE 与 $\rho$ 口径**：准确性维度的 RMSE 子分由**两个边际各半合成**——子键型边际（键型权重固定：jack/speed/stamina/tech 各 0.20、ln 0.15、course/unsigned 各 0.05；键型内部按 `pattern-subpattern` 双名拆分子键型，已分类各计 3、`Unsigned` 计 1）与难度分段边际（自 −2.5 起按 **1.0 宽 ND 分段**，每桶采用封顶权重 $w_b = \min(n_b, 20)$）；同时 **Spearman $\rho$** 也采用同一套 1.0 宽 ND 封顶桶权（桶内单谱权重 $w_b / n_b$）计算加权秩相关。详见 §1.10。
   - **样本规则**：默认包含段位（`/samples/4k/course`）及各类单张谱面。
2. **维度二：抗倍速倒吸一致性 (Anti-Rate-Inversion / Monotonicity, 折扣 β 15%)**
   - 在 1.0×～2.0× 时钟倍速上采样（十进制阶梯 + 疑似区间自适应细分），检验算法输出难度的**严格非递减性**。
   - 两个原始量：**倒吸频率 IF**（真正倒吸的倍速步占比，按 rate-span 加权，以免自适应细分把某一段反复过采样、虚增频率）与**倒吸深度 IDA**（相对回撤包络 $M(r)-D(r)$ 对倍速的归一化梯形积分，与网格步长无关）。
   - **评分曲线为有理衰减**：
     $$k = 25\,\text{IF} + 120\,\text{IDA}, \qquad S_{\text{AIN}} = \frac{100}{1 + 0.5k} \in [1, 100]$$
     该曲线严格单调（不改变排序），尾部比指数形式平缓：最弱的算法仍落在约 21 分，读数区间保持可分辨。
   - **抗噪**：1 ms 整数时间戳量化会让不足 1% 的微步翻转符号，因此设相对／绝对双重 deadband，并要求该步的落差超过两端量化噪声之和才计为真倒吸；同时只统计 $r \ge 1.0$ 的**加速域**——否则「降速变简单」会被误判成倒吸。
   - **样本规则**：**严格排除 `/samples/4k/course` 与 `/samples/4k/ln`**，仅针对纯米键单曲进行物理时钟变换。
3. **维度三：抗短面放手虚高鲁棒性 (Anti-Short LN Release Artifact, 折扣 β 15%)**
   - 将常规单点（Rice Note）按比例转换为 **49.25–58.75 ms** 的短面（Release LN）。该区间由 OD 8.5 的一级判定窗 $[-15, +23]$ ms 按 25% 推导：$55 - 23 \times 0.25 = 49.25$、$55 + 15 \times 0.25 = 58.75$，语义是「玩家按压峰值 55 ms ± 判定窗的四分之一」。
   - **理想答案是「难度不变」**：面在判定上算两次 note 准度（head + tail），且尾判定比 tap 更宽；49–59 ms 的短面完全不需要改变按压习惯，等于白送 acc。因此短面化对人类是**净收益**，谱面理应不升反降，任何读数上升都是方向性错误。
   - **等效倍速偏差评分**：把注入后的读数反查成等效倍速 $r^*$（$r^* = 1.0$ 表示注入前后读数一致），对偏离做双侧对称惩罚：
     $$\text{ASLN}_{\text{band}} = \frac{100}{1+\left(\frac{r^*-1.0}{0.10}\right)^{2}}$$
     旧版基于「相对膨胀百分比 ITR、目标 7%」的双侧带已退役，仅在读取历史产物时作为回退路径保留。
   - **长条感知连续门控 (Continuous Hold-Off Capability Gate)**：
     仅靠 $r^*$ 会奖励「暴力剥离长条」的算法——剥掉之后读数确实不动，看上去像稳健，实则是 LN 盲视。为此引入基于 10 张纯长条（Full LN）测试谱面转米谱的难度落差 $\Delta_{\text{HO}}$ 的连续门控：
     $$S_{\text{ASLN}} = \text{ASLN}_{\text{band}} \times G_{\text{LN}}(\Delta_{\text{HO}}), \quad G_{\text{LN}} = \frac{r^{2.5}}{1 + r^{2.5}}, \quad r = \frac{\Delta_{\text{HO}}}{5.0\%}$$
     - 若算法对长条完全失明或暴力剥离（$\Delta_{\text{HO}} = 0.00\%$，如 Daniel、MinaCalc、Interlude），门控严格为 $0.0$，其实际得分直接**归零（0.00 分，Grade: F / LN-Blind）**；
     - 若用户显式排除了 `ln` 谱面文件夹，则无读数，同样判 0.0 分。
   - **样本规则**：**严格排除 `/samples/4k/course` 与 `/samples/4k/ln`**。
4. **维度四：局部连续性与断崖检测 (Local Continuity & Cliffing, 折扣 β 10%)**
   - 计算倍速变化曲线的经验局部李普希茨常数（Lipschitz Continuity），检测并惩罚由阶梯硬切分引发的断崖跳变。
   - **样本规则**：**严格排除 `/samples/4k/course` 与 `/samples/4k/ln`**。
5. **维度五：算法计算速度与算力开销 (Computation Speed, 折扣 β 5%)**
   - 评估算法计算单位为 $\text{ms/s}$（计算毫秒数 / 谱面音乐秒数）。**绝对值不可跨机器比较**，因此每次评测都会在同一批探针上紧接着再跑一遍 MinaCalc 作为基线，用比值 $\rho = v_{\text{algo}} / v_{\text{MinaCalc}}$ 打分：
     $$\text{SP} = \frac{100}{1 + k \cdot \rho^{0.65}}, \qquad k = \frac{100}{90} - 1$$
     锚点：与同批 MinaCalc 同速（$\rho = 1$）为 **90 分**，慢 100 倍（$\rho = 100$）约 **31.09 分**；100 分是「瞬间完成」的渐近线、永不可达。由于打分基于相对倍数，换机器不会改变算法之间的排序。
   - **样本规则**：34 张段位，**串行单 worker** 探测取中位数（JSON 的 `median_speed_ms_per_s`）；不含短谱，也不受 `--workers` 并发度影响。
6. **维度六：抗微观时钟抖动鲁棒性 (Anti-Jitter Perturbation, 折扣 β 5%)**
   - **OD 自适应微观时序抖动**：将抖动范围绑定到谱面的 OD 判定窗（$W_{300}(\text{OD}) = 64.0 - 3.0 \times \text{OD}$ ms），单键时间扰动上限设为 $\text{max\_ms} = 0.25 \times W_{300}(\text{OD})$（OD7~10 对应 $9.1\sim 10.8\text{ ms}$），$\sigma = 0.55\times\text{max\_ms}$，并在相邻单键中点建立对称防碰撞界限。微抖动严格落在玩家一级/二级 300 判定窗内，主观手感完全不变，优秀的算法在此项应保持读数不变（$r^* \approx 1$）。
   - **理想读数是「难度不变」**：约 10 ms 的扰动落在 300 判定窗内，主观手感不变，所以等效倍速 $r^*$ 应当等于 1.0。旧版按 MAPE 惩罚「变化幅度」，方向错了也照给分，已退役（仅历史产物回退用）。
   - **方向感知评分**：上升（$r^* > 1$，认为抖动让谱变难）容忍 5%，下降（$r^* < 1$，认为抖动让谱变简单）只容忍 1.2%——后者与物理直觉相反，罚得更重：
     $$\text{AJ}_{\text{base}} = f + \frac{100-f}{1+\left(\frac{r^*-1.0}{\tau}\right)^{2}}, \qquad \tau = \begin{cases} 5\% & r^* \ge 1 \\ 1.2\% & r^* < 1 \end{cases}, \quad f = \begin{cases} 10 & r^* \ge 1 \\ 10\,e^{(r^*-1)/0.15} & r^* < 1 \end{cases}$$
     即「可读性地板」只在上升侧保留；下降侧地板随跌幅收缩（$r^*=0.9$ 时约 5 分、$r^*=0.7$ 时约 1.4 分），因为「抖动让谱面易读了 30%」不是校准偏差，而是方向反转。
     再乘方向门控 $\left(0.25 + 0.75h\right)$，其中 $h$ 为「变难占比」（hardening share）——「一半变难、一半变简单」的均值为 0 但并非一致响应，门控保证它拿不到满分（下限保留 25%）。
   - **$r^*$ 的采样边界**：等效倍速由已采样的 $D(r)$ 曲线反查（$r \in [1.0, 2.0]$，另有 $0.9$ 一个粗锚点）。若读数落在曲线两端之外，按 $0.8 \to 0.7$（低端）或 $3.0 \to 4.0$（高端）逐级补测后重新插值，仍越界则夹到阶梯端点——**不再把该谱从 $r^*$ 中位数里剔除**。逐谱 $r^*$（**含补测得到的值**）写在 `metric_inputs.csv` 的 `rstar_jitter` / `rstar_sln` 列，可直接核对。
   - **同密度局部排列变形探针门控 (Intra-Window Arrangement Sensitivity Probe & Gate)**：
     部分算法以 400ms 滑动窗内的最高音符密度衡量难度，窗内音符的时序排列不参与计算（如 osu!lazer 与旧版 osu!mania）。这类算法在单纯的时序微抖动下读数几乎不变，只测抖动会得到偏高的分数。
     为此引入 Probe A：在 $100\%$ 保持 400ms 窗口总音符数与轨道分配不变的前提下，拉近相邻单键形成局部 400+ BPM 瞬时突发。
     根据难度变化灵敏度 $\Delta_{\text{arrange}}$ 施加连续 Hill 门控：
     $$S_{\text{AJ}} = \text{AJ}_{\text{base}} \times G_{\text{arrange}}(\Delta_{\text{arrange}}), \quad G_{\text{arrange}} = \frac{r^{2.5}}{1 + r^{2.5}}, \quad r = \frac{\Delta_{\text{arrange}}}{3.5\%}$$
     对排列失敏的算法（如 osu! 官方算法，$\Delta_{\text{arrange}} \approx 2.1\%$），该门控使最终得分落在约 20 分。
   - **样本规则**：**严格排除 `/samples/4k/course` 与 `/samples/4k/ln`**。

**总分合成规则：ACC 主干 × 各维乘性折扣**

$$\text{Total} = \text{ACC}\times\prod_i\left[1-\beta_i\left(1-\frac{s_i}{100}\right)\right]$$

- **β 不是权重**：它的含义是「该维得 0 分时，总分被扣掉的比例」。满分时为 1.0（**不打折，也不加分**）；因此像局部连续性这种 10 个算法里 6 个都拿满分的维度，不再给所有人凭空加固定分。
- **非补偿性**：强项无法买回弱项。旧加权和下，某算法可以「ACC 排第 8、总分排第 3」；乘法下 ACC 是主干，短板只能扣分。
- **全域段 β**：AIN **15%** = ASLN **15%** > CT **10%** > Speed **5%** = AJ **5%**（内部由 `BETA_BASE` 0.30/0.30/0.20/0.10/0.10 乘 `BETA_SCALE = 0.5` 得到）。
- **子档位**：动态倍速维度（AIN / CT）与计算速度（SP）不参与子档位评定（AIN/CT 因倍速加速必然跨越静态难度边界；SP 为全局指标，仅在全域探针上测量一次），其折扣**直接不参与乘积**，无需重新归一化——这是乘法形式相对旧权重体系的结构性简化。

---
---

### 1.9 榜单口径说明（README 表格的详细注记）

README 的表格只保留链接，具体口径集中在这一节。

#### 1.9.1 数据批次

榜单全部数字（含 ISACC）取自**同一批次**的标准测评。当前批次为 **1735 张谱面**，**43 个算法/版本**由 standard 模式全量跑出；ISACC 由维护者的离线脚本（位于私有 `selfcheck` 子模块）从各家的 `predictions.csv` 重新推导——在声明范围内**独立重拟合校准锚点**，并**用这些域内锚点重算结构倒挂惩罚**（不复用全域罚分：声明一旦剔除造成下沉的谱面，域内锚点通常已接近单调，复用会重复计罚）。

「排除 LN」指排除 LN **内容**，即 `pattern = ln` 与 `ln 段位`（`pattern = course` / `subPattern = ln course`）一并排除。

#### 1.9.2 拒绝 LN 的算法（† 标记）

名称后带 † 的模型会**直接拒绝 LN 谱面**（抛异常而非返回数值），其 ACC 是在更少的谱面上计算的。

**2026-12-04 起，这种「少算」不再免费**：ACC 会乘以键型覆盖率（见 [§1.10.4](#1104-键型覆盖率折扣2026-12-04)），拒测的键型按其权重扣分。因此 † 行与常规行的分数现在**已按同一口径折算**，可以直接横向比较；† 保留为「该算法有拒测行为」的事实标注，不再是「不可比」的警告。

**「声明排除 LN」与「拒绝 LN」是两回事**：

| 类型 | 行为 | 例子 |
| :--- | :--- | :--- |
| 声明范围 | 能算出全部谱面，只是 ISACC 只在范围内统计 | Daniel、Companella、ISOR、MinaCalc、Mixed、xdc1 |
| 硬拒绝 | 遇到 LN 直接抛异常，**不返回数值** | Koishi、Lunacy、MMA Azusa/Roxy（遇 LN 抛 `UnsupportedLN`，1735 张中只评了 1606 张） |

#### 1.9.3 「范围」与「范围内基准准确性」(ISACC)

范围有两种来源：运行时 `--declare-scope` 显式声明，或算法自身实现中给出的作用域。

当前各算法的声明：

| 算法 | 排除的内容 | 数值区间 |
| :--- | :--- | :--- |
| Mixed | LN | 11 ≤ ND < 17 |
| Daniel、xdc1 | LN | ND ≥ 10.5 |
| Companella | LN | 2 < ND < 15 |
| ISOR | LN | 10.5 ≤ ND ≤ 16.5 |
| Koishi | LN | 11 ≤ ND < 17 |
| Lunacy | LN | 全域 |
| MinaCalc 全系 | LN、jack | 全域 |

「排除 jack」与「排除 LN」同理，都连同同键型的段位一并排除，即 `pattern = jack` 与 `jack course`。

ISACC 为声明范围内、按与 ACC **完全相同**的评分标准换算的 0–100 分。**声明不影响** ACC、各维度分与总分——它们始终按全量数据集计算；未声明范围的算法（Arily、Star-Rating-Rebirth、Enissay ×2、Treestar、osu! 系、Interlude、Quaver）该列留空（—）。

#### 1.9.4 原始指标表的各列

- **ND-RMSE 列**是评分实际采用的「双边际均衡 RMSE」（JSON 的 `weighted_stratified_rmse`），由子键型边际与难度分段边际各占一半合成（见 §1.5 与 §1.8）。它**不是**报告里的「校准 ND-RMSE」（JSON 的 `calibrated_rmse`）——后者是逐谱误差的全局均方根。
- **速度列**取 34 张段位的**串行探针中位数**（JSON 的 `median_speed_ms_per_s`），与评分所用值一致；它不是全量 1735 张的平均，也不受 `--workers` 并发度影响。
- 整张表**不参与任何评分**，仅供查证。箭头是方向：↓ 越小越好、↑ 越大越好。

#### 1.9.5 兜底桶的权重

`unsigned` 是未归类键型的兜底桶，仅 12 张新手向谱面。它显式钉在 `course` 同级（0.05），避免「只用 1% 的样本、却因兜底权重过高而主导总分」；键型内的 `xxx-unsigned` 桶（如 `speed-unsigned`）同样只按 1 计权（见 §1.5 的 3:1 规则）。

### 1.10 ACC 双边际均衡的完整推导

README 的「ACC：双边际均衡」只保留结论，完整推导如下。

#### 1.10.1 两个边际

| 边际 | 回答的问题 | 分桶方式 |
| :--- | :--- | :--- |
| **子键型边际** | 能否区分 `high chordjack` 与 `anchor chordjack` | 键型固定权重 × 键型内 3:1 |
| **难度分段边际** | 能否把 13.x 的谱算成 13.x | 1.0 宽 ND 分段（自 −2.5 起），封顶权重 $w_b = \min(n_b, 20)$ |

$$\text{RMSE}_{scored} = 0.5 \times \text{RMSE}_{subpattern} + 0.5 \times \text{RMSE}_{segment}$$

**为什么用封顶桶权 $w_b = \min(n_b, 20)$**：直接按样本数 $n_b$ 加权时，若某几个高难段位（如 ND 12–15）集中收录了数百张谱，难度分段边际仍会被这几个桶主导；而若对所有非空桶完全等权，仅含 1–3 张谱的极稀疏桶又会放大单张谱面的噪声。封顶权重 $w_b = \min(n_b, 20)$ 既保证样本充足（$n_b \ge 20$）的每个 1.0 ND 段位严格等权，又让极稀疏桶按样本量平滑降权。

**为什么 Spearman $\rho$ 也做同样的桶权加权**：若仍使用未加权 Spearman $\rho$，高难扎堆区仍会左右秩相关子分（占 ACC 60 分）。因此 ACC 的 $\rho$ 同步采用同一套 1.0 宽 ND 封顶桶权，把每个桶的权重 $w_b = \min(n_b, 20)$ 均分给桶内各谱面（单谱权重 $w_i = w_b / n_b$），计算加权中位秩后的加权皮尔逊相关系数。

**为什么各半**：两个边际是同一误差分布的两个投影——子键型分对了不代表绝对难度准，反之亦然。但它们**不是独立证据**（同一个缺陷会同时抬高两边），所以不能相加只能混合；而**没有任何先验**说明哪一侧更重要，因此等权。

**为什么不需要额外归一化**：两者都以 ND 为单位的 RMSE 计量，量级一致，直接等权混合不会失衡。

#### 1.10.2 子键型边际的内部规则

$$\text{RMSE}_{balanced} = \sum_{f} w_f \cdot \frac{\sum_{i \in f} r_i \cdot \text{RMSE}_{f,i}}{\sum_{i \in f} r_i}, \quad w = \{\text{jack } 0.20,\ \text{speed } 0.20,\ \text{stamina } 0.20,\ \text{tech } 0.20,\ \text{ln } 0.15,\ \text{course } 0.05,\ \text{unsigned } 0.05\}$$

键型内部：**已分类子键型各计 3，`Unsigned` 兜底桶计 1**（即「已分类 : unsigned = 3 : 1」），再按实际在场的桶归一——例如 tech 的 `stream tech : jack tech : mix tech : Unsigned = 3 : 3 : 3 : 1`。这样键型总权重不会被「哪个键型恰好桶多」悄悄改写，同时单个子键型的贡献也不取决于它在库里收了多少张谱。

各层均为**权重归一化算术平均**。

#### 1.10.3 为什么不用全局 RMSE

固定键型 + 子键型权重使各桶的贡献不随谱面库的样本分布变化：样本多的键型不会因其体量放大误差，样本少的桶也不会因体量被稀释。全局 RMSE 采用样本数加权，不具备这一性质。

#### 1.10.4 键型覆盖率折扣（2026-12-04）

上面的 RMSE 只统计**算法实际答出来的谱面**。被拒绝的谱面在进入统计前就消失了——`predictions.csv` 里根本没有这些行，等价于「不会的那一整科可以不考」。最典型的情形是整桶拒测：只评测 Rice、遇到长条直接抛异常的算法，会把 LN 那 101 张全部剔除，然后在剩下的 4 个键型上照样拿到接近满分的 $\rho$。

因此在 $60\rho^2 + 40e^{-1.2\max(0, wRMSE-0.3)}$ 之后再乘一个**键型覆盖率**：

$$\text{coverage} = \frac{\sum_{p} w_p \cdot \dfrac{n_p^{eval}}{n_p^{expect}}}{\sum_{p} w_p}, \qquad \text{ACC} = \Big(60\rho^2 + 40e^{-1.2\max(0, wRMSE-0.3)} - \text{penalty}\Big) \times \text{coverage}$$

其中 $w_p$ 沿用 1.10.2 的同一套键型权重（jack/speed/stamina/tech 各 0.20、ln 0.15、course 0.05、unsigned 0.05），$n^{expect}$ 是本轮**打算评测**的谱面数，$n^{eval}$ 是实际进入统计的数。只对数据集中**存在**的桶求和，因此缺少某个键型的库不会被误判为拒测。

**为什么是线性而不是 $\text{coverage}^2$**：$w_p$ 本身就是按「这个键型对难度的代表性」定的先验权重，缺失一个 0.15 的键型自然扣 15%——这已经是按权重折算的惩罚。再叠一个指数属于缺乏依据的二次锐化，容易退化成「为了压名次而调参」。

**作用范围**：

| 读数 | 是否应用覆盖率 | 原因 |
| :--- | :---: | :--- |
| ACC 主干 | **是** | 拒测就是没答，应当付该桶的权重 |
| ISACC（域内二次读数） | 否 | 声明域本身就是「允许只做一部分」，再扣会与声明语义冲突 |
| 子档位 ACC | 否 | 子档位是既有切片的再读数，扣两次等于同一缺失罚两遍 |

`coverage` 与逐桶明细 `coverage_counts` 都会写进 JSON 与报告；旧结果没有该字段（记为 `null`）时不扣分，历史数据仍可读。

实测（1735 谱面批次，43 个算法）：拒绝 LN 的纯米算法（如 Koishi、Lunacy、MMA Azusa/Roxy）覆盖率为 $\text{coverage}=0.8413$（`ln 0/101`、`course 154/178`、`tech 261/263`、`unsigned 10/12`，共 `1606/1735`），按键型权重折算 ACC；其余支持全键型的算法覆盖率为 `1.0000`（`SPMRating 0.4.0` 仅缺 1 张整段，覆盖率 `0.9997`）。

---

## 2. 快速上手 (Quick Start)

### 2.1 环境准备

系统基于 Python 3.10+，依赖 `numpy`、`scipy`、`pandas`、`matplotlib`、`rich`、`PyYAML`（跑测试另需 `pytest`）。

```bash
# 安装（可编辑模式；装完即可用 python -m cab.cli）
pip install -e ".[test]"

# 查看所有可用参数和说明
./cab_run.sh run --help

# 运行全套单元测试
pytest tests/ -q
```

> `cab_run.sh` 内部执行的是 `python3 -m cab.cli`，所以 PATH 里的 `python3` 必须指向装了上述依赖的解释器。

### 2.2 第一次运行

基准本身不附带任何算法，需要用以下两种方式之一告诉它「测什么」。

**方式一：直接给命令**（无需任何配置）

```bash
./cab_run.sh run --cmd "./my_algorithm --file {input}" --mode quick --output-dir results_quick
```

`{input}` 会被替换成谱面路径；算法只需往 stdout 打印一个数值。协议细节见 §5.1。

**方式二：写进算法注册表**（常用算法推荐）

新建 `~/.config/cab/algorithms.yaml`：

```yaml
myalgo:
  kind: cli
  scale: non-nd
  cmd: "/path/to/my_algorithm --file {input}"
```

之后即可按名字调用：

```bash
./cab_run.sh run --algorithm myalgo --mode quick --output-dir results_quick
```

注册表也可以放在任意位置并用环境变量指过去：

```bash
export CAB_ALGORITHMS=/path/to/algorithms.yaml
./cab_run.sh run --algorithm myalgo --mode quick
```

三种查找位置与两种条目类型见 §5.1.2。

### 2.3 运行模式

| 模式 | 样本量 | 用途 | 典型耗时 |
| :--- | :--- | :--- | :--- |
| `quick` | ACC 最多 120 张；扰动最多 40 张，均分层抽样 | 开发调试、验证接入是否成功 | 数十秒 |
| `standard` | ACC 全量 1735 张；扰动使用固定分层探针清单（204 张主探针） | 正式评测，产出可比较的榜单数字 | 数分钟至数十分钟 |
| `full` | ACC 全量；扰动覆盖全部符合条件的谱面，并使用更密的倍速网格 | 细查倍速倒吸 | 最长 |

倍速、抖动与短面注入的候选谱面均排除 `course` 和 `ln`。SP 单独使用 34 张段位探针，长条与排列能力门控另有专用探针。

```bash
# 开发调试：分层抽样，几十秒出结果
./cab_run.sh run --algorithm myalgo --mode quick --output-dir results_quick

# 正式评测：ACC 全量、扰动分层抽样、四档位联合报告
./cab_run.sh run --algorithm myalgo --mode standard --output-dir results_mysalgo_standard
```

> `--scale` 一般不需要手动指定：`auto` 会依据算法输出自适应。只有当算法输出确实落在某个已知标尺上（如 Daniel 的 `daniel - 0.5 = ND`）时，显式声明可以省掉一次校准拟合。

### 2.4 并发与内存

`--workers` 控制并行进程数，默认 4。内存占用与算法实现强相关：

| 算法类型 | 单 worker 峰值 | 建议 |
| :--- | :--- | :--- |
| 常驻服务（`--server-cmd`） | 200–400 MB | 可用较高并发 |
| 一次性子进程 | 100–300 MB | 同上 |
| 进程内加载模型（`in-process`） | 300 MB–2 GB | 按模型大小下调 |

16 GB 机器上跑常驻服务型算法用 8 个 worker 通常没问题；进程内加载大模型的算法建议 2–4 个。内存不足时系统会触发 OOM 杀掉 worker，评测会报「worker probably died」而不是安静地跑完。

### 2.5 评测指定档位

```bash
# 只跑字母段（Alpha 至 Epsilon，竞技核心区间）
./cab_run.sh run --algorithm myalgo --tier greek --mode standard

# 声明算法的有效域后，档位会自动裁剪（见 §5.4）
./cab_run.sh run --algorithm myalgo --declare-scope "pattern:ln nd<10.5" --mode standard
```

---

## 3. 谱面过滤与测试调试指南 (Dataset Filtering & Debugging)

### 3.1 为什么需要过滤谱面？
许多音游难度算法具有**特定的设计目标域**，例如：
- **纯米（Rice）专用算法**（如 Daniel）：完全未设计长键放手与尾判的重叠模型，强制输入 LN 谱面必然导致分数低估与指标污染。
- **特定难度区间算法**：官方仅标定高中阶段位（如 Daniel 段位仅覆盖 Alpha 11 到 Theta 18，即 $ND \in [10.5, 18.5]$），对 ND 1.0~5.0 简单谱面的微小扰动并不作为设计考量。

通过过滤控制，测试人员能够**隔离外部噪声，精确诊断算法在自身设计目标域内的真实精度与一致性表现**。

### 3.2 谱面过滤 CLI 参数详解

| 命令行参数 | 参数类型 | 作用与用法说明 | 示例 |
| :--- | :--- | :--- | :--- |
| **`--patterns`** | 逗号分隔字符串 | **键型白名单**：仅保留指定键型分类的谱面 | `--patterns speed,jack,tech,stamina` |
| **`--exclude-patterns`** | 逗号分隔字符串 | **键型黑名单**：排除指定键型分类的谱面 | `--exclude-patterns ln` 或 `--exclude-patterns ln,course` |
| **`--min-diff`** / `--min-expected` | 浮点数 | **最低难度阈值（含）**：仅评估标定 ND 大于或等于该值的谱面 | `--min-diff 10.5` |
| **`--max-diff`** / `--max-expected` | 浮点数 | **最高难度阈值（含）**：仅评估标定 ND 小于或等于该值的谱面 | `--max-diff 18.5` |
| **`--filter-name`** | 字符串 | **曲名关键词过滤**：仅评估谱面名称包含特定子串的谱面（不区分大小写） | `--filter-name "Darling"` |
| **`--filter-preset`** | 预设名 | ⚠️ **仅调试用**：一键预设域，会**真正缩减数据集**，故产出分数与公开榜单不可比（对外声明适用范围请用 `--declare-scope`，见 7.3） | `--filter-preset daniel`（自动排除 `ln` 且限制 $10.5 \le ND \le 18.5$） |

### 3.3 自动化 Course 与 LN 排除机制
**系统内置了物理一致性隔离保证**：
- 维度一（准确性测试）：若用户未通过 `--exclude-patterns` 显式排除，默认保留 `course` 与 `ln`，全面衡量全局表现。
- **维度二至五（扰动测试）**：无论用户是否配置过滤项，系统在提取变体扰动样本时，**全自动且强制性排除 `/samples/4k/course` 与 `/samples/4k/ln`**。仅选取纯单曲常规键型 `jack`（叠键）、`speed`（乱键）、`stamina`（切换）、`tech`（技巧）执行时钟倍速、高斯抖动与短面注入。

### 3.4 常用调试场景与命令范例

#### 场景 A：调试 Daniel 算法在原生目标域（非 LN、高难区间）的表现
```bash
./cab_run.sh run \
  --algorithm daniel \
  --scale daniel \
  --filter-preset daniel \
  --mode standard \
  --output-dir results_daniel_native
```
*效果*：过滤出 547 首谱面，Calibrated ND-RMSE 从全量的 1.2190 直降至 0.4363，Spearman 拓扑秩相关从 0.9525 上升至 0.9702。

#### 场景 B：排除 LN 谱面，保留所有难度单曲
```bash
./cab_run.sh run \
  --algorithm daniel \
  --scale daniel \
  --exclude-patterns ln \
  --mode standard
```

#### 场景 C：仅测试技巧排列（Tech）与叠键（Jack）键型
```bash
./cab_run.sh run \
  --algorithm daniel \
  --scale daniel \
  --patterns tech,jack \
  --mode quick
```

#### 场景 D：聚焦高难区间（ND $\ge 14.0$）的段位攻坚曲目
```bash
./cab_run.sh run \
  --algorithm daniel \
  --scale daniel \
  --min-diff 14.0 \
  --exclude-patterns ln
```

#### 场景 E：单曲精准调试（根据曲名检索）
```bash
./cab_run.sh run \
  --algorithm daniel \
  --scale daniel \
  --filter-name "AIR" \
  --mode quick
```

---

## 4. 在 Python 代码中调用与定制 (Python API)

测试人员也可在 Python 脚本或自动化测试套件中直接调用过滤与评测接口：

```python
from cab.adapter.daniel import DanielAdapter
from cab.runner.config import BenchConfig
from cab.runner.suite import BenchmarkSuite
from cab.parser.bench_loader import BenchmarkDataset

# 1. 实例化待测算法适配器
adapter = DanielAdapter(scale_type="daniel")

# 2. 构建带有过滤条件的评测配置
config = BenchConfig.create(
    mode="standard",
    filter_preset="daniel",      # 预设：排除 ln，ND in [10.5, 18.5]
    # 或者自定义过滤参数：
    # exclude_patterns=["ln", "course"],
    # min_expected=10.5,
    # max_expected=18.5,
    # name_filter="Darling",
)

# 3. 运行评测
suite = BenchmarkSuite(adapter=adapter, config=config)
result = suite.run_all(verbose=True)

# 4. 获取指标与得分
print(f"Total CAB-Score: {result.score.total_score:.1f} / 100")
print(f"Calibrated ND-RMSE: {result.accuracy.global_rmse:.4f}")
print(f"Spearman Rho: {result.accuracy.spearman_rho:.4f}")
```

---

## 5. 算法标准接入协议：算法兼容基准 (Algorithm-Compatible-Benchmark Protocol)

> [!NOTE]
> 基准与算法之间是黑盒关系：基准只提供谱面路径，接收 stdout 上的一个数值。
>
> 接入不需要改动基准代码，也不需要提供算法源码——任何语言编写的算法，只要能读一个 `.osu` 文件并打印难度数值，就能参与评测。

### 5.1 纯文本标准交互协议 (Standard CLI & Text Protocol)

算法与基准之间只有两个约定：

1. **输入**：基准通过命令行把待评估谱面的**绝对路径**传给算法（占位符 `{input}`）；
2. **输出**：算法向标准输出打印**单行浮点数**，或含 `difficulty` 字段的 JSON：

```text
14.852000
```
```json
{"difficulty": 14.852}
```

语言不限。只要程序能读 `.osu` 并打印一个数值，就能被评测：

```bash
./cab_run.sh run --cmd "./my_algorithm --file {input}" --mode quick
```

#### 5.1.1 常驻服务模式（可选，显著加速）

一次性调用会在每张谱面上重复付出进程启动成本。若算法支持从 stdin 连续读取请求，可提供 `--server-cmd`：基准按 worker 数各起一个常驻进程，用换行分隔的 JSON 通信。

请求与响应各一行：

```json
{"id": 1, "file": "/abs/path/chart.osu"}
```
```json
{"id": 1, "difficulty": 14.28, "status": "ok"}
{"id": 1, "difficulty": null, "status": "error", "error": "UnsupportedLN"}
```

约定：

- 必须回显同一个 `id`，顺序需与请求一致；
- 失败时返回 `status: "error"`，**不要**用 0 或任何数值表示失败——基准会把 0 当作合法读数；
- 进程退出或超时会被判定为服务故障，该谱面记为拒绝。

```bash
./cab_run.sh run \
  --cmd "python3 my_algo.py {input}" \
  --server-cmd "python3 my_algo.py --server" \
  --mode quick
```

#### 5.1.2 算法注册表

常用算法可以写进注册表，之后用短名调用而不必每次写完整命令。

注册表是一个 YAML 映射，按以下顺序读取，**后读的覆盖先读的**：

1. 包内模板 `cab/algorithms.yaml`（随包发布，默认没有条目）；
2. 环境变量 `CAB_ALGORITHMS` 指向的文件；
3. `~/.config/cab/algorithms.yaml`。

条目分两类。

**子进程型**（`kind: cli`）：

```yaml
myalgo:
  kind: cli
  scale: non-nd
  cmd: "python3 {adapter_dir}/my_algo.py {input}"
  server_cmd: "python3 {adapter_dir}/my_algo.py --server"
  timeout_seconds: 120
```

**进程内型**（`kind: in-process`）：算法可直接 `import` 时使用，模型常驻 worker 内存，省掉每张谱的进程启动与 IPC：

```yaml
myalgo:
  kind: in-process
  scale: nd
  python_path: /path/to/import/root
  class: my_algo.adapter:MyAdapter
  options:
    model_path: "{adapter_dir}/models/default.bin"
```

`MyAdapter` 需继承 `cab.adapter.in_process.InProcessAdapter`，在构造函数中接收 `scale_type` 与 `options` 对应的参数、调用父类构造函数，并调用 `_load()` 加载模型。实现 `_infer(path)` 返回原始读数，必要时覆盖 `_adjust()` 做标尺换算。

注册表的 `options` 会在占位符替换后自动传给主进程与 worker。若直接用 Python 构造适配器，或初始化后还需补充、更新构造参数，可覆盖 `worker_kwargs()` 返回可序列化的参数字典；它的同名参数优先于注册表 `options`。

占位符在加载时替换：

| 占位符 | 含义 |
| :--- | :--- |
| `{input}` | 谱面路径（仅 `cli` 型） |
| `{repo}` | 基准仓库根目录 |
| `{adapter_dir}` | 定义该条目的 YAML 所在目录 |

写好后即可用短名运行：

```bash
./cab_run.sh run --algorithm myalgo --mode standard
```

未配置注册表时，`--cmd` / `--server-cmd` 覆盖全部场景。

### 5.2 纯黑盒 LN 能力判定与 HO 探针机制 (Pure Black-Box HO Probing)
LN 能力由行为判定，不依据作者的声明，也不检查算法源码。基准用 **HO (Hold Off) 探针**测量：
1. **原谱输入**：将基准库中的真实 LN 谱面（`/samples/4k/ln/`）提供给算法，得到输出难度 $D_{\text{orig}}$；
2. **HO 剥离长条输入**：系统使用标准 HO 算法（将原谱所有长键面尾清除，转换为纯单点 Rice Tap）生成对照谱，提供给算法，得到输出难度 $D_{\text{ho}}$；
3. **黑盒断定逻辑**：
   $$\Delta_{\text{HO}} = \frac{|D_{\text{orig}} - D_{\text{ho}}|}{\max(0.01, D_{\text{orig}})}$$
   - 若 $\Delta_{\text{HO}} < 2.0\%$（或两者完全相等）：算法在客观行为上被证实**“暴力将所有 LN 视同单点（Rice Tap），完全不具备长键放手物理建模能力”**。
   - **处理结果**：系统通过**长条感知连续门控**将其得分归零：
     $$S_{\text{ASLN}} = \text{ASLN}_{\text{band}} \times G_{\text{LN}}(\Delta_{\text{HO}}), \quad G_{\text{LN}} = \frac{r^{2.5}}{1 + r^{2.5}}, \quad r = \frac{\Delta_{\text{HO}}}{5.0\%}$$
     若 $\Delta_{\text{HO}} = 0.00\%$（如 Daniel、MinaCalc、Interlude），门控为 $0.0$，得分记为 **`0.00 分 (Grade: F / LN-Blind)`**。
     门控是必要的：$r^*$ 口径只比较注入前后的读数差异，而把所有长键当作单点处理的算法读数本就不变，仅凭 $r^*$ 无法区分「稳健」与「对长键无感知」。
   - 此外，若测试者在配置中主动排除了 LN 文件夹（如 `--exclude-patterns ln`），该次测试**没有任何可测读数**，因此抗短面项同样强制给 0.0 分（Grade: F）。

### 5.3 难度标尺类型指定 (`--scale`)

> **术语说明**: **ND** 是 **Numeric Difficulty** 的缩写，指将希腊字母段位（Alpha 11.0、Beta 12.0 …… Theta 18.0）以数值形式表达的连续难度标尺，也是本基准的默认真值标尺。

- **`nd`**：原生输出为 ND 标尺（例如 0.0 ~ 20.0+）；
- **`daniel`**：算法输出遵循 Daniel 标尺（严格依据 $daniel - 0.5 = ND$ 线性对齐）；
- **`non-nd` / `auto`**：任意自定义标尺（如星数评价 SR、MSD、BMS 星级等），系统自动通过保序保凸样条（PAVA Monotonic Spline）映射，并忠实记录宏观层级倒挂违规。

---

### 5.4 多档位基准与分段评估体系 (`--tier`)

CAB-VA 原生支持多档位切片分段评估（Multi-Tier Evaluation），旨在解决不同算法“设计目标域”不同的问题（例如 Daniel 专攻字母段高难区，普通算法覆盖全域段等）：

| 档位标识 (`--tier`) | 档位名称 | 难度区间 | 样本量 (全量) | 覆盖范围 |
| :--- | :--- | :---: | :---: | :--- |
| **`multi`** *(默认)* | **全自动四档联合** | 全部 | 1735 首 | **默认模式**：单次运行、零冗余计算、自动输出全部 4 个档位报告与对比图表 |
| **`all`** | **全域段 (All Range)** | $\ge -2.5$ | 1735 首 | 全域综合实力评测，反映跨阶泛化能力与通用性（评测完整 6 维度） |
| **`number`** | **数字段 (Number Dan)** | $[-2.5, 10.5)$ | 272 首 | Intro 1~3 至 10th Dan，考察低速中低密度感知与密集度连续性（评测静态 3 维） |
| **`greek`** | **字母段 (Greek Dan)** | $[10.5, 15.5]$ | 1338 首 | Alpha 至 Epsilon，竞技考试与段位排位核心高难区间（评测静态 3 维） |
| **`inhuman`** | **非人类段 (Inhuman Dan)** | $> 15.5$ | 125 首 | Zeta 至 Theta/Kappa (18+)，超高速超极限外推稳定性与物理边界发散性（评测静态 3 维） |

#### 1. 子档位维度裁剪与乘性折扣规则
- **动态倍速指标与计算速度不参与子档位评定**：维度二「抗倍速倒吸 (AIN)」与 维度四「局部连续性 (CT)」属于动态时钟伸缩扰动（1.0倍速 ~ 2.00倍速）。谱面倍速加速后其客观难度必然向上跨越固定的静态段位边界，因此这两项**仅在全域段 (All Range) 统一评定**，在数字段、字母段、非人类段中均显示为 `-`。同理，**计算速度（SP）是算法级全局指标**（34 张段位探针全域一次测量），与档位切片无关，也不参与子档位评分。
- **乘性折扣模型下的子档位总分合成**：
  $$\text{Total}_{\text{subtier}} = \text{ACC}\times\prod_{i\in\{\text{ASLN, AJ}\}}\left[1-\beta_i\left(1-\frac{s_i}{100}\right)\right]$$
  各维度折扣强度 $\beta_i$ 与全域段一致（ASLN 15%、AJ 5%）。未评定的 AIN / CT / SP 不参与乘积（等价于折扣 1.0），因此无需重新归一化，子档位的 ACC 主干地位与短板惩罚规则与全域段相同。

#### 2. “档位划分”与“算法计算域上限/下限限制”的区别
- **档位 (Tier)**：是基准对整个 VSRG 谱面库的客观划分标准。
- **算法计算域限制 (Domain Restriction)**：若算法作者自身设定了计算域过滤（如通过 `--min-diff 12.5` 声明算法仅支持 12.5 以上谱面）：
  - **全域段 (`all`)**：在满足算法要求的有效谱面（$[12.5, +\infty)$）上执行全部 6 维度的评测（动态倍速亦仅在 $\ge 12.5$ 的谱面中抽样）。
  - **数字段 (`number`)**：其区间 $[-2.5, 10.5)$ 与算法计算域交集为空，显示为 **`N/A (超出算法计算域)`**。
  - **字母段 (`greek`)**：自动适配算法计算域限制，仅评估 $[12.5, 15.5]$ 范围内的谱面，输出静态 3 维度评分（ACC / ASLN / AJ）。
  - **非人类段 (`inhuman`)**：评估 $> 15.5$ 范围内的谱面，输出静态 3 维度评分（ACC / ASLN / AJ）。

#### 多档位运行范例：
```bash
# 默认全自动运行四大档位（推荐）：
./cab_run.sh run --algorithm mixed --mode quick

# 仅测试特化算法在字母段的核心表现：
./cab_run.sh run --algorithm daniel --tier greek --mode standard

# 设定算法计算域下限（如仅计算 12.5 以上），数字段将自动标记为 N/A：
./cab_run.sh run --algorithm daniel --min-diff 12.5 --mode quick
```

---

### 5.5 异常谱面容错与自动排除机制 (Fault-Tolerant Beatmap Error Isolation)

在音游算法研发与测试过程中，实验性算法可能会因某些极端谱面格式（如异常长键重叠、负时间戳、非标准 BPM 等）而抛出异常或崩溃。

为保障基准测试的完整性与调试效率，CAB-VA 内置了**端到端故障隔离机制**：
1. **自动跳过并排除故障谱面**：单首谱面计算发生崩溃、报错或超时时，该谱面被移出本次评测样本池，评测继续处理其余谱面；
2. **终端高亮告警**：在控制台输出中清晰列出被剔除谱面的文件名、标定难度与具体的异常摘要；
3. **报告记录追溯**：在生成的 Markdown 报告（`CAB_BENCHMARK_REPORT.md` 与 `CAB_MULTI_TIER_SUMMARY.md`）和 JSON 导出文件中，均开辟专门的「**谱面异常与自动排除记录 (Excluded Failed Beatmaps)**」章节，完整罗列报错信息，方便算法作者针对性定位与修复代码 bug。

### 5.6 SP 跨平台溯源与 `--sp-source`

**计算速度（SP）是六大维度中唯一直接以墙钟时间换算的维度**，这意味着它的读数天然带两层与算法无关的噪声：

1. **机器差异**：不同 CPU 的单核性能不同，同一算法在不同机器上的 ms/s 不可直接比较；
2. **平台层开销**：若算法依赖 Windows 专属二进制，在非 Windows 平台上必须借助兼容层运行，而兼容层的进程启动是目标平台上**不存在的纯附加成本**，会被 100% 计入 SP。

第 2 点的典型例子是 ISOR：它的 `tools/bin/` 只有 `msd.exe`（PE32+），Linux 上必须经 Wine 调用。实测（同一台 i7-14650HX）：

| 测量项 | 结果 |
| :--- | ---: |
| `wine msd.exe` 单次启动 | 4970 ms |
| 其中子进程 CPU 时间 | 55 ms（1.1%，其余在睡眠等待）|
| 2 音符空谱走同一路径 | 4976 ms（= 纯固定开销）|
| 对 ISOR SP 的影响 | 58.45（wine ≈0.17 s/次）→ **28.93**（wine ≈5 s/次）|
| 自动扣除兼容层开销后 | **68.3 – 68.6**（两次复跑，差 0.28 分）|

此时 SP 反映的主要是兼容层的启动开销，而非算法本身的计算成本。基准用三层机制处理这一问题（同批 MinaCalc 基线、兼容层开销扣除、跨环境档案溯源）。

**（1）自动扣除兼容层固定开销（默认开启）**

基准在跑 SP 探针前，会让同一个常驻 server 先用一张 2 音符空谱测出「一次调用的固定成本」，再从每张谱的耗时里减去它。这样 SP 反映的是算法自身的开销，等价于该算法在目标平台原生运行。

几个实现上的关键点：

- 探针必须与正式采样在**同一个 worker、同一个常驻 server** 内测量。早期版本用独立进程测，比实际调用高约 80 ms（5087 ms vs 4987 ms），会从每张谱过度扣除，让算法显得比实际更快；
- 只有当底层二进制**确实经兼容层运行**时才扣除；原生运行时探针返回 0；
- 若某个样本耗时不足基线的 1/4，判定为「未经过兼容层」（缓存命中或原生），不扣除，避免被推到负数；
- 扣除值写入 JSON 的 `platform_overhead_ms` 字段，便于事后审计。

**（2）SP 溯源 `--sp-source`（跨环境复用）**

若希望彻底摆脱环境差异（例如算法只能在 Windows 上原生运行，而基准跑在 Linux），可以在目标环境中单独测一次 SP 并存档，之后复用它，其余五维仍在本机实时测量。

```bash
# 步骤 1：在目标环境中单独测 SP（ISOR 建议在 Windows 原生下跑一次）
./cab_run.sh run -a dan-overlay -m standard -o sp_sources/dan-overlay_windows --sp-only

# 步骤 2：之后每次跑基准，SP 复用档案，其余五维实时测量
./cab_run.sh run -a dan-overlay -m standard -o results_dan-overlay_standard \
    --sp-source sp_sources/dan-overlay_windows
```

注意事项：
- `--sp-source` **只覆盖 SP**，不影响 ACC / AIN / ASLN / CT / AJ；
- `--sp-only` 产出的 `cab_benchmark_result.json` 内含 `environment` 块（CPU 型号、核数、内存、OS、Python 版本、`wine_executable`），用于日后审计该 SP 的来源机器；
- Windows 上无法直接执行 `cab_run.sh`，请先 `pip install -e .`，再用 `python -m cab.cli run ...`；
- 同一算法升级算法本体后，需要重新测量并覆盖档案。

**（3）同批 MinaCalc 基线（默认开启）**

每次评测在跑完被测算法的 34 张速度探针后，**紧接着在同一台机器、同一会话内**用内置基线 **MinaCalc-0.72.3**（`estimator_cli.mjs` 的默认 `etternaVersion`）再跑同一批探针，得到基线速度 `v_ref`。SP 评分不再使用绝对 ms/s，而是用：

$$\rho = \frac{v_{\text{algo}}}{v_{\text{ref}}}, \qquad \text{SP} = \frac{100}{1 + k \cdot \rho^{0.65}}, \quad k = \frac{100}{90} - 1 \approx 0.1111$$

这条锚定 Hill 曲线有三条刻意的性质：**① 基准自身 MinaCalc-0.72.3（$\rho = 1$）恰好 90 分**；**② $\rho \to 0$（零耗时）才趋近 100 分，因此满分不可达**——一个只是「挺快」的算法永远不会被误认为理论瞬时算法；**③ $\rho \to \infty$ 才趋近 0 分，因此下限同样不可达**，再慢的算法也会落在一个可读数值上。实测跨度为：最快的 MinaCalc（0.019 ms/s，$\rho = 0.9$）得 **90.6**，最慢的 Treestar（10.66 ms/s，$\rho = 505$）得 **13.6**，560 倍速度差对应 77 分差距。由于 $\rho$ 是比值，机器绝对性能与评测当时的负载状态会被同时抵消——同一算法换机器、或同一台机器忙时/闲时，SP 读数保持稳定（实测：绝对速度可差 3 倍时，相对值仅差 12–19%）。评分会记录 `baseline_ratio` / `baseline_ms_per_s` / `baseline_algorithm` 供审计；当被测算法本身就是 MinaCalc-0.72.3 时复用自身读数（$\rho = 1$，即 90 分）；榜单中的其他 MinaCalc 版本（0.68.0 / 0.70.0 / 0.74.0 / 0.75.0）同样以 0.72.3 为分母，不与自身比较。

---

## 6. 评测产物与报告查看 (Outputs & Artifacts)

每次测试运行完成后，指定输出目录（默认 `results/`）下将自动生成完整的数据与图表：

### 6.1 顶层多档位汇总产物 (Multi-Tier Artifacts)
- **`CAB_MULTI_TIER_SUMMARY.md`**：四大难度档位横向对比总报告，包含四大档位的横向对比总表、各档位得分雷达与分项明细、以及算法特化领域诊断与研发罗盘；
- **`cab_multi_tier_summary.json`**：四大档位完整机读数据；
- **`cab_multi_tier_comparison.png`**：四大档位在**各档共同评定的四个指标**（总分 / ACC / ASLN / AJ）上的对比柱状图；AIN（抗倍速倒吸）、CT（局部连续性）、SP（计算速度）**只在全域段评定**，不出现在这张图里，见各档雷达图；
- **`CAB_BENCHMARK_REPORT.md`**：全域段（Master Baseline）详细评测 Markdown 报告；
- **`cab_benchmark_result.json`**：全域段详细评测 JSON 结果。

> 所有 Markdown 报告都会**同时输出中英两版**：`*_EN.md` 为对应英文版（同样的数字，全英文表述），分档位子目录里同样有 `CAB_BENCHMARK_REPORT_EN.md`。

### 6.2 分档位独立子目录 (Tier Subdirectories)
输出目录下同时生成对应档位的独立子目录，每个子目录均包含该档位独立的报告与诊断图表：
- **`all/`**：全域段独立报告、雷达图、校准曲线与倒吸图谱
- **`number_dan/`**：数字段独立报告与指标
- **`greek_dan/`**：字母段独立报告与指标
- **`inhuman_dan/`**：非人类段独立报告与指标

### 6.3 逐谱面预测明细 CSV (Per-Map Predictions)

除聚合指标外，每次评测**默认**还会输出一份「这张谱面算法到底给了多少分」的逐谱面明细：

```bash
python -m cab.cli run -a mixed -o results_mixed
# 自动生成 results_mixed/predictions.csv
```

如需改名或改路径，用 `--predictions-file`；如需完全关闭，用 `--no-export-predictions`：

```bash
python -m cab.cli run -a mixed -o results_mixed --predictions-file mixed_maps.csv
python -m cab.cli run -a mixed -o results_mixed --no-export-predictions
```

产物位置：
- **单档位模式**：输出目录下 `predictions.csv`
- **多档位模式（默认 `--tier multi`）**：输出目录下 `predictions.csv`（全域段合并表），外加每个档位子目录内的 `all/predictions.csv`、`number_dan/predictions.csv`、`greek_dan/predictions.csv`、`inhuman_dan/predictions.csv`

列定义（共 12 列；前 9 列为全量口径读数，后 3 列为 `--declare-scope` 声明域的专属读数）：

| 列名 | 含义 |
| :--- | :--- |
| `path` | 谱面相对 `samples/4k/` 的路径，与 `uuzs_bench.csv` 的 `path` 列**同约定** |
| `name` | 谱面名 |
| `pattern` | 键型大类（tech / jack / speed / stamina / ln / course / unsigned） |
| `subPattern` | 键型细分类 |
| `expected` | 真值 Numeric Difficulty (ND) 难度 |
| `got` | 算法**原生读数**（校准前），即算法自己吐出来的原始分数，未换算到 ND 标尺 |
| `numericdifficulty` | 该读数**换算到 ND 标尺后**的值（校准后，与报告 RMSE 同口径）。若算法本就是 ND 直通（`scale_type=nd`），此列等于 `got` |
| `delta` | `numericdifficulty - expected`，正值表示算法高估 |
| `deltaAbs` | `abs(delta)` |
| `ndinscope` | 声明域内读数：在声明保留的谱面上、**用域内数据重新拟合锚点**后的 ND 值；域外为 `NaN` |
| `deltainscope` | `ndinscope - expected`；域外为 `NaN` |
| `deltaAbsinscope` | `abs(deltainscope)`；域外为 `NaN` |

> **提示**：`path` / `name` / `pattern` / `subPattern` 与真值表 `samples/4k/uuzs_bench.csv` 列名一致，可直接按 `path` 做 join，无需重命名。用 `delta` 列独立复算 RMSE 可与报告中的 Ground-Truth Accuracy 数值精确对上，便于第三方核验。
>
> **注**：`delta` 以 `numericdifficulty`（校准后）为基准而非 `got`（原生），因为报告的准确性维度评价的正是换算到统一标尺后的读数。对非 ND 标尺的算法（如 Daniel 系），`got` 与 `numericdifficulty` 会明显不同，这是正常现象。
>
> **声明域三列**：未使用 `--declare-scope` 时，后三列分别与 `numericdifficulty` / `delta` / `deltaAbs` 完全一致；使用后，域内谱面给出「域内重新校准」的值（与全局读数不同属正常），域外谱面写 `NaN`。完整口径见 7.3 节。

### 6.4 探针台账 (Probe Ledgers)

三个「注入类」维度各自留下一份逐谱台账，用来复核分数是怎么来的。输出根目录和每个档位子目录内都有：

| 文件 | 对应维度 | 列 |
| :--- | :--- | :--- |
| `rate_curves.csv` | AIN / CT | `path, name, pattern, subPattern, expected, rate, difficulty` —— 每个采样倍速下的原始读数 |
| `jitter_ledger.csv` | AJ | `path, name, pattern, subPattern, expected, orig, perturbed, delta, rel_delta_pct` —— 抖动前后的读数 |
| `short_ln_ledger.csv` | ASLN | 同上，短面注入前后的读数 |

有了这三份台账，第三方可以**不重跑算法**，直接用 CSV 复算等效倍速 $r^*$、核对 `rstar_median` 的来源，或者验证某一维度为什么是那个分。

---

## 7. 领域过滤预设与算法适配画像 (Presets & Domain Profiling)

### 7.1 领域过滤预设表 (Filter Presets)

除手工逐项指定过滤参数外，系统提供**一键预设域**。预设以一张可维护的常量表（`cab/runner/config.py` 的 `FILTER_PRESETS`）为唯一事实来源，CLI 的可选值与该表的键自动同步。新增预设只需在表中追加一个条目，无需改动任何判定逻辑。

当前内置预设：

| 预设名 | 展开规则 | 语义 |
| :--- | :--- | :--- |
| `daniel` | `exclude_patterns=["ln"]` + `10.5 ≤ ND ≤ 18.5` | Daniel 算法原生目标域：排除 LN，聚焦高难段位区间 |

> **注意**: 显式传入的 `--exclude-patterns` / `--min-diff` / `--max-diff` 等参数**优先级高于预设**，可用于在预设基础上进一步收窄。
>
> **这些预设仅供维护者调试**（`FILTER_PRESETS` 里 `description` 就标着 `DEBUG`）：它会真正缩减样本总体，跑出来的六维分与总分**不可与公开榜单并列**。想展示「算法在它自称的域内到底多强」，请用 `--declare-scope`（见 7.3 节）——那才是不改分的做法。

另有一个与预设**互相独立**的标尺参数 `--scale daniel`（见 5.3 节），其语义为「将算法的原生输出直接减去 0.5 映射到 ND 标尺」，与领域过滤预设互不影响，两者可自由组合。

### 7.2 算法领域适配画像 (Domain Fitness Profile)

标准模式下的准确性维度始终基于**全量数据集**计算，不因过滤而缩水。为了让报告仍能说明「算法擅长什么、不擅长什么」，报告新增一节**程序化判定**的领域适配画像。该结论完全由数据推导，不含任何人工撰写的描述，因此可长期自动维护。

**判定方法**（cohort 内部基线法）：

1. 取算法各键型的单键型 RMSE，计算其中位数作为该算法的**内部基线**；
2. 对每个键型计算比值 `ratio = 该键型 RMSE / 基线`；
3. 按下表给出判定。

| `ratio` 区间 | 判定 | 含义 |
| :---: | :---: | :--- |
| `ratio ≤ 0.80` | **擅长** (Strength) | 该键型误差显著低于算法自身平均水准 |
| `0.80 < ratio ≤ 1.20` | **达标** (Adequate) | 该键型与算法整体水准相当 |
| `ratio > 1.20` | **不擅长** (Weakness) | 该键型误差明显高于算法自身平均水准 |
| 样本数 `< 20` | **样本不足** | 不参与判定，避免小样本偶然性误导结论 |

画像同时出现在两处产物中：

- **Markdown 报告**：`CAB_BENCHMARK_REPORT.md` 与 `CAB_MULTI_TIER_SUMMARY.md` 的「分键型准确性明细」表下方，附完整判定表与擅长/不擅长告警框；
- **JSON 结果**：`dimension_1_accuracy.stratified_counts`（各键型样本数）与 `dimension_1_accuracy.domain_profile`（结构化画像，含 `strengths` / `weaknesses` / `adequate` / `insufficient` / `verdicts`）。

> **阈值可调**: 判定阈值常量定义于 `cab/report/profiling.py`（`_DEFAULT_MIN_SAMPLES`、`_DEFAULT_STRENGTH_RATIO`、`_DEFAULT_WEAKNESS_RATIO`），可按需调整。

### 7.3 声明难度域 (Declared Scope, `--declare-scope`)

有些算法**刻意只覆盖难度空间的一部分**：例如纯米算法没有 LN 模型、部分段位估算器只覆盖高难区间。这类算法若直接按全量数据集评分，会因「本来就没打算处理的谱面」而被低估；但若只评它自己的切片，分数又无法与通用算法横向比较。

CAB-VA 的解法是**不改分、只补充读数**：

- 算法侧（或评测者）通过 `--declare-scope` **显式声明**「哪些谱面不做尝试」。声明只来自 CLI 输入，基准**不会**自行推断算法行为；
- **正式分与六个维度永远按全量数据集计算**，声明不改变其中任何一项——因此算法之间始终可比，过度声明也换不来任何分数；
- 在此之上，报告额外给出一个**域内二次读数**：仅对「声明保留的谱面」，**用域内数据重新拟合校准锚点**后计算准确性（ND-RMSE / MAE / Spearman ρ / WTD），让专用算法能展示「在自己瞄准的切片内到底多强」；
- 同时估算该声明**让渡的真实用量占比**（基于公开分析器的近 90 天使用分布，仅供参考，不参与评分）。

两个读数并列呈现，交由读者判断；不藏任何加权常数。

> **算法自带默认声明**：若某算法在公开文档里**明确写过**自己的适用范围，内置适配器会带一条默认声明（未传 `--declare-scope` 时自动生效，stderr 会提示；显式传参则覆盖）。目前只有 ISOR 带默认声明：`pattern:ln nd<10.5 nd>16.5`（依据其 `ISOR.md` §0／§12「LN 谱不受支持、按 LN 比例拒绝」与其 VSRG 自评区间 `Tiers 11.0–17.0`，两端各留 0.5 余量）。**默认声明只来自作者已公开的表述，不替任何算法臆造适用范围。**

语法（`--declare-scope` 可重复传入，多条声明以 **OR（并集）** 合并；比较符括注的是「被放弃的一侧」，边界值本身始终保留，`<` 与 `<=` 等效、`>` 与 `>=` 等效）：

| 项 | 含义 | 示例 |
| :--- | :--- | :--- |
| `pattern:<名字>[,<名字>...]` | 不尝试的键型（`ln` / `course` / `jack` / `speed` / `stamina` / `tech` / `unsigned`） | `pattern:ln` 或 `pattern:ln,tech` |
| `nd<X` / `nd<=X` | 放弃低于 X 的部分 | `nd<10.5`（只尝试 ND ≥ 10.5） |
| `nd>X` / `nd>=X` | 放弃高于 X 的部分 | `nd>=15.5`（只尝试 ND ≤ 15.5） |

（`nd` 亦接受 `difficulty` 别名，二者同义。）

示例：

```bash
# Daniel 式声明：不尝试 LN 键型，且只处理 ND ≥ 10.5 的谱面
./cab_run.sh run --algorithm daniel --mode standard \
  --declare-scope "pattern:ln nd<10.5" \
  --output-dir results_daniel_declared
```

呈现位置：

- **控制台**：评测进行时打印 `In-scope (...)` 行（域内 RMSE / ρ / **0–100 分** / 域内倒挂罚 / 样本数 / 用量让渡）；
- **Markdown 报告**：2.1 节「声明难度域内二次读数」小节（仅声明生效时出现）；
- **JSON**：顶层 `declared_scope` 字段（`in_scope_accuracy` 含 `calibrated_rmse` / `global_mae` / `spearman_rho` / `mean_wtd` / `weighted_stratified_rmse` / `sample_count` / **`score`** / **`macro_severity`** / **`macro_penalty`**；未声明时整体为 `null`）；
- **逐谱面 CSV**：`ndinscope` / `deltainscope` / `deltaAbsinscope` 三列（域外为 `NaN`；见 6.3 节）。

> **域内 0–100 分（`score`）的口径**：与 ACC 维度**完全相同**的公式——`60·ρ² + 40·exp(−1.2·max(0, wRMSE − 0.3))`，再减去**结构倒挂惩罚**（**不乘键型覆盖率**：声明域本身就允许只做一部分，再扣会与声明语义冲突，详见 §1.10.4）。区别只有两点：① 参与拟合与计算的只有域内谱面（锚点独立重拟合）；② 倒挂严重度 **S 用域内锚点重新计算**，**不沿用全量那一笔**——声明把造成下沉的谱面排除后，域内锚点序列往往已基本单调，沿用等于同一缺陷罚两次（实测 ISOR：全量 S = 0.160 → 罚 14.40；域内 S = 0.003 → 罚 0.24）。因此该列既能与 ACC 横向对比，又不会重复计罚。

> **与「谱面过滤」的区别**：`--exclude-patterns` / `--filter-preset` 等过滤参数会缩减评测口径（分数基于过滤后的数据）；`--declare-scope` 不改变任何分数，只追加域内读数与用量披露。
>
> **对外口径一律用 `--declare-scope`**。`--filter-preset` 已降级为**维护者调试工具**（CLI 会在 stderr 打印警告），只用于回答「把这个算法扔进它自称的设计域里，它的原始判断长什么样」这类内部问题；其分数不可与公开榜单并列——它连六维分都换了一个样本总体。
