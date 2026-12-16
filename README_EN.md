# CAB-VA: Consistency and Accuracy Bench for VSRG Algorithm

**A standardized consistency & accuracy benchmark for vertical-scrolling rhythm game difficulty algorithms (`cab`)**

**中文版**: [README.md](./README.md)

> **Interactive Leaderboard & 6D Diagnostics Site**: **[https://inuiyumegan.github.io/consistency_and_accuracy_bench_for_vsrg_algorithm/](https://inuiyumegan.github.io/consistency_and_accuracy_bench_for_vsrg_algorithm/)**
> The cross-algorithm leaderboard (`LEADERBOARD`, covering all **43** evaluated algorithms/versions), raw metrics & domain-fitness profiles, all **1444** RC charts physical-structure calibration landscape (`ACC`), rate-inversion phase maps (`AIN`), short-LN & hold-cliff analysis (`ASLN`), local continuity impulse maps (`CT`), dan-course compute benchmarks (`SP`), and micro-jitter / arrangement gate diagnostics (`AJ`) are hosted on the GitHub Pages site. This README focuses on benchmark methodology and local usage.

---

CAB-VA is a standardized black-box benchmarking framework for difficulty rating algorithms in vertical-scrolling rhythm games (VSRG, currently focused on osu!mania 4K). Using community-calibrated ground truth and high-intensity physical perturbation probes, it systematically exposes four classes of counter-intuitive flaws:

- **Rate Inversion**: at higher rates the physical demands grow, yet the algorithm's output drops instead;
- **Cliffing**: hard thresholds make difficulty leap or crash under tiny perturbations;
- **Jitter Sensitivity**: a few milliseconds of timing offset cause wild rating swings;
- **Short LN Inflation**: 49–59 ms short LNs are treated as full-length holds, causing inflation.

## Why CAB-VA (A Word from the Author)

Mania difficulty algorithms are multiplying fast these days — no longer limited to developer-led projects like MSD or [Interlude](https://github.com/YAVSRG/Interlude), or long-labored reworks like [SunnyXXY Rework](https://github.com/sunnyxxy/Star-Rating-Rebirth) that take years to forge. Many more targeted, faster-iterating algorithms such as [Companella](https://github.com/leyna64/companella), [Daniel](https://github.com/TheBagelOfMan/Daniel) and [ISOR](https://github.com/acarranzao1a-png/Dan-Overlay) are now springing up.

Training approaches are expanding too — no longer just building "secondary algorithms" with linear models or decision trees fit to a training set. Arily ([Arily](https://github.com/arily)), the owner of the ppy.sb server, pioneered a surprisingly solid pp system built from a mountain of replays, and more players will likely follow that path. A flourishing scene, everything blooming at once…

The community is increasingly hungry for a more authoritative way to show just how badass their algorithm is.

So here it is — Consistency and Accuracy Bench for VSRG Algorithm, CAB-VA for short — fumbled into the world by yours truly, a retired, invisible small-timer. Call it whatever you like.

> **Note**: Please don't act like certain LLMs and just hammer this benchmark with decision trees to farm a high score. That's textbook overfitting, and you'll never get your algorithm back into shape afterwards.
> The composite score (CAB-Score) reflects an algorithm's overall engineering robustness; for everyday players, just looking at which algorithm has a higher **ISACC** is all you need.
> Inclusion is purely up to mood; PRs are welcome if this blows up.

*The rest of this document was mostly written by AI. Bear with it.*

## Interactive Leaderboard & Visualization Platform

All latest cross-algorithm results and diagnostic charts are maintained on the **[CAB-VA Interactive Site](https://inuiyumegan.github.io/consistency_and_accuracy_bench_for_vsrg_algorithm/)** (deployed from [`site/`](./site/)):

- **Leaderboard (`LEADERBOARD`)**: all **43** evaluated algorithms/versions (grouped by family & release) with `CAB Score`, `ACC`, `ISACC`, `SCP` declared scope, `AIN`, `ASLN`, `CT`, `SP`, `AJ`, raw pre-normalization metrics, per-pattern domain-fitness profiles, and source repository/commit tracking.
- **6D Diagnostic Maps (`ACC / AIN / ASLN / CT / SP / AJ`)**: switch across families and versions to inspect per-chart prediction residuals, rate-inversion phase diagrams, short-LN equivalent rate offsets, local impulse cliffs, and dan-course compute speed multipliers.

## Quick Start

Requirements: Python 3.10+ (`numpy` / `scipy` / `pandas` / `matplotlib` / `rich` / `PyYAML`).

```bash
# Install
pip install -e .

# Show all options
./cab_run.sh run --help
```

The benchmark ships without any algorithm. Point it at one in either way:

```bash
# Option 1: give it a command ({input} is replaced by the chart path)
./cab_run.sh run --cmd "./my_algorithm --file {input}" --mode quick --output-dir results_quick

# Option 2: register it in ~/.config/cab/algorithms.yaml, then call it by name
./cab_run.sh run --algorithm myalgo --mode standard --output-dir results_myalgo_standard
```

`quick` is a stratified development run (tens of seconds); `standard` uses all **1735** charts for ACC, a pinned stratified perturbation probe manifest, and a separate **33-chart** dan-course probe for SP. Full protocol, registry format and concurrency guidance: [Guide §2](CAB_VA_USAGE_GUIDE_EN.md#2-quick-start) and [§5](CAB_VA_USAGE_GUIDE_EN.md#5-algorithm-integration-protocol).

## Evaluation Methodology

### 1. Six-Dimension Architecture (ACC backbone + five multiplicative discounts)

| Dimension | Discount β | Key metrics |
| :--- | :---: | :--- |
| Ground-Truth Accuracy (ACC) | **backbone** | **Two-marginal balanced ND-RMSE** (sub-pattern marginal × 1.0-ND capped difficulty-band marginal, 50/50), MAE, **capped-bucket weighted Spearman ρ**, within-tier dispersion (WTD); includes structural-inversion penalty and **pattern-coverage discount** (refused patterns cost their weight) |
| Anti-Rate-Inversion (AIN) | 15% | Monotonicity envelope violations under 1.0x–2.0x rate scaling (1 ms quantization tolerance) |
| Anti-Short-LN Inflation (ASLN) | 15% | 49–59 ms short-LN injection; **equivalent-rate deviation** (target r\* ≈ 1.0, symmetric) + **continuous Hold-Off gate** (LN-blind / brute-force tap stripping gated to 0) |
| Local Continuity (CT) | 10% | High-density micro-stepping + local Lipschitz cliff & roughness detection |
| Computation Speed (SP) | 5% | Same-machine serial timing ratio vs **MinaCalc 0.72.3** (33 dan-course probes; anchored Hill curve: **baseline = 90**, beating the baseline still earns extra points) |
| Anti-Jitter (AJ) | 5% | **OD-adaptive microscopic jitter** (9–11 ms within hit window) + **intra-window arrangement sensitivity gate** (penalizing permutation-blind density algorithms) |

$$\text{Total} = \text{ACC} \times \prod_{i}\left[1 - \beta_i\left(1 - \frac{s_i}{100}\right)\right]$$

### 2. Difficulty Tiers (4-tier slicing)

| Tier | Difficulty Range | Evaluated Dimensions |
| :--- | :---: | :--- |
| All Range | ≥ -2.5 | All 6 dimensions |
| Number Dan | [-2.5, 10.5) | Static 3 (ACC / ASLN / AJ) |
| Greek Dan | [10.5, 15.5] | Static 3 |
| Inhuman Dan | > 15.5 | Static 3 |

### 3. Cross-Scale Calibration & ACC Two-Marginal Balance

- **ND (Numeric Difficulty)**: expresses Greek-letter dan tiers (Alpha 11.0, Beta 12.0, …, Theta 18.0) on a continuous numeric scale as the benchmark's ground-truth space. Non-ND-scale algorithms (Star Rating, MSD, etc.) are mapped into ND space via **cohort centroid anchoring + weighted isotonic regression (PAVA)** so calibrated RMSE is computed uniformly while faithfully recording macro-tier inversions.
- **ACC Two-Marginal Balance & Capped Difficulty Bucketing**: blends the **sub-pattern marginal** (fixed pattern weights × within-pattern 3:1 rule) and the **difficulty-band marginal** (**1.0-wide ND buckets** starting at −2.5, with capped bucket weights $w_b = \min(n_b, 20)$) at 50/50:
  $$\text{RMSE}_{scored} = 0.5 \times \text{RMSE}_{subpattern} + 0.5 \times \text{RMSE}_{segment}$$
  **Spearman ρ** uses the same 1.0-ND capped bucket weights (each chart receives weight $w_b / n_b$) to compute bucket-weighted rank correlation, preventing densely sampled difficulty bands from dominating accuracy (full derivation in [Guide §1.10](CAB_VA_USAGE_GUIDE_EN.md#110-two-marginal-balance-full-derivation)).
- **Domain Fitness Profile**: accuracy is always computed over the full dataset, while per-pattern `ratio = pattern RMSE / median of per-pattern RMSE` classifies **Strength (≤ 0.80x)**, **Adequate (0.80–1.20x)**, and **Weakness (> 1.20x)** (unjudged when sample count < 20), surfaced in both reports and the interactive leaderboard.

## Black-Box Integration

The benchmark does two things: it hands the algorithm the path of a `.osu` beatmap, and reads one number back from stdout:

```text
Benchmark → Algorithm: /path/to/beatmap.osu (command-line argument)
Algorithm → Benchmark: 14.852000 (a single number, or {"difficulty": 14.852})
```

```bash
# Run unit tests
pytest
```

Protocol details, persistent-server mode, and registry format: [Guide §5](CAB_VA_USAGE_GUIDE_EN.md#5-algorithm-integration-protocol).

## Repository Layout

```text
cab/                # Core benchmark package
├── algorithms.py   # Algorithm registry: short name -> adapter (YAML-driven)
├── algorithms.yaml # Registry template (packaged empty by default)
├── parser/         # .osu parser and uuzs_bench.csv ground-truth loader
├── mutator/        # Rate scaling / Gaussian jitter / short-LN injection / HO probe
├── adapter/        # Adapter abstractions: CLI subprocess and in-process bridges
├── metrics/        # Six-dimension metrics and isotonic calibration engine
├── runner/         # Multi-tier scheduling, filtering and multiprocessing
└── report/         # Markdown / JSON / charts / console reports + domain fitness profile
samples/4k/         # 4K sample set (1735 beatmaps + uuzs_bench.csv ground truth, shipped with the repo)
site/               # GitHub Pages interactive leaderboard & 6D diagnostics site
scripts/            # Static site data builders (build_*.py)
tests/              # Unit tests
```

Pattern categories in the sample set: `jack`, `ln`, `speed`, `stamina`, `tech`, plus `course` (dan courses) and `unsigned` (unclassified beginner-tier singles, pattern recorded as `Unsigned`).

## Outputs

Each run writes into the output directory (default `results/`):

- `CAB_MULTI_TIER_SUMMARY.md`: cross-tier comparison report (with a domain-fitness profile per tier);
- `CAB_BENCHMARK_REPORT.md`: detailed all-range report (with pattern breakdown and domain-fitness profile);
- `cab_multi_tier_summary.json` / `cab_benchmark_result.json`: machine-readable results (with `domain_profile`);
- `predictions.csv`: per-map prediction breakdown (written by default; includes the three declared-scope columns — see [Guide §6.3](CAB_VA_USAGE_GUIDE_EN.md#63-per-map-predictions-and-declared-scope-filtering));
- diagnostic charts: radar chart, calibration curve, inversion profiles, tier comparison.

## Acknowledgements

Part of the chart-difficulty ground truth was contributed by:

| Contributor | Contribution |
| :--- | :--- |
| [renzhekill](https://osu.ppy.sh/users/24530137) | Difficulties for part of the number-dan **jack** charts |
| [WLlk2](https://osu.ppy.sh/users/24038353) | Difficulties for part of the charts |
| [YuLuoX](https://osu.ppy.sh/users/36113882) | Difficulties for part of the **speed** and **tech** charts |
| [Tsumikiyuzu](https://osu.ppy.sh/users/15288539) | Difficulties for many **delta** charts |
| [Hx032](https://osu.ppy.sh/users/11603156) | Difficulties for many **delta** charts |

## Documents

- [Interactive Leaderboard & 6D Diagnostics Site (GitHub Pages)](https://inuiyumegan.github.io/consistency_and_accuracy_bench_for_vsrg_algorithm/)
- [Usage & Debugging Guide](./CAB_VA_USAGE_GUIDE_EN.md)
