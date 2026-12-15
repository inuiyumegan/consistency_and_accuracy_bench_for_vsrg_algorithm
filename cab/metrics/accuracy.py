"""Dimension 1: Ground-Truth Accuracy & Calibrated ND-RMSE Evaluator."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Sequence
import numpy as np
from scipy import stats

from cab.metrics.calibration import CalibrationResult, ScaleCalibrator
from cab.parser.bench_loader import BenchmarkSample


# Per-pattern (family) weights.  These are *fixed* and sample-count independent,
# so no pattern can dominate the score merely because the sample library happens
# to hold more of it.
#
# ``unsigned`` is the catch-all for unclassified patterns; it holds only a
# dozen beginner-tier singles, so it is pinned at the ``course`` level.  The
# previous implicit fallback was 0.1 -- twice ``course`` -- which let a 1.5%
# bucket carry 34.5% of one algorithm's balanced score.
PATTERN_WEIGHTS: Dict[str, float] = {
    "jack": 0.20,
    "speed": 0.20,
    "stamina": 0.20,
    "tech": 0.20,
    "ln": 0.15,
    "course": 0.05,
    "unsigned": 0.05,
}

# Weight applied to any pattern not enumerated above, so a future unlisted
# bucket can never dominate the balanced RMSE.
DEFAULT_PATTERN_WEIGHT: float = 0.05


# ---------------------------------------------------------------------------
# Sub-pattern weighting (2026-10-18)
# ---------------------------------------------------------------------------
# The family weight above is preserved; inside a family it is split across the
# present sub-patterns by a fixed ratio: every *classified* sub-pattern counts
# as 3, the ``Unsigned`` catch-all counts as 1 -- i.e. "已分类 : unsigned = 3 : 1"
# (e.g. tech: stream tech / jack tech / mix tech : Unsigned = 3 : 3 : 3 : 1).
#
# Sub-patterns are identified as ``family-subpattern`` (binomial naming); the
# family comes from the sample's ``pattern`` field, so the label itself only
# needs the sub-pattern part.  Ratios are re-normalised over the sub-patterns
# that are actually present, which keeps the family's total weight intact even
# when a future dataset drops one of them.
SUB_PATTERN_CLASSIFIED_RATIO: float = 3.0
SUB_PATTERN_UNSIGNED_RATIO: float = 1.0
UNSIGNED_SUB_PATTERN: str = "Unsigned"

# Recording typo: ``jacky tech`` is the same bucket as ``jack tech``.
SUB_PATTERN_ALIASES: Dict[str, str] = {"jacky tech": "jack tech"}


def normalize_sub_pattern(name: str) -> str:
    """Return the canonical sub-pattern label (alias merge + strip)."""
    key = (name or "").strip()
    return SUB_PATTERN_ALIASES.get(key, key)


def sub_pattern_ratio(name: str) -> float:
    """Ratio of a sub-pattern inside its family (3 classified, 1 unsigned)."""
    return (
        SUB_PATTERN_UNSIGNED_RATIO
        if normalize_sub_pattern(name) == UNSIGNED_SUB_PATTERN
        else SUB_PATTERN_CLASSIFIED_RATIO
    )


def binomial_sub_pattern(family: str, sub_pattern: str) -> str:
    """Canonical ``family-subpattern`` id used by reports and JSON payloads."""
    return f"{family.lower()}-{normalize_sub_pattern(sub_pattern)}"


def balanced_stratified_rmse(
    stratified_rmse: Dict[str, float],
    stratified_counts: Dict[str, int] | None = None,
) -> float | None:
    """Aggregate per-pattern RMSEs into the *family-level* balanced RMSE.

    Kept as the diagnostic counterpart of :func:`balanced_subpattern_rmse`
    (the scoring value).  This is a **weight-normalised arithmetic mean** of
    the per-pattern RMSEs (``sum(w_p * rmse_p) / sum(w_p)``), *not* a weighted
    root-mean-square.  ``stratified_counts`` is accepted for signature symmetry
    with the JSON payloads but is deliberately unused: the whole point of this
    metric is that it does not depend on how many maps each pattern has.

    Returns ``None`` when there is nothing to aggregate.
    """
    num = 0.0
    den = 0.0
    for pat, rmse in (stratified_rmse or {}).items():
        if rmse is None:
            continue
        w = PATTERN_WEIGHTS.get(pat, DEFAULT_PATTERN_WEIGHT)
        num += w * float(rmse)
        den += w
    if den <= 0:
        return None
    return num / den


def balanced_subpattern_rmse(
    stratified_subpattern_rmse: Dict[str, Dict[str, float]],
    stratified_subpattern_counts: Dict[str, Dict[str, int]] | None = None,
) -> float | None:
    """Aggregate per-sub-pattern RMSEs into the *scoring* balanced RMSE.

    Family weights (``PATTERN_WEIGHTS``) are preserved.  Inside each family the
    weight is divided among the present sub-patterns by
    :func:`sub_pattern_ratio` (3 for classified buckets, 1 for ``Unsigned``),
    then re-normalised so the family still contributes exactly its own weight.

    Like the family-level counterpart this is a weight-normalised arithmetic
    mean of RMSEs, not a weighted root-mean-square; ``stratified_subpattern_counts``
    is accepted for signature symmetry but unused (weights are fixed and
    sample-count independent by design).

    Returns ``None`` when there is nothing to aggregate.
    """
    if not stratified_subpattern_rmse:
        return None

    num = 0.0
    den = 0.0
    for family, subs in stratified_subpattern_rmse.items():
        if not subs:
            continue
        fam_w = PATTERN_WEIGHTS.get(family, DEFAULT_PATTERN_WEIGHT)
        ratios: Dict[str, float] = {}
        for sub, rmse in subs.items():
            if rmse is None:
                continue
            ratios[sub] = sub_pattern_ratio(sub)
        total_ratio = sum(ratios.values())
        if total_ratio <= 0:
            continue
        den += fam_w
        for sub, ratio in ratios.items():
            num += fam_w * (ratio / total_ratio) * float(subs[sub])
    if den <= 0:
        return None
    return num / den




# ---------------------------------------------------------------------------
# Difficulty-segment marginal (2026-12-01)
# ---------------------------------------------------------------------------
# The sub-pattern marginal above answers "can the algorithm tell one pattern
# from another".  It says nothing about "does it put a 13.x chart at 13.x".
# A second marginal over 1.0-wide ND bands captures that, and the scoring value
# blends the two.
#
# The blend is a compromise between two facts:
#   * the marginals are projections of the SAME error distribution, so
#     summing them as independent evidence would double-count a defect;
#   * they are not identical either -- an algorithm can order patterns
#     correctly while being systematically off by a level, or vice versa.
# Equal weight: neither view has a principled claim to dominate, and every
# other split would be a number picked to make some algorithm look better.
# Both marginals are measured on the same scale (RMSE in ND units; measured
# ratio across the 21 runs: 0.89-1.18), so the blend needs no renormalisation.
#
# Bands start at -2.5 with width 1.0 so every edge lands on a .5 and the
# low-end bands tile the real -2.0..18.3 range without a stray half band.
SEGMENT_ORIGIN: float = -2.5
SEGMENT_WIDTH: float = 1.0
SEGMENT_WEIGHT_CAP: int = 20

#: Share of the RMSE term taken by the sub-pattern marginal; the remainder is
#: the difficulty-segment marginal.  0.5 because the two views are equally
#: defensible, not because a sweep picked it.
SUB_PATTERN_MARGINAL_WEIGHT: float = 0.5


def segment_of(expected: float) -> float:
    """Return the lower edge of the 1.0-wide band containing *expected*."""
    k = math.floor((float(expected) - SEGMENT_ORIGIN) / SEGMENT_WIDTH)
    return round(SEGMENT_ORIGIN + k * SEGMENT_WIDTH, 1)


def _weighted_midranks(values: np.ndarray, weights: np.ndarray) -> np.ndarray:
    """Compute weighted mid-ranks aligned with standard Spearman tie handling."""
    order = np.argsort(values, kind="mergesort")
    v_sorted = values[order]
    w_sorted = weights[order]
    r_sorted = np.zeros_like(v_sorted, dtype=float)
    n = len(v_sorted)
    i = 0
    cum_w = 0.0
    while i < n:
        j = i + 1
        while j < n and v_sorted[j] == v_sorted[i]:
            j += 1
        grp_w = float(np.sum(w_sorted[i:j]))
        r_sorted[i:j] = cum_w + 0.5 * grp_w
        cum_w += grp_w
        i = j
    out = np.empty_like(r_sorted)
    out[order] = r_sorted
    return out


def weighted_spearman_rho(
    x: np.ndarray,
    y: np.ndarray,
    weights: Optional[np.ndarray] = None,
) -> Tuple[float, float]:
    """Compute bucket-weighted Spearman rank correlation ``(rho, p_value)``.

    Uses weighted mid-ranks so dense difficulty bands cannot drown out sparse
    bands.  Reduces identically to standard Spearman correlation when weights
    are uniform, and returns ``(0.0, 1.0)`` when variance is zero or ``n < 2``.
    """
    n = len(x)
    if n < 2 or len(y) != n:
        return 0.0, 1.0

    w = np.ones(n, dtype=float) if weights is None else np.asarray(weights, dtype=float)
    valid = np.isfinite(x) & np.isfinite(y) & np.isfinite(w) & (w > 0.0)
    if int(valid.sum()) < 2:
        return 0.0, 1.0

    xv = np.asarray(x[valid], dtype=float)
    yv = np.asarray(y[valid], dtype=float)
    wv = w[valid]
    w_sum = float(np.sum(wv))
    if w_sum <= 0.0:
        return 0.0, 1.0

    rx = _weighted_midranks(xv, wv)
    ry = _weighted_midranks(yv, wv)
    mx = float(np.sum(wv * rx)) / w_sum
    my = float(np.sum(wv * ry)) / w_sum
    dx = rx - mx
    dy = ry - my
    var_x = float(np.sum(wv * dx * dx))
    var_y = float(np.sum(wv * dy * dy))
    if var_x <= 1e-18 or var_y <= 1e-18:
        return 0.0, 1.0

    rho = float(np.sum(wv * dx * dy)) / math.sqrt(var_x * var_y)
    rho = max(-1.0, min(1.0, rho))

    n_eff = (w_sum * w_sum) / max(float(np.sum(wv * wv)), 1e-18)
    if n_eff <= 2.0:
        return rho, 1.0
    if abs(rho) >= 1.0 - 1e-12:
        return rho, 0.0
    t_stat = abs(rho) * math.sqrt((n_eff - 2.0) / max(1.0 - rho * rho, 1e-18))
    p_val = float(2.0 * stats.t.sf(t_stat, df=n_eff - 2.0))
    if not math.isfinite(p_val):
        p_val = 1.0
    return rho, p_val


def balanced_segment_rmse(
    segment_rmse: Dict[float, float],
    segment_counts: Dict[float, int] | None = None,
    weight_cap: Optional[int] = SEGMENT_WEIGHT_CAP,
) -> float | None:
    """Sample-capped weighted RMSE across 1.0-ND difficulty bands.

    Each populated band receives weight ``min(n_bucket, weight_cap)`` when
    ``segment_counts`` are supplied: sparse bands (``n < weight_cap``) scale by
    their actual count so a 1-chart edge band does not distort the metric, while
    dense bands are capped at ``weight_cap`` (default 20) so concentrating
    hundreds of charts into one tier cannot dominate ACC.

    Returns ``None`` when there is nothing to aggregate.
    """
    if not segment_rmse:
        return None
    counts = segment_counts or {}
    raw_total = sum(counts.get(seg, 0) for seg in segment_rmse)
    if raw_total <= 0:
        # No counts supplied: fall back to an unweighted mean so the function
        # stays usable from tests and from hand-built fixtures.
        vals = [v for v in segment_rmse.values() if v is not None]
        return sum(vals) / len(vals) if vals else None
    num = 0.0
    w_total = 0.0
    for seg, rmse in segment_rmse.items():
        if rmse is None:
            continue
        cnt = max(0, int(counts.get(seg, 0)))
        w = float(min(cnt, weight_cap)) if (weight_cap is not None and weight_cap > 0) else float(cnt)
        num += w * float(rmse)
        w_total += w
    if w_total <= 0.0:
        return None
    return num / w_total


def blended_balanced_rmse(
    sub_pattern_rmse: float | None,
    segment_rmse: float | None,
    sub_weight: float = SUB_PATTERN_MARGINAL_WEIGHT,
) -> float | None:
    """Combine the two marginals into the single RMSE the ACC formula scores.

    A missing marginal falls back to the other rather than to zero or to a
    neutral value: a run that produced no usable segment reading (e.g. an
    algorithm whose scope covers only one band) should still be scored on what
    it did measure.
    """
    have_sub = sub_pattern_rmse is not None and math.isfinite(float(sub_pattern_rmse))
    have_seg = segment_rmse is not None and math.isfinite(float(segment_rmse))
    if have_sub and have_seg:
        return sub_weight * float(sub_pattern_rmse) + (1.0 - sub_weight) * float(segment_rmse)
    if have_sub:
        return float(sub_pattern_rmse)
    if have_seg:
        return float(segment_rmse)
    return None


@dataclass
class AccuracyResult:
    global_rmse: float
    global_mae: float
    spearman_rho: float
    spearman_p: float
    kendall_tau: float
    stratified_rmse: Dict[str, float]
    #: Scoring value: sub-pattern balanced (family weights preserved, 3:1 split).
    weighted_stratified_rmse: float
    mean_wtd: float
    wtd_by_tier: Dict[float, float]
    calibration: CalibrationResult
    calibrated_predictions: List[float] = field(default_factory=list)
    # Per-pattern sample counts, populated alongside ``stratified_rmse``.
    # Needed by the domain-profiling report so that a two-map pattern cannot be
    # mistaken for a genuine strength or weakness.
    stratified_counts: Dict[str, int] = field(default_factory=dict)
    # Diagnostic: family-level balanced RMSE (pre-2026-10-18 scoring value).
    weighted_family_rmse: float = 0.0
    # Per-sub-pattern breakdown: ``{family: {sub_pattern: rmse}}`` (+ counts).
    stratified_subpattern_rmse: Dict[str, Dict[str, float]] = field(default_factory=dict)
    stratified_subpattern_counts: Dict[str, Dict[str, int]] = field(default_factory=dict)
    # Difficulty-band marginal: ``{band_lower_edge: rmse}`` (+ counts).
    # Diagnostic alongside ``stratified_subpattern_rmse``; the blend of the two
    # marginals is what ``weighted_stratified_rmse`` now carries.
    stratified_segment_rmse: Dict[float, float] = field(default_factory=dict)
    stratified_segment_counts: Dict[float, int] = field(default_factory=dict)
    #: The sub-pattern marginal alone, before the blend.  Kept so the old
    #: number stays readable after the 2026-12-01 scoring change.
    weighted_subpattern_rmse: float = 0.0
    #: The difficulty-segment marginal alone, before the blend.
    weighted_segment_rmse: float = 0.0
    #: Number of samples that actually entered the statistics.  ``0`` means the
    #: accuracy backbone was not evaluated at all -- scoring must then report
    #: N/A instead of awarding the 40-point "zero RMSE" floor.  ``None`` means
    #: "not recorded" (hand-built results, e.g. unit-test fixtures) and is
    #: treated as evaluated.
    num_samples: Optional[int] = None
    #: Samples dropped because their prediction (or truth) was NaN/inf.
    num_rejected_nonfinite: int = 0
    #: Weighted pattern-bucket coverage in [0, 1] (2026-12-04).
    #:
    #: The accuracy backbone used to be computed over whatever the algorithm
    #: chose to answer: a map it refused simply vanished from the pool, so
    #: refusing a whole pattern bucket (e.g. all 101 LN charts) cost nothing
    #: and the surviving buckets still produced a near-perfect rho.  This
    #: field records, per PATTERN_WEIGHTS bucket, the share of the expected
    #: charts that actually entered the statistics, weighted by that bucket's
    #: family weight.  score_accuracy multiplies the score by it, so an
    #: algorithm that skips a bucket pays in proportion to its weight.
    #:
    #: None means "not recorded" (hand-built fixtures); scoring then does not
    #: discount, which keeps unit tests and historical artefacts readable.
    coverage: Optional[float] = None
    #: Per-bucket detail behind coverage: {pattern: (got, expected)}.
    coverage_counts: Dict[str, Tuple[int, int]] = field(default_factory=dict)


def compute_within_tier_dispersion(
    expected_nd: np.ndarray,
    predicted_algo: np.ndarray,
    anchors: Dict[float, float],
) -> tuple[float, Dict[float, float]]:
    """Compute Within-Tier Dispersion (WTD) measuring intra-tier cohesion.
    
    WTD_k = sigma_k / (Delta_Anchor_k + eps)
    """
    sorted_tiers = sorted(anchors.keys())
    wtd_dict: Dict[float, float] = {}

    anchor_vals = [anchors[k] for k in sorted_tiers]
    distinct_vals = sorted(set(anchor_vals))
    if len(distinct_vals) >= 2:
        global_step = (distinct_vals[-1] - distinct_vals[0]) / (len(distinct_vals) - 1)
    else:
        global_step = 1.0

    for idx, t in enumerate(sorted_tiers):
        mask = expected_nd == t
        vals = predicted_algo[mask]
        if len(vals) < 2:
            continue

        sigma = float(np.std(vals, ddof=1))

        curr_a = anchors[t]
        lower_diffs = [curr_a - a for a in anchor_vals if a < curr_a - 1e-5]
        higher_diffs = [a - curr_a for a in anchor_vals if a > curr_a + 1e-5]

        steps: List[float] = []
        if lower_diffs:
            steps.append(min(lower_diffs))
        if higher_diffs:
            steps.append(min(higher_diffs))

        delta_anchor = np.mean(steps) if steps else global_step
        if delta_anchor < 1e-4:
            delta_anchor = global_step

        wtd = sigma / delta_anchor
        wtd_dict[float(t)] = float(wtd)

    mean_wtd = float(np.mean(list(wtd_dict.values()))) if wtd_dict else 0.0
    return mean_wtd, wtd_dict


def compute_pattern_coverage(
    expected_samples: Sequence[BenchmarkSample],
    evaluated_samples: Sequence[BenchmarkSample],
) -> Tuple[float, Dict[str, Tuple[int, int]]]:
    """Weighted share of the expected charts that actually entered the stats.

    ``expected_samples`` is the pool the run *intended* to evaluate;
    ``evaluated_samples`` is what survived (refusals, crashes and
    non-finite readings are all gone by the time accuracy sees them).

    Weighting mirrors :func:`balanced_stratified_rmse`: each pattern bucket
    contributes its ``PATTERN_WEIGHTS`` family weight, scaled by the fraction
    of that bucket's charts that were answered.  Buckets absent from the
    dataset are not counted at all, so a dataset without ``ln`` charts is
    not penalised for lacking them -- only refusal is.

    Returns ``(coverage, detail)`` where ``detail`` maps each bucket to
    ``(got, expected)``.  ``coverage`` is ``1.0`` when there is nothing to
    measure (no expected samples, or no weighted bucket present), which keeps
    degenerate fixtures from being scored as total refusal.
    """
    def _bucket(sample: BenchmarkSample) -> str:
        return (getattr(sample, "pattern", "") or "").strip().lower()

    expected_counts: Dict[str, int] = {}
    for sample in expected_samples:
        key = _bucket(sample)
        expected_counts[key] = expected_counts.get(key, 0) + 1

    evaluated_counts: Dict[str, int] = {}
    for sample in evaluated_samples:
        key = _bucket(sample)
        evaluated_counts[key] = evaluated_counts.get(key, 0) + 1

    weighted_total = 0.0
    weighted_covered = 0.0
    detail: Dict[str, Tuple[int, int]] = {}
    for pattern, expected_n in expected_counts.items():
        if expected_n <= 0:
            continue
        got_n = min(int(evaluated_counts.get(pattern, 0)), expected_n)
        weight = float(PATTERN_WEIGHTS.get(pattern, DEFAULT_PATTERN_WEIGHT))
        detail[pattern] = (got_n, int(expected_n))
        weighted_total += weight
        weighted_covered += weight * (got_n / expected_n)

    if weighted_total <= 0.0:
        return 1.0, detail
    coverage = weighted_covered / weighted_total
    return max(0.0, min(1.0, coverage)), detail

def evaluate_accuracy(
    samples: Sequence[BenchmarkSample],
    raw_predictions: Sequence[float],
    scale_type: str = "auto",
    expected_samples: Optional[Sequence[BenchmarkSample]] = None,
) -> AccuracyResult:
    """Evaluate accuracy dimension across all benchmark samples (including course).

    Predictions that are not finite are **rejected**, not fed into the RMSE:
    ``max(0.0, nan - 0.3)`` silently evaluates to ``0.0`` and used to award the
    full 40-point RMSE sub-score, while the PCHIP calibrator raised on non-ND
    scales.  A result with zero usable samples carries ``num_samples=0`` so the
    scorer can report N/A.
    """
    from cab.metrics.calibration import CalibrationResult

    def _empty(num_rejected: int = 0) -> AccuracyResult:
        return AccuracyResult(
            global_rmse=0.0,
            global_mae=0.0,
            spearman_rho=0.0,
            spearman_p=1.0,
            kendall_tau=0.0,
            stratified_rmse={},
            weighted_stratified_rmse=0.0,
            mean_wtd=0.0,
            wtd_by_tier={},
            calibration=CalibrationResult(is_nd=True, raw_anchors={}, pava_anchors={}, macro_alerts=[]),
            calibrated_predictions=[],
            num_samples=0,
            num_rejected_nonfinite=num_rejected,
        )

    if len(samples) == 0:
        return _empty()

    if len(raw_predictions) != len(samples):
        raise ValueError(
            f"evaluate_accuracy: {len(samples)} samples but "
            f"{len(raw_predictions)} predictions; refusing to zip mismatched arrays"
        )

    expected_arr = np.array([s.expected for s in samples], dtype=float)
    predicted_arr = np.array(raw_predictions, dtype=float)

    finite_mask = np.isfinite(expected_arr) & np.isfinite(predicted_arr)
    rejected = int((~finite_mask).sum())
    if rejected:
        import warnings

        warnings.warn(
            f"evaluate_accuracy: rejected {rejected}/{len(samples)} non-finite "
            "prediction(s) instead of scoring them as perfect",
            RuntimeWarning,
            stacklevel=2,
        )
        expected_arr = expected_arr[finite_mask]
        predicted_arr = predicted_arr[finite_mask]
        samples = [s for s, keep in zip(samples, finite_mask) if keep]
        if len(samples) == 0:
            return _empty(rejected)

    patterns = [s.pattern.lower() for s in samples]

    is_nd = scale_type.lower() == "nd"
    calibrator = ScaleCalibrator()
    calib_res = calibrator.calibrate(
        expected_arr, predicted_arr, is_nd_native=is_nd, scale_type=scale_type
    )

    # Obtain calibrated predictions in ND space
    calib_preds = calib_res.predict(predicted_arr)

    # Global RMSE & MAE
    diff = calib_preds - expected_arr
    rmse = float(np.sqrt(np.mean(diff ** 2)))
    mae = float(np.mean(np.abs(diff)))

    # Difficulty-band buckets (1.0 ND wide, capped at SEGMENT_WEIGHT_CAP per bucket)
    # shared by both balanced_segment_rmse and weighted_spearman_rho so dense
    # tiers cannot overwhelm ACC via either RMSE or rank correlation.
    seg_buckets: Dict[float, List[int]] = {}
    sample_segs: List[float] = []
    for i, s in enumerate(samples):
        seg = segment_of(s.expected)
        sample_segs.append(seg)
        seg_buckets.setdefault(seg, []).append(i)
    seg_stratified_rmse: Dict[float, float] = {}
    seg_stratified_counts: Dict[float, int] = {}
    for seg, idx_seg in seg_buckets.items():
        diff_seg = diff[idx_seg]
        seg_stratified_rmse[seg] = float(np.sqrt(np.mean(diff_seg ** 2)))
        seg_stratified_counts[seg] = len(idx_seg)

    sample_weights = np.array(
        [
            min(1.0, float(SEGMENT_WEIGHT_CAP) / float(seg_stratified_counts[seg]))
            if SEGMENT_WEIGHT_CAP > 0
            else 1.0
            for seg in sample_segs
        ],
        dtype=float,
    )
    rho, p_val = weighted_spearman_rho(predicted_arr, expected_arr, sample_weights)
    k_res = stats.kendalltau(predicted_arr, expected_arr)
    tau = float(k_res.statistic) if hasattr(k_res, "statistic") else float(k_res[0])
    if np.isnan(tau):
        tau = 0.0

    # Pattern-stratified RMSE
    unique_patterns = sorted(set(patterns))
    stratified_rmse: Dict[str, float] = {}
    stratified_counts: Dict[str, int] = {}

    for pat in unique_patterns:
        idx_pat = [i for i, p in enumerate(patterns) if p == pat]
        if idx_pat:
            diff_pat = diff[idx_pat]
            p_rmse = float(np.sqrt(np.mean(diff_pat ** 2)))
            stratified_rmse[pat] = p_rmse
            stratified_counts[pat] = len(idx_pat)

    family_weighted = balanced_stratified_rmse(stratified_rmse, stratified_counts)
    if family_weighted is None:
        family_weighted = rmse

    # Sub-pattern-stratified RMSE: the scoring granularity (2026-10-18).
    sub_stratified_rmse: Dict[str, Dict[str, float]] = {}
    sub_stratified_counts: Dict[str, Dict[str, int]] = {}
    sub_buckets: Dict[tuple, List[int]] = {}
    for i, s in enumerate(samples):
        fam = s.pattern.lower()
        sub = normalize_sub_pattern(getattr(s, "sub_pattern", "") or "")
        sub_buckets.setdefault((fam, sub), []).append(i)

    for (fam, sub), idx_sub in sub_buckets.items():
        diff_sub = diff[idx_sub]
        sub_stratified_rmse.setdefault(fam, {})[sub] = float(np.sqrt(np.mean(diff_sub ** 2)))
        sub_stratified_counts.setdefault(fam, {})[sub] = len(idx_sub)

    sub_weighted = balanced_subpattern_rmse(sub_stratified_rmse, sub_stratified_counts)
    if sub_weighted is None:
        sub_weighted = family_weighted

    seg_weighted = balanced_segment_rmse(seg_stratified_rmse, seg_stratified_counts)
    weighted_rmse = blended_balanced_rmse(sub_weighted, seg_weighted)
    if weighted_rmse is None:
        weighted_rmse = family_weighted

    # Pattern-bucket coverage: what share of the *intended* pool survived.
    # ``expected_samples`` is None for hand-built fixtures -> not recorded ->
    # scoring leaves the score untouched (backwards compatible).
    if expected_samples is None:
        _coverage: Optional[float] = None
        _coverage_counts: Dict[str, Tuple[int, int]] = {}
    else:
        _coverage, _coverage_counts = compute_pattern_coverage(
            expected_samples, samples
        )

    # Within-Tier Dispersion
    anchors_to_use = calib_res.raw_anchors if calib_res.raw_anchors else calib_res.pava_anchors
    mean_wtd, wtd_dict = compute_within_tier_dispersion(expected_arr, predicted_arr, anchors_to_use)

    return AccuracyResult(
        global_rmse=rmse,
        global_mae=mae,
        spearman_rho=rho,
        spearman_p=p_val,
        kendall_tau=tau,
        stratified_rmse=stratified_rmse,
        weighted_stratified_rmse=float(weighted_rmse),
        mean_wtd=mean_wtd,
        wtd_by_tier=wtd_dict,
        calibration=calib_res,
        calibrated_predictions=list(calib_preds),
        stratified_counts=stratified_counts,
        weighted_family_rmse=float(family_weighted),
        stratified_subpattern_rmse=sub_stratified_rmse,
        stratified_subpattern_counts=sub_stratified_counts,
        stratified_segment_rmse=seg_stratified_rmse,
        stratified_segment_counts=seg_stratified_counts,
        weighted_subpattern_rmse=float(sub_weighted),
        weighted_segment_rmse=float(seg_weighted) if seg_weighted is not None else 0.0,
        num_samples=int(len(samples)),
        num_rejected_nonfinite=rejected,
        coverage=_coverage,
        coverage_counts=_coverage_counts,
    )
