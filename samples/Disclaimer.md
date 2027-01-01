# 免责声明 / Disclaimer

> **本目录随主仓库公开发布。** 采集这些谱面是为了让算法作者开箱即可复现基准，
> 而非主张任何权利。版权归各原作者所有，详见下文。如果你不希望自己的作品
> 出现在此，请联系维护者，我们会尽快移除。
>
> **Published with the main repository.** These charts are bundled so that
> algorithm authors can reproduce the benchmark out of the box; no ownership is
> claimed. All rights remain with the original authors — see below. If you are an
> author and would prefer your work not be included, contact the maintainer and
> it will be removed promptly.

## 中文

本目录用于 osu!mania 谱面分析与 benchmark 运行。为尽可能确保分析结果的准确性与稳定性，目录中使用了由其他玩家制作的谱面、测试谱面或官网上的谱面样本进行运行测试与对比验证。

请注意：

- 谱面内容的版权与相关权利通常属于原作者、整理者或其合法权利人。
- 本项目不主张这些谱面的所有权，也不代表对其内容、命名、难度设计或社区观点的认同。
- 相关谱面仅用于功能测试、算法验证、误差排查和 benchmark 对比，不应被理解为对原作品的商业使用或权利转让。**本仓库的公开分发仅为复现基准之便，不构成任何形式的权利主张。**
- 若你是谱面作者，且不希望你的作品被收录或展示，请联系项目维护者，我们会在合理范围内尽快移除。

使用本项目时，你应自行确认相关素材、谱面与数据的使用权限，并遵守 osu!mania 社区规范及适用法律法规。

## English

This directory is intended for osu!mania map analysis and benchmark running. To ensure the accuracy and stability of the analysis results, maps created by other players, test maps, or sample maps from the official website have been used for testing and comparative validation.

Please note:
- The copyright and related rights of the map content typically belong to the original authors, arrangers, or their legal rights holders.
- This project does not claim ownership of these maps, nor does it represent endorsement of their content, naming, difficulty design, or community opinions.
- The relevant maps are only used for functional testing, algorithm validation, error troubleshooting, and benchmark comparison. **Their publication in this repository exists solely to make the benchmark reproducible and does not constitute any claim of rights.**
- If you are a map author and do not wish for your work to be included or displayed, please contact the project maintainer, and it will be removed promptly.

When using this project, you should independently confirm the permissions for using the relevant materials, maps, and data, and comply with osu!mania community guidelines and applicable laws and regulations.

## 数据集结构 / Dataset Layout

中文：`4k/` 下按键型分目录存放 `.osu` 谱面，另有两份清单：

| 路径 | 说明 |
| :--- | :--- |
| `uuzs_bench.csv` | **基准真值表**。列：`path,name,pattern,subPattern,expected`。`expected` 即 ND 难度真值，是 ACC 指标的唯一依据。 |
| `signicials_bench.csv` | **第二套独立标尺**。列：`path,name,pattern,subPattern,expectedinsignicial`。由 Signicial 逐谱定级，是其自建的难度标尺，**与 ND 不属于同一体系**，仅供交叉参考，**不得与 `uuzs_bench.csv` 混算**。来源：Signicial 的 [Discord 服务器](https://discord.gg/R8EpKdTUK2)（`Dan: Signicial's Courses (v1)` → `#internal-diff-list`）。 |
| `course/` `jack/` `ln/` `speed/` `stamina/` `tech/` `unsigned/` | 按 `pattern` 分类的谱面文件。 |

原始 `.osz` 压缩包**不随仓库发布**（内容已解压为上述 `.osu`，且部分包体积超过托管上限）。

English: Under `4k/`, `.osu` charts are grouped by pattern, alongside two manifests:

| Path | Description |
| :--- | :--- |
| `uuzs_bench.csv` | **Benchmark ground truth**. Columns: `path,name,pattern,subPattern,expected`. `expected` is the ND difficulty ground truth and the sole basis for the ACC metric. |
| `signicials_bench.csv` | **A second, independent scale**. Columns: `path,name,pattern,subPattern,expectedinsignicial`. Each chart is rated by Signicial on his own difficulty scale, which is **not the same system as ND**. Cross-reference only — **never mixed with `uuzs_bench.csv`**. Source: Signicial's [Discord server](https://discord.gg/R8EpKdTUK2) (`Dan: Signicial's Courses (v1)` → `#internal-diff-list`). |
| `course/` `jack/` `ln/` `speed/` `stamina/` `tech/` `unsigned/` | Chart files grouped by `pattern`. |

The original `.osz` archives are **not distributed** with the repository (their contents are already extracted into the `.osu` files above, and some exceed hosting size limits).

## 样本 OD 统一说明 / Normalized OverallDifficulty

中文：为保证基准公平性，被 `uuzs_bench.csv` 引用的谱面已按难度（`expected` 列，ND 值）统一其 `OverallDifficulty`（判定宽度），避免文件内遗留的杂乱 OD 干扰读取该字段的算法评级：

- 非 LN 谱面：ND ≤ 0.5 → OD 7；≤ 3.5 → OD 7.5；≤ 6.5 → OD 8；≤ 10.5 → OD 8.5；≤ 16.5 → OD 9；> 16.5 → OD 9.2
- LN 谱面：ND ≤ 13.5 → OD 8；> 13.5 → OD 8.5

分档边界值归入下方档位（10.5 归到 8.5 这一侧；与 Mixed 估算器 RC 难度格式的边界归属行为一致）。本基准考察的是键型/倍速强度，与文件的 OD 字段无关。

English: For benchmark fairness, the `OverallDifficulty` of all maps referenced by `uuzs_bench.csv` has been normalized by difficulty (ND = the `expected` column), so that leftover OD values in the files cannot mislead algorithms that read this field:

- Non-LN maps: ND ≤ 0.5 → OD 7; ≤ 3.5 → 7.5; ≤ 6.5 → 8; ≤ 10.5 → 8.5; ≤ 16.5 → 9; > 16.5 → 9.2
- LN maps: ND ≤ 13.5 → OD 8; > 13.5 → OD 8.5

Boundary values fall to the lower tier (e.g. 10.5 → the 8.5 side), matching the Mixed estimator's RC-difficulty boundary behaviour. This benchmark evaluates pattern/rate difficulty, not the file's OD field.

## 样本数据修复记录 / Chart Data Fixes

中文：除 OD 归一化外，为了防止原谱内明显的文件错误导致严格解析器直接拒测，对以下谱面做过最小化修复（不改变实际游玩难度与键型结构）：

- **2026-12-28 · 同轨同刻重复键去重**：
  - `4k/course/Various Artists - Chordjack Stellar Dan (Makise_c) [Stellar - I].osu`：删除第 4 轨（`x=448`）两处完全重复的 tap 行（原第 `8008/8009` 行 @ `465239ms`，原第 `8067/8071` 行 @ `467590ms`；行数 `9666 → 9664`）。该错误会导致 Treestar V5 等严格校验解析器报 `duplicate press in same lane at same time` 并拒测。
  - 全库检查另发现 3 张谱面含零长度 LN（`end_time <= start_time`，共 42 个物件），**暂保持原样未修改**。

English: In addition to OD normalization, minimal fixes have been applied where obvious chart-file defects would cause strict parsers to reject the file outright (without altering actual playable difficulty or pattern structure):

- **2026-12-28 · Duplicate same-lane, same-timestamp note removal**:
  - `4k/course/Various Artists - Chordjack Stellar Dan (Makise_c) [Stellar - I].osu`: removed two exact duplicate tap lines in lane 4 (`x=448`): original lines `8008/8009` at `465239ms` and `8067/8071` at `467590ms` (`9666 → 9664` lines). These duplicates triggered `duplicate press in same lane at same time` rejections in strict parsers such as Treestar V5.
  - A full-corpus scan also found 42 zero-length LNs (`end_time <= start_time`) across 3 course charts; those were **intentionally left unmodified**.
