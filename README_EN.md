# CAB-VA: Consistency and Accuracy Bench for VSRG Algorithm

**A standardized consistency & accuracy benchmark for vertical-scrolling rhythm game difficulty algorithms**

**中文版**: [README.md](./README.md)

CAB-VA is a standardized black-box benchmarking framework for difficulty rating algorithms in vertical-scrolling rhythm games (VSRG, currently focused on osu!mania 4K). Comparable to ARC-AGI-2 in the AI world, it throws difficulty algorithms into a "harsh crucible" of rate scaling, micro-noise and temporal edge cases, systematically exposing four classes of counter-intuitive flaws:

- **Rate Inversion**: at higher rates the physical demands grow, yet the algorithm's output drops instead;
- **Cliffing**: hard thresholds make difficulty leap or crash under tiny perturbations;
- **Jitter Sensitivity**: a few milliseconds of timing offset cause wild rating swings;
- **Short LN Inflation**: 20ms–100ms short LNs are treated as full-length holds, causing inflation.

## Why CAB-VA (A Word from the Author)

Mania difficulty algorithms are multiplying fast these days — no longer limited to developer-led projects like MSD or [Interlude](https://github.com/YAVSRG/Interlude), or long-labored reworks like [SunnyXXY Rework](https://github.com/sunnyxxy/Star-Rating-Rebirth) that take years to forge. Many more targeted, faster-iterating algorithms such as [Companella](https://github.com/leyna64/companella), [Daniel](https://github.com/TheBagelOfMan/Daniel) and [ISOR](https://github.com/acarranzao1a-png/Dan-Overlay) are now springing up.

Training approaches are expanding too — no longer just building "secondary algorithms" with linear models or decision trees fit to a training set. Arily ([Arily](https://github.com/arily)), the owner of the ppy.sb server, pioneered a surprisingly solid pp system built from a mountain of replays, and more players will likely follow that path. A flourishing scene, everything blooming at once…

The community is increasingly hungry for a more authoritative way to show just how badass their algorithm is.

So here it is — Consistency and Accuracy Bench for VSRG Algorithm, CAB-VA for short — fumbled into the world by yours truly, a retired, invisible small-timer. Call it whatever you like.

> **Note**: Please don't act like certain LLMs and just hammer this benchmark with decision trees to farm a high score. That's textbook overfitting, and you'll never get your algorithm back into shape afterwards.
The composite score (CAB-Score) reflects an algorithm's overall engineering robustness; for everyday players, just looking at which algorithm has a higher **ISACC** is all you need.
Inclusion is purely up to mood; PRs are welcome if this blows up.

*The rest of this document was mostly written by AI. Bear with it.*

## Quick Start

Requirements: Python 3.10+ (numpy / scipy / pandas / matplotlib / rich / PyYAML).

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

`quick` is a stratified development run (tens of seconds); `standard` uses all 1106 charts for ACC, up to 300 stratified charts for perturbation tests, and a separate 33-chart dan-course probe for SP. Full protocol, registry format and concurrency guidance: [Guide §2](CAB_VA_USAGE_GUIDE_EN.md#2-quick-start) and [§5](CAB_VA_USAGE_GUIDE_EN.md#5-algorithm-integration-protocol).

## Evaluation Dimensions (ACC backbone + five multiplicative discounts)

| Dimension | Discount β | Key metrics |
| :--- | :---: | :--- |
| Ground-Truth Accuracy (ACC) | **backbone** | **Two-marginal balanced ND-RMSE** (sub-pattern marginal × difficulty-band marginal, 50/50), MAE, Spearman ρ, within-tier dispersion (WTD); includes the structural-inversion penalty and the **pattern-coverage discount** (refused patterns cost their weight) |
| Anti-Rate-Inversion (AIN) | 15% | Monotonicity under 1.0x–2.0x rate scaling |
| Anti-Short-LN Inflation (ASLN) | 15% | 49–59 ms short-LN injection; **equivalent-rate deviation** (target r\* ≈ 1.0, symmetric) + **continuous Hold-Off gate** (LN-blind / brute-force tap stripping gated to 0) |
| Local Continuity (CT) | 10% | High-density micro-stepping + local Lipschitz cliff detection |
| Computation Speed (SP) | 5% | Same-session ratio vs MinaCalc-0.72.3 (33 dan-course probe, serial; anchored Hill curve: **the baseline itself scores 90**, full marks would need zero elapsed time and are unreachable, while beating the reference still earns points) |
| Anti-Jitter (AJ) | 5% | **OD-adaptive microscopic jitter** (9–11ms within hit window) + **intra-window arrangement sensitivity probe gate** (penalising brute-force density algorithms) |

> **Total = ACC backbone × per-dimension discounts** (multiplicative, not a weighted average): $\text{Total} = \text{ACC}\times\prod_i\left[1-\beta_i\left(1-\frac{s_i}{100}\right)\right]$.
> β, the inversion penalty and the sub-tier rule: see [Guide §1](CAB_VA_USAGE_GUIDE_EN.md#1-system-overview-evaluation-system).

## Cross-Algorithm Scoreboard

The table below is the **standard-mode, all-range** cross-benchmark: **21 algorithms** (`osu!mania (pre-#24109)` built from tag 2023.815.0, `osu!mania (holds-fix)` an LN-fix branch), all evaluated over the same **1106-beatmap** dataset, so the rows are directly comparable; even where an algorithm has a narrower official design domain (Daniel, for instance), standard mode applies no dataset trimming.

Again, the composite scores are for horizontal reference only — **ISACC is the metric that truly matters**. Also worth noting: many of these **projects** do far more than rating one difficulty number, bundling plenty of genuinely useful features — Companella's practice-chart generator, for instance, which I used myself back when I was still playing. The rating algorithm is only one part of what these projects offer.

> Dataset snapshot, ISACC derivation, the † mark and "Scope": see [Guide §1.9](CAB_VA_USAGE_GUIDE_EN.md#19-scoreboard-conventions-the-notes-behind-the-readme-tables).

Abbreviations: **ACC** Ground-Truth Accuracy, **ISACC** In-Scope Accuracy, **SCP** Scope, **AIN** Anti-Rate-Inversion, **ASLN** Anti-Short-LN Inflation, **CT** Local Continuity, **SP** Computation Speed, **AJ** Anti-Jitter.

| Algorithm | CAB Score | Accuracy<br>(ACC) | In-Scope Accuracy<br>(ISACC) | Scope<br>(SCP) | Anti-Inversion<br>(AIN) | Anti-Short-LN<br>(ASLN) | Continuity<br>(CT) | SP | Anti-Jitter<br>(AJ) |
| :--- | :---: | :---: | :---: | :--- | :---: | :---: | :---: | :---: | :---: |
| [xdc1](https://github.com/TheBagelOfMan/xdc1) | **76.03** | **85.27** | 94.44 | Excl. LN; ND ≥ 10.5 | **100.00** | 53.86 | **100.00** | 74.86 | 40.32 |
| [Arily](https://github.com/ppy-sb/rosu-pp) | 74.75 | 81.56 | — | — | 99.82 | 57.07 | **100.00** | 81.27 | 78.22 |
| [Star-Rating-Rebirth](https://github.com/sunnyxxy/Star-Rating-Rebirth) | 73.08 | 81.64 | — | — | **100.00** | 57.18 | **100.00** | 33.84 | **78.53** |
| [Enissay-Experimental](https://github.com/EnissayDev/osu/tree/mania-rework-experimental) | 72.49 | 75.86 | — | — | **100.00** | 94.79 | **100.00** | 70.46 | 55.11 |
| [Enissay-Test](https://github.com/EnissayDev/osu/tree/enissay-mania-sr-rework-test) | 71.86 | 76.10 | — | — | **100.00** | 95.44 | **100.00** | 68.98 | 31.51 |
| [Koishi](https://github.com/AquaStoneLZS/Koishi) † | 61.33 | 77.04 | **98.63** | Excl. LN; 11 ≤ ND < 17 | 87.55 | 0.00 | 92.16 | 58.53 | 64.48 |
| [Mixed](https://github.com/LeoBlackMT/osumania_map_analyser) | 58.49 | 77.40 | 95.11 | Excl. LN; 11 ≤ ND < 17 | 53.55 | 46.43 | 18.79 | 54.73 | 67.01 |
| [ISOR](https://github.com/acarranzao1a-png/Dan-Overlay) | 57.08 | 69.69 | 98.60 | Excl. LN; 10.5 ≤ ND ≤ 16.5 | 90.54 | 38.19 | 60.68 | 46.64 | 58.70 |
| [osu-star-web (Treestar)](https://github.com/sky2002/osu-star-web) | 56.41 | 73.24 | — | — | 72.85 | 21.94 | 81.63 | 19.48 | 30.61 |
| [Daniel](https://github.com/TheBagelOfMan/Daniel) | 55.28 | 67.51 | 91.43 | Excl. LN; ND ≥ 10.5 | **100.00** | 0.00 | **100.00** | 52.33 | 73.89 |
| [MinaCalc-0.70.0](https://github.com/etternagame/etterna) | 47.54 | 57.74 | 76.97 | Excl. LN, jack | 97.47 | 0.00 | 98.70 | 86.90 | 60.02 |
| [MinaCalc-0.68.0](https://github.com/etternagame/etterna) | 46.86 | 60.15 | 83.68 | Excl. LN, jack | 86.87 | 0.00 | 72.64 | **91.30** | 30.69 |
| [osu!mania (holds-fix)](https://github.com/molneya/osu/tree/holds-fix) | 44.86 | 52.21 | — | — | **100.00** | 41.43 | **100.00** | 73.49 | 9.36 |
| [YAVSRG-Interlude](https://github.com/YAVSRG/Interlude) | 43.65 | 53.55 | — | — | **100.00** | 0.00 | **100.00** | 87.21 | 30.50 |
| [MinaCalc-0.72.3](https://github.com/etternagame/etterna) | 42.22 | 53.61 | 78.67 | Excl. LN, jack | 73.92 | 0.00 | 98.40 | 89.99 | 41.17 |
| [osu!lazer (Official)](https://github.com/ppy/osu) | 41.98 | 49.36 | — | — | **100.00** | 33.97 | **100.00** | 75.11 | 11.56 |
| [Companella](https://github.com/leyna64/companella) | 41.54 | 57.18 | 88.26 | Excl. LN; 2 < ND < 15 | 27.00 | 52.47 | 7.79 | 69.05 | 65.66 |
| [MinaCalc-0.74.0](https://github.com/etternagame/etterna) | 39.20 | 50.93 | 80.09 | Excl. LN, jack | 58.75 | 0.00 | 90.86 | 90.19 | 57.79 |
| [osu!mania (pre-#24109)](https://github.com/ppy/osu) | 36.95 | 44.59 | — | — | **100.00** | 19.71 | **100.00** | 73.57 | 9.68 |
| [Quaver](https://github.com/Quaver/Quaver) | 30.33 | 33.80 | — | — | 66.30 | **96.06** | 76.36 | 84.67 | 62.47 |
| [MinaCalc-0.75.0](https://github.com/etternagame/etterna) | 29.55 | 38.14 | 80.45 | Excl. LN, jack | 60.45 | 0.00 | 95.06 | 89.91 | 57.46 |

> **†** = the model refuses LN charts outright; its ACC is scaled by the **pattern-coverage discount** (see [§1.10.4](CAB_VA_USAGE_GUIDE_EN.md#1104-pattern-coverage-discount-2026-12-04)), so the row is directly comparable after that correction. † now only flags that refusals happen. `pre-#24109` is built from tag `2023.815.0`, `holds-fix` is an LN-fix branch. See [§1.9.2](CAB_VA_USAGE_GUIDE_EN.md#192-algorithms-that-refuse-ln-the-mark).

### Raw metrics (pre-normalisation)

> Raw measurements behind the six dimensions, **not used for scoring** — verification only; ↓ = lower is better, ↑ = higher is better. Column definitions: [§1.9.4](CAB_VA_USAGE_GUIDE_EN.md#194-columns-of-the-raw-metrics-table).

| Algorithm | ND-RMSE ↓ | MAE ↓ | Spearman ρ ↑ | Inversion idx ↓ | ITR % (diagnostic) | Short-LN RMSE ↓ | Roughness ↓ | Speed ms/s ↓ | Jitter RMSE ↓ |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Algorithm | ND-RMSE ↓ | MAE ↓ | Spearman ρ ↑ | Inversion idx ↓ | ITR % (diagnostic) | Short-LN RMSE ↓ | Roughness ↓ | Speed ms/s ↓ | Jitter RMSE ↓ |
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

### Evaluated Algorithms and Authors

| Algorithm | Author / Maintainer | Repository Link |
| :--- | :--- | :--- |
| **xdc1** | [TheBagelOfMan](https://github.com/TheBagelOfMan) | [TheBagelOfMan/xdc1](https://github.com/TheBagelOfMan/xdc1) |
| **Arily** | [arily](https://github.com/arily) | [ppy-sb/rosu-pp](https://github.com/ppy-sb/rosu-pp) |
| **Star-Rating-Rebirth** | [[Crz]sunnyxxy](https://github.com/sunnyxxy) (Rust port: [TuRou](https://github.com/TrueRou)) | [sunnyxxy/Star-Rating-Rebirth](https://github.com/sunnyxxy/Star-Rating-Rebirth) |
| **Enissay-Experimental** | [Enissay](https://github.com/EnissayDev) (`mania-rework-experimental` branch) | [EnissayDev/osu](https://github.com/EnissayDev/osu/tree/mania-rework-experimental) |
| **Enissay-Test** | [Enissay](https://github.com/EnissayDev) (`enissay-mania-sr-rework-test` branch) | [EnissayDev/osu](https://github.com/EnissayDev/osu/tree/enissay-mania-sr-rework-test) |
| **Koishi** | [AquaStoneLZS](https://github.com/AquaStoneLZS) (formerly AquaCrest) | [AquaStoneLZS/Koishi](https://github.com/AquaStoneLZS/Koishi) |
| **Mixed** | [Leo_Black (LeoBlackMT)](https://github.com/LeoBlackMT) | [LeoBlackMT/osumania_map_analyser](https://github.com/LeoBlackMT/osumania_map_analyser) |
| **ISOR** | [acarranzao1a-png](https://github.com/acarranzao1a-png) | [acarranzao1a-png/Dan-Overlay](https://github.com/acarranzao1a-png/Dan-Overlay) |
| **osu-star-web (Treestar)** | [sky2002](https://github.com/sky2002) | [sky2002/osu-star-web](https://github.com/sky2002/osu-star-web) |
| **Daniel** | [TheBagelOfMan](https://github.com/TheBagelOfMan) | [TheBagelOfMan/Daniel](https://github.com/TheBagelOfMan/Daniel) |
| **MinaCalc-0.70.0** | [etternagame](https://github.com/etternagame) | [etternagame/etterna](https://github.com/etternagame/etterna) |
| **MinaCalc-0.68.0** | [etternagame](https://github.com/etternagame) | [etternagame/etterna](https://github.com/etternagame/etterna) |
| **osu!mania (holds-fix)** | [molneya](https://github.com/molneya) (LN fix branch) | [molneya/osu](https://github.com/molneya/osu/tree/holds-fix) |
| **YAVSRG-Interlude** | [YAVSRG Team / kbackend](https://github.com/YAVSRG) | [YAVSRG/Interlude](https://github.com/YAVSRG/Interlude) |
| **MinaCalc-0.72.3** | [etternagame](https://github.com/etternagame) | [etternagame/etterna](https://github.com/etternagame/etterna) |
| **osu!lazer (Official)** | [ppy / osu! team](https://github.com/ppy) | [ppy/osu](https://github.com/ppy/osu) |
| **Companella** | [Leyna (leyna64)](https://github.com/leyna64) | [leyna64/companella](https://github.com/leyna64/companella) |
| **MinaCalc-0.74.0** | [etternagame](https://github.com/etternagame) | [etternagame/etterna](https://github.com/etternagame/etterna) |
| **osu!mania (pre-#24109)** | [ppy / osu! team](https://github.com/ppy) (tag 2023.815.0) | [ppy/osu](https://github.com/ppy/osu) |
| **Quaver** | [Quaver team](https://github.com/Quaver) (Keys difficulty processor v0.0.5) | [Quaver/Quaver.API](https://github.com/Quaver/Quaver.API) |
| **MinaCalc-0.75.0** | [etternagame](https://github.com/etternagame) | [etternagame/etterna](https://github.com/etternagame/etterna) |

### Per-Algorithm Domain Strengths

Each algorithm's pattern strengths and weaknesses over the **all-range tier** are as follows (verdict rules in "Domain Fitness Profile"; ratio = pattern RMSE / median of per-pattern RMSE, lower is better; `—` means under-sampled or not judged):

| Algorithm | Strength | Adequate | Weakness |
| :--- | :--- | :--- | :--- |
| xdc1 | jack (0.79x)、stamina (0.75x)、tech (0.77x) | speed (1.00x) | ln (2.37x)、course (1.62x) |
| Arily | speed (0.74x)、stamina (0.72x) | jack (1.16x)、course (1.00x) | tech (1.32x)、ln (1.40x) |
| Star-Rating-Rebirth | speed (0.75x)、stamina (0.75x) | jack (1.17x)、course (1.00x) | tech (1.35x)、ln (1.36x) |
| Enissay-Experimental | stamina (0.75x) | jack (1.05x)、speed (1.06x)、tech (1.00x)、course (0.92x) | ln (1.82x) |
| Enissay-Test | — | speed (0.90x)、stamina (1.12x)、tech (1.00x)、course (0.87x) | jack (1.59x)、ln (1.59x) |
| Koishi | stamina (0.64x) | jack (0.92x)、speed (0.98x)、tech (1.02x)、course (1.18x) | — |
| Mixed | jack (0.73x)、stamina (0.47x) | speed (0.84x)、tech (1.00x) | ln (1.83x)、course (1.28x) |
| ISOR | jack (0.70x) | speed (1.00x)、stamina (0.91x)、tech (0.81x) | ln (7.87x)、course (3.05x) |
| osu-star-web (Treestar) | speed (0.77x)、stamina (0.67x) | jack (1.19x)、tech (0.91x)、course (1.00x) | ln (1.53x) |
| Daniel | jack (0.73x)、tech (0.65x) | speed (0.80x)、stamina (1.00x) | ln (4.14x)、course (1.48x) |
| MinaCalc-0.70.0 | — | jack (0.83x)、speed (0.85x)、tech (0.85x) | stamina (1.29x)、ln (3.90x)、course (1.25x) |
| MinaCalc-0.68.0 | — | jack (1.00x)、speed (0.91x)、stamina (0.99x)、tech (1.12x) | ln (4.51x)、course (1.52x) |
| osu!mania (holds-fix) | jack (0.68x)、stamina (0.69x) | speed (1.00x)、tech (1.11x)、ln (1.15x) | course (1.21x) |
| YAVSRG-Interlude | jack (0.79x) | speed (0.93x)、stamina (1.00x)、tech (1.13x) | ln (4.01x)、course (1.55x) |
| MinaCalc-0.72.3 | — | jack (1.00x)、speed (0.91x)、stamina (1.17x)、tech (0.94x) | ln (3.75x)、course (1.35x) |
| osu!lazer (Official) | jack (0.65x)、stamina (0.67x) | speed (1.00x)、tech (1.11x) | ln (1.21x)、course (1.29x) |
| Companella | stamina (0.56x) | jack (1.08x)、speed (0.82x)、tech (1.02x)、ln (1.00x)、course (1.00x) | — |
| MinaCalc-0.74.0 | speed (0.74x)、tech (0.73x) | jack (1.12x)、stamina (1.00x)、course (1.07x) | ln (3.00x) |
| osu!mania (pre-#24109) | jack (0.59x)、stamina (0.59x) | speed (1.00x)、tech (1.07x) | ln (1.86x)、course (1.59x) |
| Quaver | tech (0.66x) | stamina (0.89x)、course (1.00x) | jack (1.65x)、speed (1.30x)、ln (2.31x) |
| MinaCalc-0.75.0 | — | speed (0.85x)、stamina (1.00x)、tech (0.81x)、course (1.00x) | jack (1.21x)、ln (2.46x) |

> **Common observation**: 20 of 21 algorithms are weakest at LN; dan courses are below par for 11; every algorithm holds `tech`.

### Domain Fitness Profile

The accuracy dimension is always computed over the **full dataset** and is never narrowed by filters. So that reports can still state *which domains an algorithm handles well and which it does not*, every report carries a **programmatically derived** domain-fitness profile — computed entirely from data, with no human-written prose, so it stays maintainable over time:

| `ratio = pattern RMSE / median of per-pattern RMSE` | Verdict |
| :---: | :---: |
| ≤ 0.80 | **Strength** |
| 0.80 – 1.20 | **Adequate** |
| > 1.20 | **Weakness** |
| sample count < 20 | Under-sampled (not judged) |

The profile is emitted into the "Pattern-Stratified Breakdown" table of the Markdown report (with sample counts, baseline ratio and verdict) and into the `domain_profile` field of the JSON.

### Difficulty Tiers (4-tier slicing)

| Tier | Range | Dimensions |
| :--- | :---: | :--- |
| All Range | ≥ -2.5 | All 6 dimensions |
| Number Dan | [-2.5, 10.5) | Static 3 (ACC / ASLN / AJ) |
| Greek Dan | [10.5, 15.5] | Static 3 |
| Inhuman Dan | > 15.5 | Static 3 |

### Cross-Scale Calibration

**ND** is short for **Numeric Difficulty** — the continuous difficulty scale that expresses Greek-letter dan tiers (Alpha 11.0, Beta 12.0, …, Theta 18.0) as numeric values. It is the default ground-truth scale of this benchmark.

Non-ND-scale algorithms (e.g. Star Rating, MSD) are mapped into ND space via **cohort centroid anchoring + weighted isotonic regression (PAVA)**, so that calibrated RMSE is computed uniformly — with macro-tier inversion violations faithfully recorded.

### ACC Metric: Two-Marginal Balance (sub-pattern 50% + difficulty-band 50%)

The RMSE sub-score of the ACC dimension blends **two marginals** at equal weight:

| Marginal | The question it answers | How it buckets |
| :--- | :--- | :--- |
| **Sub-pattern** | Can it tell `high chordjack` from `anchor chordjack`? | Fixed pattern weights × within-pattern 3:1 (the original rule) |
| **Difficulty band** | Does it put a 13.x chart at 13.x? | 1.0-wide ND bands from −2.5, weighted by chart count |

$$\text{RMSE}_{scored} = 0.5 \times \text{RMSE}_{subpattern} + 0.5 \times \text{RMSE}_{segment}$$

**Why half each**: the two marginals are projections of the same error distribution — ordering patterns correctly does not imply the absolute level is right, and vice versa. They are **not independent evidence** (one defect raises both), so they are blended rather than summed; and **nothing a priori** says one view matters more, hence equal weight.

**Why no extra normalisation**: both are RMSE in ND units, and across the 21 runs their ratio sits at **0.89–1.18** — the same order of magnitude, so a plain blend cannot skew the result.

The sub-pattern marginal follows the original rule —

$$\text{RMSE}_{balanced} = \sum_{f} w_f \cdot \frac{\sum_{i \in f} r_i \cdot \text{RMSE}_{f,i}}{\sum_{i \in f} r_i}, \quad w = \{\text{jack } 0.20,\ \text{speed } 0.20,\ \text{stamina } 0.20,\ \text{tech } 0.20,\ \text{ln } 0.15,\ \text{course } 0.05,\ \text{unsigned } 0.05\}$$

Inside a pattern, every classified sub-pattern counts **3** and the `Unsigned` catch-all counts **1** ("classified : unsigned = 3 : 1"), re-normalised over the buckets actually present — e.g. for tech: `stream tech : jack tech : mix tech : Unsigned = 3 : 3 : 3 : 1`. The pattern weight therefore cannot be silently rewritten by "how many buckets a pattern happens to have", and each sub-pattern's contribution no longer depends on how many maps the library holds.

Both levels are a **weight-normalised arithmetic mean** of RMSEs.

The global RMSE is a sample-count-weighted aggregate, so the sample distribution steers the score directly: a pattern with many maps (e.g. `jack`, 219) has its error amplified, while a pattern with few maps (e.g. `unsigned`, just 12) barely moves the total no matter how badly an algorithm fails on it. With **fixed pattern + sub-pattern weights**, each bucket contributes independently of how many maps the sample library happens to contain — removing the "farm the large-sample pattern" loophole and giving small-sample buckets the attention they deserve.

> The weight of the `unsigned` catch-all bucket: [§1.9.5](CAB_VA_USAGE_GUIDE_EN.md#195-weight-of-the-catch-all-bucket).

## Black-Box Integration

The benchmark does two things: it hands the algorithm the path of a `.osu` beatmap, and reads one number back from stdout. Any language plugs in without touching the benchmark:

```text
Benchmark → Algorithm: /path/to/beatmap.osu (command-line argument)
Algorithm → Benchmark: 14.852000 (a single number, or {"difficulty": 14.852})
```

```bash
# Point it at a command
./cab_run.sh run --cmd "python3 my_algo.py {input}" --mode quick

# Or register the algorithm once and call it by name
./cab_run.sh run --algorithm myalgo --mode standard
```

Protocol details, the persistent-server mode and the registry format: [Guide §5](CAB_VA_USAGE_GUIDE_EN.md#5-algorithm-integration-protocol).

```bash
# Run unit tests
pytest
```

## Repository Layout

```text
cab/                # Core benchmark package
├── parser/         # .osu parser and uuzs_bench.csv ground-truth loader
├── mutator/        # Rate scaling / Gaussian jitter / short-LN injection / HO probe
├── adapter/        # Algorithm adapters (CLI / stdio / built-in bridges)
├── metrics/        # Six-dimension metrics and isotonic calibration engine
├── runner/         # Multi-tier scheduling, filtering and multiprocessing
└── report/         # Markdown / JSON / charts / console reports + domain fitness profile
samples/4k/         # 4K sample set (1106 beatmaps + uuzs_bench.csv ground truth, shipped with the repo)
tests/              # Unit tests
```

Pattern categories in the sample set: jack, ln, speed, stamina, tech, plus a course (dan course) directory and an `unsigned` directory for unclassified beginner-tier singles (pattern recorded as `Unsigned`).

## Outputs

Each run writes into the output directory (default `results/`):

- `CAB_MULTI_TIER_SUMMARY.md`: cross-tier comparison report (with a domain-fitness profile per tier);
- `CAB_BENCHMARK_REPORT.md`: detailed all-range report (with pattern breakdown and domain-fitness profile);
- `cab_multi_tier_summary.json` / `cab_benchmark_result.json`: machine-readable results (with `domain_profile`);
- `predictions.csv`: per-map prediction breakdown (written by default; includes the three declared-scope columns — see Usage Guide §6.3);
- diagnostic charts: radar chart, calibration curve, inversion profiles, tier comparison.

## Acknowledgements

Part of the chart-difficulty ground truth was contributed by:

| Contributor | Contribution |
| :--- | :--- |
| [renzhekill](https://osu.ppy.sh/users/24530137) | Difficulties for part of the number-dan **jack** charts |
| [WLlk2](https://osu.ppy.sh/users/24038353) | Difficulties for part of the charts |
| [YuLuoX](https://osu.ppy.sh/users/36113882) | Difficulties for part of the **speed** and **tech** charts |

## Documents

- [Usage & Debugging Guide](./CAB_VA_USAGE_GUIDE_EN.md)
