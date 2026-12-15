# CAB-VA: Consistency and Accuracy Bench for VSRG Algorithm — User & Debugging Guide

**中文版**: [CAB_VA_USAGE_GUIDE.md](./CAB_VA_USAGE_GUIDE.md)

---

## 1. System Overview & Evaluation System

CAB-VA is an industrial-grade, multi-dimensional quantitative benchmark framework for VSRG difficulty algorithms (osu!mania, Malody, BMS, Etterna, etc.). It covers six core dimensions (each scored out of 100; total 100):

1. **Dimension 1: Ground-Truth Accuracy & Calibration (score backbone)**
   - Checks rating accuracy against the benchmark map library: calibrated ND-RMSE, global MAE, capped-bucket weighted Spearman rank correlation ($\rho$), and within-tier dispersion (WTD).
   - **RMSE & $\rho$ metric**: the RMSE sub-score of the accuracy dimension blends **two marginals at 50/50** — the **sub-pattern marginal** (fixed pattern weights: jack/speed/stamina/tech 0.20 each, ln 0.15, course/unsigned 0.05 each; within each pattern classified buckets count 3 and `Unsigned` counts 1) and the **difficulty-band marginal** (**1.0-wide ND buckets** starting at −2.5 with capped bucket weight $w_b = \min(n_b, 20)$). **Spearman $\rho$** uses the same 1.0-ND capped bucket weights (each chart receives weight $w_b / n_b$) to compute weighted rank correlation. See §1.10.
   - **Sample rule**: includes marathon courses and dan-course sets (`/samples/4k/course`) plus regular single maps by default.
2. **Dimension 2: Anti-Rate-Inversion / Monotonicity (discount β 15%)**
   - Samples clock rates from 1.0x to 2.0x (a decimal ladder plus adaptive refinement of suspicious intervals) and checks that the difficulty output is **strictly non-decreasing**.
   - Two raw quantities: **inversion frequency IF** (share of rate steps that genuinely invert, weighted by rate span so adaptive refinement cannot inflate it by over-sampling one interval) and **inversion depth IDA** (the running-peak drawdown envelope $M(r)-D(r)$ integrated over rate with the normalised trapezoidal rule, hence invariant to grid step).
   - **Scored with rational decay, not exponential**, so the tail stays legible instead of collapsing to the floor:
     $$k = 25\,\text{IF} + 120\,\text{IDA}, \qquad S_{\text{AIN}} = \frac{100}{1 + 0.5k} \in [1, 100]$$
     The old $100\,e^{-k}$ was already at 10 points for $k=2.3$ and bottomed out at 0.05 for $k=7.6$, which reads like an arithmetic glitch. The rational form stays strictly monotonic (ranking unchanged) with a long tail, leaving the weakest algorithm at roughly 21 points.
   - **Noise handling**: 1 ms integer timestamp quantisation can flip the sign of a sub-1% step, so a relative/absolute double deadband is applied and a step must exceed the summed endpoint quantisation noise to count. Only the **speed-up domain** $r \ge 1.0$ is scored — otherwise "slowing down makes it easier" would masquerade as an inversion.
   - **Sample rule**: **strictly excludes `/samples/4k/course` and `/samples/4k/ln`**; physical clock transforms are applied only to rice-only single maps.
3. **Dimension 3: Anti-Short LN Release-Inflation Robustness (discount β 15%)**
   - Converts regular rice notes into **49.25–58.75 ms** short LNs (release LNs). The band is derived from OD 8.5's 300 hit window $[-15, +23]$ ms at 25%: $55 - 23 \times 0.25 = 49.25$, $55 + 15 \times 0.25 = 58.75$ — i.e. "player press peak 55 ms ± a quarter of the hit window".
   - **The ideal answer is "difficulty unchanged"**: an LN counts twice toward accuracy (head + tail) and its release window is wider than a tap's, so a 49–59 ms short LN requires no change in pressing habit — it is a free accuracy gift. Short-LN-ing a chart should therefore make it *slightly easier*, and any rise in the reading is a directional error.
   - **Equivalent-rate deviation scoring**: the post-injection reading is inverted into an equivalent clock rate $r^*$ ($r^* = 1.0$ means the reading did not move), penalised symmetrically:
     $$\text{ASLN}_{\text{band}} = \frac{100}{1+\left(\frac{r^*-1.0}{0.10}\right)^{2}}$$
     The old two-sided band on the relative inflation percentage (ITR, target 7%) is retired and kept only as a fallback when reading historical artefacts.
   - **Continuous Hold-Off Capability Gate**:
     An r* reading alone would reward an algorithm that brute-forces LN tails — stripping them leaves the reading unchanged, which is precisely LN blindness rather than robustness. We therefore introduce a continuous capability gate based on the difficulty delta $\Delta_{\text{HO}}$ when 10 full-LN charts are converted to rice taps:
     $$S_{\text{ASLN}} = \text{ASLN}_{\text{band}} \times G_{\text{LN}}(\Delta_{\text{HO}}), \quad G_{\text{LN}} = \frac{r^{2.5}}{1 + r^{2.5}}, \quad r = \frac{\Delta_{\text{HO}}}{5.0\%}$$
     - If an algorithm is completely blind to LNs or brute-force strips them ($\Delta_{\text{HO}} = 0.00\%$, such as Daniel, MinaCalc, Interlude), the gate strictly evaluates to $0.0$, driving its ASLN score to **0.00 pts (Grade: F / LN-Blind)**;
     - If the tester actively excludes the `ln` folder, there are no measurable readings, so the score is likewise forced to 0.0 pts.
   - **Sample rule**: **strictly excludes `/samples/4k/course` and `/samples/4k/ln`**.
4. **Dimension 4: Local Continuity & Cliffing (discount β 10%)**
   - Computes the empirical local Lipschitz constant along rate curves, detecting and penalizing cliff jumps caused by hard step thresholds.
   - **Sample rule**: **strictly excludes `/samples/4k/course` and `/samples/4k/ln`**.
5. **Dimension 5: Computation Speed & Cost (discount β 5%)**
   - Evaluates compute cost in ms/s (compute milliseconds per music second). The absolute number is **not comparable across machines**, so every run re-runs MinaCalc on the same probe set right after the algorithm and scores the ratio $\rho = v_{\text{algo}} / v_{\text{MinaCalc}}$:
     $$\text{SP} = \frac{100}{1 + k \cdot \rho^{0.65}}, \qquad k = \frac{100}{90} - 1$$
     Anchors: same speed as the same-session MinaCalc ($\rho = 1$) scores **90 points**; 100x slower ($\rho = 100$) about **31.09**; 100 points is the "instant" asymptote and is never reachable. Because scoring is relative, changing machines does not reorder the algorithms.
   - **Sample rule**: 34 dan-course marathons, measured **serially on a single worker** and reduced by median (JSON `median_speed_ms_per_s`); short charts are excluded and the value does not depend on `--workers`.
6. **Dimension 6: Anti-Jitter Perturbation Robustness (discount β 5%)**
   - **OD-Adaptive Microscopic Timing Jitter**: timing perturbation bounds adapt dynamically to the chart's OD hit window ($W_{300}(\text{OD}) = 64.0 - 3.0 \times \text{OD}$ ms). The per-note jitter cap is set to $\text{max\_ms} = 0.25 \times W_{300}(\text{OD})$ (OD7~10 corresponds to $9.1\sim 10.8\text{ ms}$), with $\sigma = 0.55\times\text{max\_ms}$ and symmetric midpoint collision constraints between adjacent notes. The micro-jitter falls strictly within the player's 300 judgement window, leaving subjective playfeel completely unchanged; a robust algorithm should leave the reading unchanged ($r^* \approx 1$).
   - **The ideal reading is "difficulty unchanged"**: a ~10 ms nudge sits inside the 300 hit window and changes nothing subjectively, so the equivalent clock rate $r^*$ should be 1.0. The old MAPE-based curve penalised the *magnitude* of change regardless of direction and is retired (kept only as a fallback for historical artefacts).
   - **Direction-aware scoring**: a rise ($r^* > 1$, "jitter made the chart harder") is tolerated up to 5%; a drop ($r^* < 1$, "jitter made it easier") only up to 1.2% — the latter contradicts physical intuition and is penalised about 4x harder:
     $$\text{AJ}_{\text{base}} = f + \frac{100-f}{1+\left(\frac{r^*-1.0}{\tau}\right)^{2}}, \qquad \tau = \begin{cases} 5\% & r^* \ge 1 \\ 1.2\% & r^* < 1 \end{cases}, \quad f = \begin{cases} 10 & r^* \ge 1 \\ 10\,e^{(r^*-1)/0.15} & r^* < 1 \end{cases}$$
     The "legibility floor" therefore survives only on the rise side; on the drop side it decays with the deviation (about 5 points at $r^*=0.9$, 1.4 at $r^*=0.7$), because "jitter made the chart 30% easier" is a direction inversion, not a calibration miss.
     multiplied by the direction gate $\left(0.25 + 0.75h\right)$, where $h$ is the hardening share. A "half harder, half easier" split averages to zero but is not a consistent response, so the gate keeps it from scoring full marks (25% floor).
   - **Where $r^*$ is sampled**: $r^*$ is inverted from the sampled $D(r)$ curve ($r \in [1.0, 2.0]$, plus one coarse anchor at $0.9$). If a reading lands outside that range, the ladder probes $0.8 \to 0.7$ (slow end) or $3.0 \to 4.0$ (fast end) and re-inverts; anything still outside is clamped to the ladder end — the chart is **no longer dropped from the $r^*$ median**. Per-chart $r^*$ — **including the values resolved by those probes** — is written to `metric_inputs.csv` (`rstar_jitter` / `rstar_sln`).
   - **Intra-Window Same-Density Arrangement Distortion Probe & Gate**:
     Algorithms that compute density over a 400ms sliding window while completely ignoring intra-window note timing/patterns (e.g. osu!lazer and legacy osu!mania) previously scored an inflated 92+ points on naive jitter. We introduce Probe A: pulling consecutive notes 58% closer within 400ms windows to create 400+ BPM bursts while keeping window note counts and lane assignments 100% invariant.
     A continuous Hill gate is applied based on arrangement sensitivity $\Delta_{\text{arrange}}$:
     $$S_{\text{AJ}} = \text{AJ}_{\text{base}} \times G_{\text{arrange}}(\Delta_{\text{arrange}}), \quad G_{\text{arrange}} = \frac{r^{2.5}}{1 + r^{2.5}}, \quad r = \frac{\Delta_{\text{arrange}}}{3.5\%}$$
     Algorithms blind to note patterns (such as osu! official algorithms, $\Delta_{\text{arrange}} \approx 2.1\%$) receive a steep discount (scores dropping to ~20 pts), honestly reflecting their disregard for intra-window patterns.
   - **Sample rule**: **strictly excludes `/samples/4k/course` and `/samples/4k/ln`**.

**Composite rule: ACC backbone x multiplicative discounts**

$$\text{Total} = \text{ACC}\times\prod_i\left[1-\beta_i\left(1-\frac{s_i}{100}\right)\right]$$

- **β is not a weight**: it means "the fraction of the total lost if this dimension scores 0". A perfect score gives 1.0 — **no discount, and no bonus** — so saturated dimensions (6 of 10 algorithms hit exactly 100 on Local Continuity) no longer hand everyone a free constant.
- **Non-compensatory**: a strong dimension cannot buy back a weak one. Under the old weighted sum an algorithm could rank 8th on accuracy yet 3rd on total; here accuracy is the backbone, so weaknesses can only subtract.
- **All-Range β**: AIN **15%** = ASLN **15%** > CT **10%** > Speed **5%** = AJ **5%** (derived from `BETA_BASE` 0.30/0.30/0.20/0.10/0.10 times `BETA_SCALE = 0.5`).
- **Sub-tiers**: the dynamic rate dimensions (AIN / CT) and Computation Speed (SP) are not evaluated there (AIN/CT because rate scaling necessarily crosses static tier boundaries; SP because it is a global, once-measured metric over the full probe), so their discounts simply drop out of the product — no renormalisation needed. That is a structural simplification over the old weight system.

---
---

### 1.9 Scoreboard Conventions (the notes behind the README tables)

The README tables carry a one-line pointer each; the full conventions live here.

#### 1.9.1 Dataset snapshot

Every number in the scoreboard (ISACC included) comes from **one batch** of standard-mode runs. The current batch is **1735 charts**, produced by **43 algorithms/versions**. ISACC is re-derived from each run's `predictions.csv` by a maintainer-only offline script (it lives in the private `selfcheck` submodule) — calibration anchors are **re-fitted inside the declared scope**, and the structural-inversion penalty is **recomputed from those in-scope anchors** (never inherited from the full run: once a declaration removes the charts responsible for a dip, the in-scope anchor sequence is usually close to monotonic, so reusing the full-run penalty would charge the same defect twice).

"Excl. LN" excludes LN **content**, i.e. `pattern = ln` together with the LN dan courses (`pattern = course` / `subPattern = ln course`).

#### 1.9.2 Algorithms that refuse LN (the † mark)

A name carrying † **refuses LN charts outright** (it throws instead of returning a number), so its ACC is computed over fewer charts.

**Since 2026-12-04 that shortfall is no longer free**: ACC is multiplied by the pattern-coverage discount (see [§1.10.4](#1104-pattern-coverage-discount-2026-12-04)), so a refused bucket costs its weight. A † row is therefore **scored on the same footing** as the rest and can be compared directly; † survives only as the factual note that refusals occur.

**"Declaring an LN-free scope" and "refusing LN" are different things**:

| Type | Behaviour | Examples |
| :--- | :--- | :--- |
| Declared scope | Rates every chart, but ISACC only counts the in-scope ones | Daniel, Companella, ISOR, MinaCalc, Mixed, xdc1 |
| Hard refusal | Throws on LN charts and **returns no value** | Koishi, Lunacy, MMA Azusa/Roxy (`UnsupportedLN`; 1606 of 1735 charts rated) |

#### 1.9.3 "Scope" and "In-Scope Accuracy" (ISACC)

A scope comes from one of two sources: an explicit `--declare-scope` at run time, or the algorithm's own implementation.

Declared scopes today:

| Algorithm | Excludes | Numeric window |
| :--- | :--- | :--- |
| Mixed | LN | 11 ≤ ND < 17 |
| Daniel, xdc1 | LN | ND ≥ 10.5 |
| Companella | LN | 2 < ND < 15 |
| ISOR | LN | 10.5 ≤ ND ≤ 16.5 |
| Koishi | LN | 11 ≤ ND < 17 |
| Lunacy | LN | full range |
| MinaCalc (all versions) | LN, jack | full range |

"Excludes jack" works the same way as "excludes LN": the matching dan courses go with it, i.e. `pattern = jack` *and* `jack course`.

ISACC is that subset converted with **exactly the same** scoring standard as ACC. A declaration **never** changes ACC, any other dimension, or the total — those always span the full dataset. Algorithms without a declared scope (Arily, Star-Rating-Rebirth, Enissay ×2, Treestar, the osu! family, Interlude, Quaver) are left blank (—).

#### 1.9.4 Columns of the raw-metrics table

- **ND-RMSE** is the two-marginal balanced RMSE the score actually uses (JSON `weighted_stratified_rmse`), blending the sub-pattern marginal with the difficulty-band marginal at 50/50 (see §1.10). It is **not** the "calibrated ND-RMSE" from the per-run report (JSON `calibrated_rmse`), which is the global root-mean-square of per-chart error.
- **Speed** is the **serial-probe median over 34 dan tiers** (JSON `median_speed_ms_per_s`), the same value the score uses; it is not an average over all 1735 charts and does not depend on `--workers`.
- The table does **not** feed any score; it is for verification only. ↓ = lower is better, ↑ = higher is better.

#### 1.9.5 Weight of the catch-all bucket

`unsigned` is the catch-all for unclassified patterns, holding only 12 beginner-tier charts. It is pinned at the `course` level (0.05) so that a 1% bucket cannot dominate the total through an inflated fallback weight; per-family `xxx-unsigned` buckets (e.g. `speed-unsigned`) likewise count as 1 in the 3:1 rule of §1.10.2.

### 1.10 Two-Marginal Balance: full derivation

The README keeps only the conclusion; the derivation is here.

#### 1.10.1 The two marginals

| Marginal | The question it answers | How it buckets |
| :--- | :--- | :--- |
| **Sub-pattern** | Can it tell `high chordjack` from `anchor chordjack`? | Fixed pattern weights × within-pattern 3:1 |
| **Difficulty band** | Does it put a 13.x chart at 13.x? | 1.0-wide ND bands from −2.5, capped weight $w_b = \min(n_b, 20)$ |

$$\text{RMSE}_{scored} = 0.5 \times \text{RMSE}_{subpattern} + 0.5 \times \text{RMSE}_{segment}$$

**Why capped bucket weight $w_b = \min(n_b, 20)$**: raw sample-count weighting lets heavily populated high-difficulty bands (e.g. ND 12–15) dominate the difficulty marginal, while pure equal bucket weighting amplifies single-chart noise in sparse bands (1–3 charts). Capping at $w_b = \min(n_b, 20)$ gives every well-populated 1.0-ND band ($n_b \ge 20$) strictly equal weight while smoothly down-weighting sparse tails.

**Why Spearman $\rho$ uses the same bucket weights**: unweighted Spearman $\rho$ would still let densely packed difficulty bands dominate the 60-point rank-correlation sub-score. ACC therefore computes **weighted Spearman $\rho$** using the exact same 1.0-ND capped bucket weights distributed equally across charts inside each bucket ($w_i = w_b / n_b$).

**Why half each**: the two marginals are projections of the same error distribution — ordering patterns correctly does not imply the absolute level is right, and vice versa. They are **not independent evidence** (one defect raises both), so they are blended rather than summed; and **nothing a priori** says one view matters more, hence equal weight.

**Why no extra normalisation**: both are RMSE in ND units on the same scale, so a plain 50/50 blend stays balanced.

#### 1.10.2 Sub-pattern marginal internals

$$\text{RMSE}_{balanced} = \sum_{f} w_f \cdot \frac{\sum_{i \in f} r_i \cdot \text{RMSE}_{f,i}}{\sum_{i \in f} r_i}, \quad w = \{\text{jack } 0.20,\ \text{speed } 0.20,\ \text{stamina } 0.20,\ \text{tech } 0.20,\ \text{ln } 0.15,\ \text{course } 0.05,\ \text{unsigned } 0.05\}$$

Inside a pattern, every classified sub-pattern counts **3** and the `Unsigned` catch-all counts **1** ("classified : unsigned = 3 : 1"), re-normalised over the buckets actually present — e.g. for tech: `stream tech : jack tech : mix tech : Unsigned = 3 : 3 : 3 : 1`. The pattern weight therefore cannot be silently rewritten by "how many buckets a pattern happens to have", and each sub-pattern's contribution no longer depends on how many maps the library holds. Both levels are a **weight-normalised arithmetic mean** of RMSEs.

#### 1.10.3 Why not the global RMSE

The global RMSE is a sample-count-weighted aggregate, so the library's composition drives the score directly: a heavily populated pattern (e.g. `jack` at 479 charts) has its error amplified, while a sparse one (`unsigned`, 12 charts) barely moves the total even when it is completely wrong. Fixed pattern + sub-pattern weights remove that dependence, closing the "farm the biggest pattern" loophole and giving small buckets the attention they deserve.

#### 1.10.4 Pattern-coverage discount (2026-12-04)

The RMSEs above are computed over the charts the algorithm **actually answered**. A refused chart disappears before it reaches the statistics — `predictions.csv` simply has no row for it — which made "skip the subject you cannot play" free. The textbook case is a whole-bucket refusal: an algorithm that scores Rice fine but throws on holds drops all 101 LN charts and still posts a near-perfect $\rho$ over the remaining four patterns.

So the score carries an extra **pattern-coverage** factor:

$$\text{coverage} = \frac{\sum_{p} w_p \cdot \dfrac{n_p^{eval}}{n_p^{expect}}}{\sum_{p} w_p}, \qquad \text{ACC} = \Big(60\rho^2 + 40e^{-1.2\max(0, wRMSE-0.3)} - \text{penalty}\Big) \times \text{coverage}$$

where $w_p$ reuses the very same pattern weights as §1.10.2 (jack/speed/stamina/tech 0.20 each, ln 0.15, course 0.05, unsigned 0.05), $n^{expect}$ is how many charts the run *intended* to evaluate and $n^{eval}$ how many entered the statistics. The sum runs only over buckets **present in the dataset**, so a library that simply lacks a pattern is never mistaken for a refusal.

**Why linear rather than $\text{coverage}^2$**: $w_p$ is already a prior on how representative each pattern is, so missing a 0.15 bucket costs 15% by construction. Stacking an arbitrary exponent on top would be an unjustified second sharpening and would drift into "tune the exponent until the ranking looks right".

**Where it applies**:

| Reading | Coverage applied | Why |
| :--- | :---: | :--- |
| ACC backbone | **yes** | a refusal means unanswered, and it should cost that bucket's weight |
| ISACC (in-scope secondary reading) | no | an in-scope declaration already means "part of the library is out of bounds" |
| sub-tier ACC | no | a sub-tier is a re-reading of an existing slice; charging twice penalises one defect twice |

`coverage` and its per-bucket detail `coverage_counts` are written to both JSON and the report. Historical artefacts recorded before the field existed carry `null` and are not discounted, so old results stay readable.

Measured on the 1735-chart batch (43 algorithms): rice-only models that refuse LN (Koishi, Lunacy, MMA Azusa/Roxy) score $\text{coverage}=0.8413$ (`ln 0/101`, `course 154/178`, `tech 261/263`, `unsigned 10/12`, `1606/1735` rated), discounting ACC proportionally to the missing pattern weight; full-coverage models sit at `1.0000` (`SPMRating 0.4.0` drops 1 marathon course, `0.9997`).

---

## 2. Quick Start

### 2.1 Environment

Python 3.10+; dependencies are `numpy`, `scipy`, `pandas`, `matplotlib`, `rich`, `PyYAML` (plus `pytest` to run the tests).

```bash
# Install in editable mode (afterwards `python -m cab.cli` works directly)
pip install -e ".[test]"

# Show all available options
./cab_run.sh run --help

# Run the full unit-test suite
pytest tests/ -q
```

> `cab_run.sh` executes `python3 -m cab.cli`, so the `python3` on your PATH must be the interpreter that has these dependencies.

### 2.2 Your first run

The benchmark ships without any algorithm; tell it what to measure in one of two ways.

**Option 1: point it at a command** (no configuration at all)

```bash
./cab_run.sh run --cmd "./my_algorithm --file {input}" --mode quick --output-dir results_quick
```

`{input}` is replaced by the chart path; the algorithm only has to print one number to stdout. Protocol details in §5.1.

**Option 2: register the algorithm** (recommended once you run it repeatedly)

Create `~/.config/cab/algorithms.yaml`:

```yaml
myalgo:
  kind: cli
  scale: non-nd
  cmd: "/path/to/my_algorithm --file {input}"
```

Then invoke it by name:

```bash
./cab_run.sh run --algorithm myalgo --mode quick --output-dir results_quick
```

The registry can live anywhere as long as you point at it:

```bash
export CAB_ALGORITHMS=/path/to/algorithms.yaml
./cab_run.sh run --algorithm myalgo --mode quick
```

Lookup order and the two entry kinds: §5.1.2.

### 2.3 Run modes

| Mode | Sample | Use | Typical time |
| :--- | :--- | :--- | :--- |
| `quick` | up to 120 ACC charts and 40 perturbation charts, both stratified | development, verifying the integration works | tens of seconds |
| `standard` | all 1735 ACC charts; pinned stratified perturbation manifest (204 main probes) | the published, comparable numbers | minutes to tens of minutes |
| `full` | all ACC charts and all eligible perturbation charts, with a denser rate grid | investigating rate inversion | longest |

Rate, jitter and short-LN injection candidates exclude `course` and `ln`. SP uses its own 34-chart dan-course probe; hold and arrangement capability gates use separate probes.

```bash
# Development: stratified sample, results in under a minute
./cab_run.sh run --algorithm myalgo --mode quick --output-dir results_quick

# Publication: full ACC dataset, stratified perturbations, four-tier report
./cab_run.sh run --algorithm myalgo --mode standard --output-dir results_myalgo_standard
```

> You normally do not need `--scale`: `auto` adapts to the algorithm's output. Declare it explicitly only when the output is known to sit on a named scale (e.g. Daniel's `daniel - 0.5 = ND`), which saves one calibration fit.

### 2.4 Workers and memory

`--workers` sets the number of parallel processes; the default is 4. Memory scales with the algorithm:

| Algorithm kind | Peak per worker | Guidance |
| :--- | :--- | :--- |
| Persistent server (`--server-cmd`) | 200–400 MB | higher concurrency is fine |
| One-shot subprocess | 100–300 MB | same |
| In-process model (`in-process`) | 300 MB–2 GB | scale down to the model size |

On a 16 GB machine, 8 workers is usually safe for server-based algorithms; an in-process adapter holding a large model is better at 2–4. When memory runs out the OS kills workers and the run reports "worker probably died" rather than finishing quietly.

### 2.5 Restricting to a tier

```bash
# Greek tier only (Alpha through Epsilon, the competitive core)
./cab_run.sh run --algorithm myalgo --tier greek --mode standard

# Declare the algorithm's valid domain; tiers are then trimmed automatically (§5.4)
./cab_run.sh run --algorithm myalgo --declare-scope "pattern:ln nd<10.5" --mode standard
```

---

## 3. Dataset Filtering & Debugging

### 3.1 Why filter maps?

Many difficulty algorithms have specific design target domains:

- **Rice-only algorithms** (e.g. Daniel): no release/tail-overlap model for LN tails; feeding LN maps inevitably causes score underestimation and metric pollution.
- **Specific difficulty-range algorithms**: e.g. official calibration only covers high dan tiers (Daniel: Alpha 11.5 to Theta 18.5, i.e. ND ∈ [10.5, 18.5]); tiny perturbations of ND 1.0~5.0 easy maps are not part of the design goals.

Filtering isolates external noise and precisely diagnoses an algorithm's true accuracy and consistency **within its own design domain**.

### 3.2 Filtering CLI Reference

| Flag | Type | Description | Example |
| :--- | :--- | :--- | :--- |
| **`--patterns`** | comma-separated string | **Pattern whitelist**: keep only the listed pattern categories | `--patterns speed,jack,tech,stamina` |
| **`--exclude-patterns`** | comma-separated string | **Pattern blacklist**: exclude the listed pattern categories | `--exclude-patterns ln` or `--exclude-patterns ln,course` |
| **`--min-diff`** / `--min-expected` | float | **Minimum difficulty (inclusive)**: only maps with expected ND ≥ value | `--min-diff 10.5` |
| **`--max-diff`** / `--max-expected` | float | **Maximum difficulty (inclusive)**: only maps with expected ND ≤ value | `--max-diff 18.5` |
| **`--filter-name`** | string | **Name keyword filter**: only maps whose name contains the substring (case-insensitive) | `--filter-name "Darling"` |
| **`--filter-preset`** | preset name | ⚠️ **Debug use only**: a one-touch domain preset that *physically shrinks the dataset*, so its scores are not comparable with the published leaderboard (use `--declare-scope` for a public scope claim; see §7.3) | `--filter-preset daniel` (auto-excludes `ln`, restricts 10.5 ≤ ND ≤ 18.5) |

### 3.3 Automatic Course & LN Exclusion

The system enforces physical-consistency isolation:

- Dimension 1 (accuracy): if the user does not explicitly exclude them, `course` and `ln` are kept, measuring overall performance.
- **Dimensions 2–5 (perturbation tests)**: regardless of user filters, the system **automatically and mandatorily excludes `/samples/4k/course` and `/samples/4k/ln`** when sampling perturbation variants. Only rice-only single-map patterns (`jack`, `speed`, `stamina`, `tech`) are used for rate scaling, Gaussian jitter and short-LN injection.

### 3.4 Common Debugging Scenarios

#### Scenario A: Debug Daniel within its native target domain (non-LN, high tiers)

```bash
./cab_run.sh run \
  --algorithm daniel \
  --scale daniel \
  --filter-preset daniel \
  --mode standard \
  --output-dir results_daniel_native
```

*Effect*: 547 maps selected; calibrated ND-RMSE drops from 1.2190 (full set) to 0.4363, and Spearman ρ rises from 0.9525 to 0.9702.

#### Scenario B: Exclude LN maps, keep all difficulties

```bash
./cab_run.sh run \
  --algorithm daniel \
  --scale daniel \
  --exclude-patterns ln \
  --mode standard
```

#### Scenario C: Test only tech-pattern (Tech) and jack (Jack) categories

```bash
./cab_run.sh run \
  --algorithm daniel \
  --scale daniel \
  --patterns tech,jack \
  --mode quick
```

#### Scenario D: Focus on high-tier maps (ND ≥ 14.0)

```bash
./cab_run.sh run \
  --algorithm daniel \
  --scale daniel \
  --min-diff 14.0 \
  --exclude-patterns ln
```

#### Scenario E: Single-map debugging by title

```bash
./cab_run.sh run \
  --algorithm daniel \
  --scale daniel \
  --filter-name "AIR" \
  --mode quick
```

---

## 4. Python API

The filtering and evaluation interfaces can also be called directly from Python scripts or automated test suites:

```python
from cab.adapter.daniel import DanielAdapter
from cab.runner.config import BenchConfig
from cab.runner.suite import BenchmarkSuite
from cab.parser.bench_loader import BenchmarkDataset

# 1. Instantiate the adapter for the algorithm under test
adapter = DanielAdapter(scale_type="daniel")

# 2. Build an evaluation config with filters
config = BenchConfig.create(
    mode="standard",
    filter_preset="daniel",      # preset: exclude ln, ND in [10.5, 18.5]
    # or custom filters:
    # exclude_patterns=["ln", "course"],
    # min_expected=10.5,
    # max_expected=18.5,
    # name_filter="Darling",
)

# 3. Run the benchmark
suite = BenchmarkSuite(adapter=adapter, config=config)
result = suite.run_all(verbose=True)

# 4. Read metrics and scores
print(f"Total CAB-Score: {result.score.total_score:.1f} / 100")
print(f"Calibrated ND-RMSE: {result.accuracy.global_rmse:.4f}")
print(f"Spearman Rho: {result.accuracy.spearman_rho:.4f}")
```

---

## 5. Algorithm Integration Protocol

> [!NOTE]
> The relationship is black-box: the benchmark hands over a chart path and reads a single number from stdout.
>
> Integration needs no change to the benchmark and no access to algorithm source — any language works, as long as the program can read an `.osu` file and print a difficulty value.

### 5.1 Plain-Text CLI & Text Protocol

Two conventions connect an algorithm to the benchmark:

1. **Input**: the benchmark passes the **absolute path** of the map on the command line (placeholder `{input}`);
2. **Output**: the algorithm prints **one float** to stdout, or a JSON object with a `difficulty` field:

```text
14.852000
```
```json
{"difficulty": 14.852}
```

Any language works. A program that can read a `.osu` file and print a number can be evaluated:

```bash
./cab_run.sh run --cmd "./my_algorithm --file {input}" --mode quick
```

#### 5.1.1 Persistent server mode (optional, much faster)

A one-shot invocation pays process start-up on every chart. If the algorithm can read requests from stdin, supply `--server-cmd`: the benchmark starts one long-lived process per worker and talks to it over newline-delimited JSON.

One request line, one response line:

```json
{"id": 1, "file": "/abs/path/chart.osu"}
```
```json
{"id": 1, "difficulty": 14.28, "status": "ok"}
{"id": 1, "difficulty": null, "status": "error", "error": "UnsupportedLN"}
```

Rules:

- echo the same `id`, and keep responses in request order;
- signal failure with `status: "error"` — never with `0` or any number, since the benchmark treats a number as a legitimate reading;
- an exited or timed-out process counts as a server fault and the chart is recorded as refused.

```bash
./cab_run.sh run \
  --cmd "python3 my_algo.py {input}" \
  --server-cmd "python3 my_algo.py --server" \
  --mode quick
```

#### 5.1.2 Algorithm registry

Algorithms you use repeatedly can be registered once and then invoked by a short name.

The registry is a YAML mapping, read in this order with **later files overriding earlier ones**:

1. the packaged template `cab/algorithms.yaml` (ships empty);
2. the file named by the `CAB_ALGORITHMS` environment variable;
3. `~/.config/cab/algorithms.yaml`.

There are two kinds of entry.

**Subprocess** (`kind: cli`):

```yaml
myalgo:
  kind: cli
  scale: non-nd
  cmd: "python3 {adapter_dir}/my_algo.py {input}"
  server_cmd: "python3 {adapter_dir}/my_algo.py --server"
  timeout_seconds: 120
```

**In-process** (`kind: in-process`): for algorithms that are importable Python. The model stays resident in the worker, so the per-chart cost is just the inference call — no process start-up, no IPC:

```yaml
myalgo:
  kind: in-process
  scale: nd
  python_path: /path/to/import/root
  class: my_algo.adapter:MyAdapter
  options:
    model_path: "{adapter_dir}/models/default.bin"
```

`MyAdapter` extends `cab.adapter.in_process.InProcessAdapter`. Its constructor accepts `scale_type` and the arguments in `options`, calls the base constructor, and calls `_load()` to load the model. Implement `_infer(path)` to return the raw reading, overriding `_adjust()` when a scale conversion is needed.

After placeholder substitution, registry `options` are automatically passed to both the parent and the workers. For adapters constructed directly in Python, or for additional or updated constructor state, override `worker_kwargs()` to return picklable arguments; its values take precedence over matching registry `options`.

Placeholders are substituted at load time:

| Placeholder | Meaning |
| :--- | :--- |
| `{input}` | chart path (`cli` entries only) |
| `{repo}` | benchmark repository root |
| `{adapter_dir}` | directory of the YAML file that defined the entry |

With the entry in place, run it by name:

```bash
./cab_run.sh run --algorithm myalgo --mode standard
```

Without a registry, `--cmd` / `--server-cmd` cover every case.

### 5.2 Pure Black-Box LN Capability Probing (HO Probe)

Because the benchmark treats algorithms strictly as black boxes (maps in, a number out), it **never relies on authors' claims or internal code inspection**. LN capability is determined purely by dynamic behavior probing:

1. **Original input**: feed real LN maps (`/samples/4k/ln/`) to the algorithm → $D_{\text{orig}}$;
2. **HO-stripped input**: generate control maps with the standard HO algorithm (all hold tails stripped, converted to pure rice taps) → $D_{\text{ho}}$;
3. **Black-box verdict**:
   $$\Delta_{\text{HO}} = \frac{|D_{\text{orig}} - D_{\text{ho}}|}{\max(0.01, D_{\text{orig}})}$$
   - If $\Delta_{\text{HO}} < 2.0\%$ (or the two are exactly equal): the algorithm is objectively proven to "**brute-force all LNs as rice taps, with no real release modeling**".
   - **Outcome**: the continuous capability gate drives its score to zero:
     $$S_{\text{ASLN}} = \text{ASLN}_{\text{band}} \times G_{\text{LN}}(\Delta_{\text{HO}}), \quad G_{\text{LN}} = \frac{r^{2.5}}{1 + r^{2.5}}, \quad r = \frac{\Delta_{\text{HO}}}{5.0\%}$$
     If $\Delta_{\text{HO}} = 0.00\%$ (e.g. Daniel, MinaCalc, Interlude), the gate strictly evaluates to $0.0$, yielding an ASLN score of **`0.00 pts (Grade: F / LN-Blind)`**. This gate is what keeps the r* reading honest: brute-forcing LN tails leaves the reading unmoved, which would otherwise be mistaken for robustness.
   - Additionally, if the tester actively excludes the LN folder (e.g. `--exclude-patterns ln`), the run has **no measurable reading at all**, so the anti-short-LN score is still forced to 0.0 (Grade: F).

### 5.3 Difficulty Scale Type (`--scale`)

> **Terminology**: **ND** is short for **Numeric Difficulty** — the continuous difficulty scale that expresses Greek-letter dan tiers (Alpha 11.0, Beta 12.0, …, Theta 18.0) as numeric values. It is the default ground-truth scale of this benchmark.

- **`nd`**: native ND-scale output (e.g. 0.0 ~ 20.0+);
- **`daniel`**: Daniel scale (linear alignment $daniel - 0.5 = ND$);
- **`non-nd` / `auto`**: any custom scale (pure star rating SR, MSD, BMS star level, etc.). The system maps via monotone isotonic splines (PAVA) and faithfully records macro-tier inversions.

### 5.4 Multi-Tier Evaluation (`--tier`)

CAB-VA natively supports multi-tier sliced evaluation to accommodate different algorithms' design domains:

| Tier flag (`--tier`) | Name | Difficulty range | Sample size (full) | Focus & positioning |
| :--- | :--- | :---: | :---: | :--- |
| **`multi`** *(default)* | **Automatic 4-tier joint run** | all | 1735 maps | **Default**: single-run, zero-redundancy output of all 4 tier reports and comparison charts |
| **`all`** | **All Range** | ≥ -2.5 | 1735 maps | Overall capability and cross-tier generality (full 6 dimensions) |
| **`number`** | **Number Dan** | [-2.5, 10.5) | 272 maps | Intro 1~3 through 10th Dan; low-speed perception and density continuity (static 3 dims) |
| **`greek`** | **Greek Dan** | [10.5, 15.5] | 1338 maps | Alpha–Epsilon; the core competitive/exam tier (static 3 dims) |
| **`inhuman`** | **Inhuman Dan** | > 15.5 | 125 maps | Zeta through Theta/Kappa (18+); extrapolation stability at physical limits (static 3 dims) |

#### 1. Sub-tier dimension pruning & multiplicative discount rule

- **Dynamic rate dimensions and Speed do not participate in sub-tiers**: AIN (dim 2) and CT (dim 4) are dynamic clock-scaling perturbations (1.0x ~ 2.00x). Rate-increased maps necessarily cross fixed static tier boundaries, so they are **evaluated only in All Range**, shown as `-` in Number/Greek/Inhuman. Likewise, **Computation Speed (SP) is an algorithm-level global metric** (one measurement over the 34-chart probe) and is independent of tier slicing, so it is not scored in sub-tiers either.
- **Sub-tier composite under multiplicative discounts**:
  $$\text{Total}_{\text{subtier}} = \text{ACC}\times\prod_{i\in\{\text{ASLN, AJ}\}}\left[1-\beta_i\left(1-\frac{s_i}{100}\right)\right]$$
  Per-dimension discount strengths $\beta_i$ stay identical to All Range (ASLN 15%, AJ 5%). The unevaluated AIN, CT and SP simply drop out of the product (discount = 1.0) with **no weight renormalisation needed**, preserving ACC backbone integrity and penalty consistency.

#### 2. Tier slicing vs. algorithm domain restriction

- **Tier**: the benchmark's objective partition of the whole VSRG library.
- **Algorithm domain restriction**: if an algorithm declares a compute domain (e.g. `--min-diff 12.5`):
  - **All Range (`all`)**: evaluate all 6 dimensions on valid maps ($[12.5, +\infty)$); dynamic rate sampling also restricted to ≥ 12.5.
  - **Number Dan (`number`)**: its range $[-2.5, 10.5)$ has an empty intersection with the domain → **`N/A (out of algorithm domain)`**.
  - **Greek Dan (`greek`)**: adapts to the domain, evaluating only $[12.5, 15.5]$ with the 3 static dimensions (ACC / ASLN / AJ).
  - **Inhuman Dan (`inhuman`)**: evaluates only maps > 15.5, with the 3 static dimensions (ACC / ASLN / AJ).

#### Multi-tier run examples

```bash
# Default: automatic joint run of the 4 tiers (recommended):
./cab_run.sh run --algorithm mixed --mode quick

# Test a specialized algorithm in the core Greek range only:
./cab_run.sh run --algorithm daniel --tier greek --mode standard

# Declare a domain lower bound (e.g. 12.5+); Number Dan auto-marked N/A:
./cab_run.sh run --algorithm daniel --min-diff 12.5 --mode quick
```

### 5.5 Fault-Tolerant Beatmap Error Isolation

Experimental algorithms may crash on extreme map formats (abnormal LN overlaps, negative timestamps, non-standard BPM, etc.).

To keep benchmarks complete and debugging efficient, CAB-VA provides end-to-end fault isolation:

1. **Automatic skip & exclusion**: a crashing, erroring or timed-out map is removed from the sample pool without aborting the run;
2. **Console alerts**: excluded maps are listed on the console with filename, expected difficulty and an error summary;
3. **Report traceability**: the generated Markdown reports (`CAB_BENCHMARK_REPORT.md` and `CAB_MULTI_TIER_SUMMARY.md`) and JSON exports include a dedicated "**Excluded Failed Beatmaps**" section, so authors can locate and fix bugs precisely.

### 5.6 SP Provenance and `--sp-source`

**Computation Speed (SP) is the only dimension measured as raw wall-clock time**, so its reading carries two layers of noise that have nothing to do with the algorithm:

1. **Machine variance** — single-core performance differs between CPUs, so ms/s is not comparable across machines;
2. **Platform-layer overhead** — if an algorithm ships a Windows-only binary, any non-Windows platform must run it through a compatibility layer, and that layer's process startup is pure added cost that does not exist on the target platform. It is counted into SP at 100%.

ISOR is the textbook case: `tools/bin/` only ships `msd.exe` (PE32+), so Linux must call it through Wine. Measured on one machine (i7-14650HX):

| Measurement | Result |
| :--- | ---: |
| Single `wine msd.exe` launch | 4970 ms |
| Child CPU time inside that | 55 ms (1.1%; the rest is spent sleeping) |
| A 2-note map through the same path | 4976 ms (= the fixed overhead alone) |
| Effect on ISOR SP | 58.45 (wine ≈0.17 s/call) → **28.93** (wine ≈5 s/call) |
| After automatic subtraction | **68.3 – 68.6** (two reruns, 0.28 apart) |

In other words, SP is then measuring "how fast Wine starts", not how fast the algorithm is. CAB-VA handles this with three layers (same-session MinaCalc baseline, compatibility-overhead subtraction, cross-environment archives).

**(1) Automatic subtraction of compatibility-layer overhead (on by default)**

Before the speed probe runs, the same persistent server measures the fixed cost of one invocation using a two-note map, and that cost is subtracted from every sample. SP then reflects the algorithm's own overhead, equivalent to running the binary natively on the target platform.

Implementation notes:

- the baseline must be measured in the **same worker and the same persistent server** as the real samples. An earlier version probed it from a separate process and reported ~80 ms too much (5087 ms vs 4987 ms), over-subtracting from every chart and making the algorithm look faster than it is;
- nothing is subtracted unless the binary actually goes through a compatibility layer; on a native run the probe returns 0;
- a sample shorter than a quarter of the baseline counts as "never went through the layer" (cache hit or native) and is left untouched, so it can never be driven negative;
- the subtracted value is written to the `platform_overhead_ms` field of the JSON for auditing.

**(2) SP provenance via `--sp-source` (cross-environment reuse)**

To remove environment variance entirely — for example when an algorithm only runs natively on Windows while the benchmark runs on Linux — measure SP once in the target environment, archive it, then reuse it while the other five dimensions keep running locally.

```bash
# Step 1: measure SP alone in the target environment
#         (for ISOR, prefer a native Windows run)
./cab_run.sh run -a dan-overlay -m standard -o sp_sources/dan-overlay_windows --sp-only

# Step 2: every later run reuses that SP; the other five dimensions are measured live
./cab_run.sh run -a dan-overlay -m standard -o results_dan-overlay_standard \
    --sp-source sp_sources/dan-overlay_windows
```

Notes:
- `--sp-source` **overrides SP only** — ACC / AIN / ASLN / CT / AJ are unaffected;
- the `cab_benchmark_result.json` written by `--sp-only` contains an `environment` block (CPU model, core count, memory, OS, Python version, `wine_executable`) so the origin of the reading stays auditable;
- `cab_run.sh` is a bash script and does not run on Windows; use `pip install -e .` followed by `python -m cab.cli run ...`;
- re-measure and overwrite the archive whenever the algorithm itself changes.

**(3) Same-session MinaCalc baseline (on by default)**

After the 34-chart speed probe for the algorithm under test, the benchmark runs the built-in **MinaCalc-0.72.3** baseline (the default `etternaVersion` of `estimator_cli.mjs`) over the **same probe, on the same machine, moments later**, giving the baseline speed `v_ref`. SP then scores the ratio instead of absolute ms/s:

$$\rho = \frac{v_{\text{algo}}}{v_{\text{ref}}}, \qquad \text{SP} = \frac{100}{1 + k \cdot \rho^{0.65}}, \quad k = \frac{100}{90} - 1 \approx 0.1111$$

The curve has three properties: **(1) the baseline itself, MinaCalc-0.72.3 ($\rho = 1$), scores exactly 90**; **(2) 100 is approached only as $\rho \to 0$ (zero elapsed time), so full marks are unreachable**; **(3) 0 is approached only as $\rho \to \infty$, so the floor is unreachable as well**, and even a very slow algorithm lands on a readable number. The measured span: the fastest MinaCalc (0.019 ms/s, $\rho = 0.9$) scores **90.6**, the slowest Treestar (10.66 ms/s, $\rho = 505$) scores **13.6** — a 560x speed difference worth 77 points. Because $\rho$ is a ratio, both the machine's absolute speed and the load state at benchmark time cancel out — the same algorithm reads the same on another machine, or on the same machine when busy vs idle (measured: absolute speed varied 3x while the ratio moved only 12-19%). The reading records `baseline_ratio` / `baseline_ms_per_s` / `baseline_algorithm` for audit; when the algorithm under test is MinaCalc-0.72.3 itself its own reading is reused ($\rho = 1$, i.e. 90 points); the other MinaCalc versions in the leaderboard (0.68.0 / 0.70.0 / 0.74.0 / 0.75.0) are still measured against 0.72.3, never against themselves.

---

## 6. Outputs & Artifacts

After each run, the output directory (default `results/`) contains complete data and charts:

### 6.1 Multi-Tier Artifacts

- **`CAB_MULTI_TIER_SUMMARY.md`**: cross-tier comparison report with scorecards, radar charts, per-dimension breakdowns, and domain-fitness diagnosis;
- **`cab_multi_tier_summary.json`**: machine-readable 4-tier data;
- **`cab_multi_tier_comparison.png`**: comparison across the four tiers on the four metrics **every tier scores** (Total / ACC / ASLN / AJ). AIN, CT and SP are evaluated in the All-Range slice only and therefore do not appear here — see the per-tier radar charts;
- **`CAB_BENCHMARK_REPORT.md`**: detailed All-Range (master baseline) report;
- **`cab_benchmark_result.json`**: detailed All-Range JSON result.

> Every Markdown report is emitted **in both languages**: `*_EN.md` carries the English version of the same numbers, and each tier subdirectory gets its own `CAB_BENCHMARK_REPORT_EN.md`.

### 6.2 Per-Tier Subdirectories

Each tier also gets its own subdirectory with independent reports and diagnostic charts:

- **`all/`**: All-Range report, radar chart, calibration curve and inversion profiles;
- **`number_dan/`**: Number Dan report and metrics;
- **`greek_dan/`**: Greek Dan report and metrics;
- **`inhuman_dan/`**: Inhuman Dan report and metrics.

### 6.3 Per-Map Predictions CSV

On top of the aggregate metrics, every run **by default** also writes a per-beatmap breakdown — i.e. what score the algorithm actually assigned to each individual map:

```bash
python -m cab.cli run -a mixed -o results_mixed
# writes results_mixed/predictions.csv automatically
```

Use `--predictions-file` to rename or relocate it, and `--no-export-predictions` to turn it off entirely:

```bash
python -m cab.cli run -a mixed -o results_mixed --predictions-file mixed_maps.csv
python -m cab.cli run -a mixed -o results_mixed --no-export-predictions
```

Artifact locations:
- **Single-tier mode**: `predictions.csv` in the output directory
- **Multi-tier mode (`--tier multi`, the default)**: `predictions.csv` at the output root (merged All-Range table), plus one file inside each tier folder — `all/predictions.csv`, `number_dan/predictions.csv`, `greek_dan/predictions.csv`, `inhuman_dan/predictions.csv`

Columns (12 total; the first 9 are the full-dataset readings, the last 3 are the `--declare-scope` in-scope reading):

| Column | Meaning |
| :--- | :--- |
| `path` | Beatmap path relative to `samples/4k/`, using the **same convention** as the `path` column of `uuzs_bench.csv` |
| `name` | Beatmap name |
| `pattern` | Broad pattern class (tech / jack / speed / stamina / ln / course / unsigned) |
| `subPattern` | Fine-grained pattern label |
| `expected` | Ground-truth Numeric Difficulty (ND) difficulty |
| `got` | The algorithm's **raw native reading** (pre-calibration) — the number the algorithm itself produced, not yet converted onto the ND ruler |
| `numericdifficulty` | That reading **converted onto the ND ruler** (post-calibration; same basis as the reported RMSE). For native-ND algorithms (`scale_type=nd`) this column equals `got` |
| `delta` | `numericdifficulty - expected`; positive means the algorithm overrates the map |
| `deltaAbs` | `abs(delta)` |
| `ndinscope` | In-scope ND value: the reading **re-calibrated with anchors fitted on the declared scope alone**; `NaN` outside the scope |
| `deltainscope` | `ndinscope - expected`; `NaN` outside the scope |
| `deltaAbsinscope` | `abs(deltainscope)`; `NaN` outside the scope |

> **Tip**: `path` / `name` / `pattern` / `subPattern` share their names with the ground-truth file `samples/4k/uuzs_bench.csv`, so the two can be joined directly on `path` with no renaming. Recomputed RMSE from the `delta` column matches the Ground-Truth Accuracy figure in the report exactly, which makes third-party verification straightforward.
>
> **Note**: `delta` is measured against `numericdifficulty` (post-calibration) rather than `got` (raw), because the Accuracy dimension scores readings after they have been unified onto a common ruler. For algorithms on a non-ND scale (e.g. the Daniel family), `got` and `numericdifficulty` will differ noticeably — that is expected.
>
> **Declared-scope columns**: with no `--declare-scope`, the last three columns mirror `numericdifficulty` / `delta` / `deltaAbs` exactly. With a declaration active, in-scope beatmaps carry the scope-only re-calibrated values (differing from the global readings is normal) and out-of-scope beatmaps carry `NaN`. Full details in §7.3.

### 6.4 Probe Ledgers

The three "injection" dimensions each leave a per-map ledger so a score can be traced back to the readings that produced it. Both the output root and every tier subdirectory contain one:

| File | Dimension | Columns |
| :--- | :--- | :--- |
| `rate_curves.csv` | AIN / CT | `path, name, pattern, subPattern, expected, rate, difficulty` — raw reading at each sampled rate |
| `jitter_ledger.csv` | AJ | `path, name, pattern, subPattern, expected, orig, perturbed, delta, rel_delta_pct` — readings before and after jitter |
| `short_ln_ledger.csv` | ASLN | Same as above, but before and after short-LN injection |

With these, a third party can **recompute the equivalent clock rate $r^*$ without re-running the algorithm**, cross-check where `rstar_median` came from, or verify why a dimension scored what it did.

---

## 7. Filter Presets & Domain Profiling

### 7.1 Filter Presets

Beyond specifying filter flags one by one, the system offers **one-touch domain presets**. Presets live in a single maintainable constant table (`FILTER_PRESETS` in `cab/runner/config.py`), which is the one source of truth: the CLI choices are derived from the table's keys automatically. Adding a preset means appending one entry to the table — no judgment logic needs to change.

Built-in presets:

| Preset | Expansion | Semantics |
| :--- | :--- | :--- |
| `daniel` | `exclude_patterns=["ln"]` + `10.5 ≤ ND ≤ 18.5` | Daniel's native target domain: non-LN, high-tier range |

> **Note**: Explicit flags (`--exclude-patterns` / `--min-diff` / `--max-diff`, etc.) **take precedence over the preset**, so you can further narrow the scope on top of a preset.
>
> **These presets are maintainer debug tools only** — the `description` field in `FILTER_PRESETS` literally starts with `DEBUG`. A preset really does shrink the sample population, so its six-dimension scores and total are **not comparable with the public scoreboard**. To show "how strong this algorithm is inside its own claimed domain", use `--declare-scope` (Section 7.3) — that is the variant which never changes the score.

There is also a scale parameter `--scale daniel` (see Section 5.3) that is **independent of presets**. Its semantics are "map the algorithm's native output directly to the ND scale by subtracting 0.5". It does not interact with domain-filter presets, and the two can be freely combined.

### 7.2 Domain Fitness Profile

In standard mode the accuracy dimension is always computed over the **full dataset** and is never narrowed by filters. So that reports can still state *which domains an algorithm handles well and which it does not*, every report now carries a **programmatically derived** domain-fitness profile. The conclusion is computed entirely from data — no human-written prose — so it stays maintainable over time.

**Method** (cohort-internal baseline):

1. Take the per-pattern RMSE of the algorithm and compute their **median** as the algorithm's internal baseline;
2. For each pattern compute `ratio = pattern RMSE / baseline`;
3. Assign a verdict per the table below.

| `ratio` range | Verdict | Meaning |
| :---: | :---: | :--- |
| `ratio ≤ 0.80` | **Strength** | Error materially below the algorithm's own average |
| `0.80 < ratio ≤ 1.20` | **Adequate** | Error on par with the algorithm's overall level |
| `ratio > 1.20` | **Weakness** | Error materially above the algorithm's own average |
| sample count `< 20` | **Under-sampled** | Not judged, to prevent small-sample flukes |

The profile appears in two artifacts:

- **Markdown**: below the "Pattern-Stratified Breakdown" table in `CAB_BENCHMARK_REPORT.md` and `CAB_MULTI_TIER_SUMMARY.md`, with a full verdict table plus strength/weakness callouts;
- **JSON**: `dimension_1_accuracy.stratified_counts` (per-pattern sample counts) and `dimension_1_accuracy.domain_profile` (structured profile with `strengths` / `weaknesses` / `adequate` / `insufficient` / `verdicts`).

> **Tunable**: the thresholds live in `cab/report/profiling.py` (`_DEFAULT_MIN_SAMPLES`, `_DEFAULT_STRENGTH_RATIO`, `_DEFAULT_WEAKNESS_RATIO`).

### 7.3 Declared Difficulty Scope (`--declare-scope`)

Some algorithms are deliberately built for a slice of the difficulty space: pure-Rice algorithms have no LN model, and several dan estimators only cover the higher tiers. Scored on the full dataset, such an algorithm is penalised for beatmaps it never attempted; scored only on its own slice, its number is no longer comparable with general-purpose algorithms.

CAB-VA resolves this **without any penalty**:

- The algorithm (or its evaluator) **declares** what it does not attempt via `--declare-scope`. The declaration is explicit CLI input — the benchmark **never** infers or adapts to an algorithm's behaviour on its own;
- **The headline score and every one of the six dimensions are still computed over the full dataset.** A declaration never changes them, so algorithms remain directly comparable and over-declaring buys nothing;
- On top of that, the report adds a **secondary in-scope reading**: accuracy (ND-RMSE / MAE / Spearman ρ / WTD) computed over the kept beatmaps only, **with its own freshly fitted calibration anchors**, so a specialised algorithm can show how strong it really is inside the slice it targets;
- It also estimates the **real-world usage given up** by the declaration (from the public analyser's 90-day usage distribution; reporting only, never feeds a score).

Both readings are reported side by side; the reader is left to judge. Nothing is hidden behind a weighting constant.

> **Algorithms may ship a default declaration**: when an algorithm states its own scope in public documentation, the built-in adapter carries a default declaration (applied when no `--declare-scope` is passed — a note is printed to stderr; an explicit flag overrides it). Only ISOR currently has one: `pattern:ln nd<10.5 nd>16.5`, derived from `ISOR.md` §0/§12 ("LN maps are unsupported and explicitly rejected") plus its self-reported VSRG band `Tiers 11.0–17.0`, with a 0.5 margin at both ends. **A default declaration only ever restates what the author already published; the benchmark never invents a scope for an algorithm.**

Syntax (repeatable; multiple declarations combine with **OR** semantics; the comparison names the side that is dropped, the boundary value itself is always kept, and `<` and `<=` behave identically, as do `>` and `>=`):

| Term | Meaning | Example |
| :--- | :--- | :--- |
| `pattern:<name>[,<name>...]` | pattern classes not attempted (`ln` / `course` / `jack` / `speed` / `stamina` / `tech` / `unsigned`) | `pattern:ln` or `pattern:ln,tech` |
| `nd<X` / `nd<=X` | drop everything below X | `nd<10.5` (attempt only ND ≥ 10.5) |
| `nd>X` / `nd>=X` | drop everything above X | `nd>=15.5` (attempt only ND ≤ 15.5) |

(`difficulty` is an accepted alias of `nd`.)

Example:

```bash
# A Daniel-style declaration: skip the LN pattern and only attempt ND >= 10.5
./cab_run.sh run --algorithm daniel --mode standard \
  --declare-scope "pattern:ln nd<10.5" \
  --output-dir results_daniel_declared
```

Where it appears:

- **Console**: an `In-scope (...)` line while the run proceeds (RMSE / ρ / **0–100 score** / in-scope inversion penalty / kept charts / usage given up);
- **Markdown report**: the "Declared-Scope Reading" subsection in §2.1 (only when a scope is active);
- **JSON**: the top-level `declared_scope` field (`in_scope_accuracy` carries `calibrated_rmse` / `global_mae` / `spearman_rho` / `mean_wtd` / `weighted_stratified_rmse` / `sample_count` / **`score`** / **`macro_severity`** / **`macro_penalty`**; the whole block is `null` when nothing is declared);
- **Per-map CSV**: the `ndinscope` / `deltainscope` / `deltaAbsinscope` columns (`NaN` outside the scope; see §6.3).

> **Definition of the in-scope 0–100 score (`score`)**: **exactly the same formula** as the ACC dimension — `60·ρ² + 40·exp(−1.2·max(0, wRMSE − 0.3))` — minus the structural-inversion penalty (**without** the pattern-coverage factor: an in-scope declaration already means "part of the library is out of bounds", so charging coverage again would contradict the declaration; see §1.10.4). Two things differ: (1) only in-scope charts are fitted and scored (anchors re-fitted independently); and (2) the inversion severity **S is recomputed from the in-scope anchors** and **never inherited from the full run** — once a declaration removes the charts responsible for a dip, the in-scope anchor sequence is usually close to monotonic, so reusing the full-run penalty would charge the same defect twice (measured on Dan-Overlay: full-run S = 0.160 → −14.40; in-scope S = 0.003 → −0.24). The column is therefore directly comparable with ACC without double-charging.

> **Difference from dataset filtering**: filter flags (`--exclude-patterns` / `--filter-preset` / ...) genuinely **narrow the evaluation** (scores are computed on the filtered set); `--declare-scope` **never changes any score** — it only adds the in-scope reading and the usage disclosure.
>
> **Always use `--declare-scope` for public reporting.** `--filter-preset` has been demoted to a **maintainer debugging tool** (the CLI prints a warning on stderr). It only answers internal questions such as "if I drop this algorithm into the domain it claims, what do its raw judgements look like?". Its scores must never be listed next to published results — even the six dimension scores then cover a different population.
