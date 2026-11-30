# Koishi 5.1 范围限制与其对 AIN 的影响

> 调查日期：2026-11-28 · 仅用于测试，不改上游行为

## 背景

`AquaStoneLZS/AquaCrest` 仓库已删除，作者把它重写成 **Koishi 5.1**
（`AquaStoneLZS/Koishi`，2026-11-08）。模型从 16.8 MB 的 `model.bin` 变成
6.6 MB 的 `model.json`，代码收成单文件 `koishi.mjs`，并直接导出
`predict(osuText, rate)` 与 `predictDetails(osuText, rate)`。

## 三层限制

`koishi.mjs` 里有两类拒绝，性质完全不同：

| 检查 | 位置 | 性质 | 是否该解除 |
|---|---|---|---|
| `rate <= 0 \|\| rate > 3` | `extractKoishi` | 输入合法性 | 不必（AIN 只用 1.0–2.0） |
| `keys != 4 \|\| mode != 3` | `extractKoishi` | 模型只认 4K mania | **不能** |
| `lnRatio > 0.18` | `extractKoishi` | 训练集没见过高 LN | **不能** |
| `noteCount < 80` | `extractKoishi` | 输入过短 | **不能** |
| `constant < 11` → `BelowScope` | `predictDetails` | **产品政策** | **可解除（仅测试）** |
| `constant >= 17` → `AboveScope` | `predictDetails` | **产品政策** | **可解除（仅测试）** |

`model.json` 的 `scope` 只记录 `{keys, minHeads, maxLnRatio, maxRate}`，
**没有 min/max difficulty** —— 说明 11/17 是作者在代码层加的展示策略，
不是训练数据的硬边界。`trainingRows = 1135`，标尺 `Supplied chart constant`。

## 为什么这会毁掉 AIN

AIN 维度要求 1.0 → 2.0 的倍速单调性。但 Koishi 读数随倍速上升很快撞上 17：

| rate | 原生输出 |
|---|---|
| 1.00 | 13.61 |
| 1.40 | 16.89 |
| 1.50+ | **`AboveScope` 抛错** |

模型不是返回钳位值，而是**抛异常**。harness 把它当作拒绝采样，于是倍速曲线
在那里**直接截断**——被砍掉的正是最容易出现倒吸的高倍速段。

结果：**AIN = 100.0**（40 张谱里 0 张有倒吸，因为测不到）。

## 本地补丁

在 `test_algorithms/Koishi/koishi.mjs` **末尾追加**，不修改原函数：

```js
export function predictUnclampedDetails(osuText, rate = 1) {
  return inferFeatures(extractKoishi(osuText, { rate }).features);
}
export function predictUnclamped(osuText, rate = 1) {
  return predictUnclampedDetails(osuText, rate).constant;
}
```

`inferFeatures` 本身没有任何钳位——`fromHidden` 是分段线性
（`13 + (v-13) * (v <= 13 ? 2 : 1)`），无上下界。所以移除两行 `throw`
即得原始模型输出。

另需给原 CLI 块加守卫，否则 `--unclamped` 会被当成文件名：

```js
if (process.argv[1] === fileURLToPath(import.meta.url) && !process.argv.includes("--unclamped")) {
```

桥接用环境变量 `KOISHI_UNCLAMPED=1` 切换，因为 harness 只发 `{id, file}`，
rate 靠改写谱面文件实现，无法从请求字段传。

## 实测对比（quick 模式，40 张抽样）

| | 有范围 | 解除限制 |
|---|---:|---:|
| rate_curves 总档位 | 253 | **520** |
| 每张谱档位数 | 3–10（均值 6.3） | **全部 13** |
| 最高 rate | 1.0–1.7 | **全部 2.0** |
| **有倒吸的谱面** | **0 / 40** | **11 / 40** |
| **AIN 分数** | **100.0** | **51.5** |

| 维度 | 有范围 | 解除限制 |
|---|---:|---:|
| ACC | 97.8（58 张） | 85.1（101 张） |
| ASLN | 0.0 | 0.0 |
| CT | 100.0 | 100.0 |
| AJ | 64.4 | 52.2 |
| CAB 总分 | 81.7 | **64.6** |

ACC 下降不是变差，而是样本从 58 涨到 101（纳入更多低段位谱面）。

## 必须记住的caveats

1. **17 以上是外推值**。训练标尺 11–17，越过 17 的输出模型没见过。
2. **2.5 倍速后开始饱和**：18.53 → 18.22，是 GBDT/SVR 在训练域外的自然行为，
   **不是算法真的变简单**。`rate_max = 2.0` 恰好停在饱和前。
3. **ASLN 永远测不了**：`lnRatio > 0.18` 是硬性输入校验，40 张 LN 探针
   全部 `UnsupportedLN`，覆盖率 0%。这个**不该解除**（模型没见过高 LN 数据）。
4. **报告引用 AIN 时必须注明「解除模型原生上限 17，仅本次测量」**，
   否则与其他算法不可比。

## 回滚

```bash
cp test_algorithms/Koishi/koishi.mjs.orig test_algorithms/Koishi/koishi.mjs
```

`test_algorithms/` 已在 `.gitignore` 中，补丁不进版本库。
