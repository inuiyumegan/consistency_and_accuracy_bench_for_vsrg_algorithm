#!/usr/bin/env python3
"""Recompute CAB-VA scores after an ACC-metric change, without re-running algorithms.

Background
----------
The ACC dimension aggregates per-pattern RMSEs into a *balanced stratified
RMSE* using the fixed ``PATTERN_WEIGHTS`` table.  Two successive changes to that
aggregation (unclassified patterns were implicitly weighted ``0.1``; ``unsigned``
is now pinned at the ``course`` level) alter every ACC sub-score downstream.

Because only the *scoring function* changed (not the measurement), every
affected number can be recomputed straight from the stored JSON.  This tool:

  1. Walks every ``results_*/**/cab_benchmark_result.json`` (single-tier files),
     re-derives the balanced stratified RMSE from the raw per-pattern
     ``stratified_rmse`` map, then rewrites the ACC sub-score and the total
     inside ``score_summary`` (and mirrors the new value back into
     ``dimension_1_accuracy``).
  2. Refreshes the per-tier entries inside each ``cab_multi_tier_summary.json``
     from the corresponding tier sub-directory JSONs.
  3. Re-derives the structural-inversion ("倒挂") penalty v2 from the cohort
     anchors.  When a JSON predates anchor storage, the anchors are recovered
     from the sibling ``predictions.csv`` (median raw reading per ND tier over
     the frozen ``expected`` / ``got`` columns) and persisted back into the
     JSON — so no algorithm ever needs to be re-run.

It is idempotent: running it twice yields identical output.  Use ``--dry-run``
to preview the diffs without touching any file.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Allow running as a plain script from the repo root.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from cab.metrics.macro_inversion import macro_inversion_severity  # noqa: E402
from cab.metrics.scoring import (  # noqa: E402
    ACC_RMSE_BASELINE,
    ACC_RMSE_DECAY,
    MACRO_INVERSION_PENALTY_CAP,
    MACRO_INVERSION_PENALTY_SCALE,
    BETA_INVERSION,
    BETA_SHORT_LN,
    BETA_CONTINUITY,
    BETA_SPEED,
    BETA_JITTER,
)
from cab.metrics.jitter_metric import jitter_score  # noqa: E402
from cab.metrics.short_ln_metric import short_ln_grade, short_ln_score  # noqa: E402

# Mapping from the JSON dimension labels to the discount strengths.  ACC is the
# backbone and carries no beta, so it is deliberately absent here.
_ALL_BETAS: Dict[str, float] = {
    "Anti-Rate-Inversion": BETA_INVERSION,
    "Anti-Short LN": BETA_SHORT_LN,
    "Local Continuity": BETA_CONTINUITY,
    "Computation Speed": BETA_SPEED,
    "Anti-Jitter": BETA_JITTER,
}
_SUBTIER_BETAS: Dict[str, float] = {
    "Anti-Short LN": BETA_SHORT_LN,
    "Computation Speed": BETA_SPEED,
    "Anti-Jitter": BETA_JITTER,
}

# Per-pattern weights used to aggregate the balanced stratified RMSE.  Imported
# from the metric module itself so there is a single source of truth; the
# ``test_pattern_weights_mirror`` test guards against this import silently
# diverging.
from cab.metrics.accuracy import (  # noqa: E402
    DEFAULT_PATTERN_WEIGHT,
    PATTERN_WEIGHTS,
    balanced_stratified_rmse as recompute_weighted_stratified_rmse,
    balanced_subpattern_rmse as recompute_weighted_subpattern_rmse,
    normalize_sub_pattern,
)


def _csv_subpattern_stats(
    csv_path: Path,
) -> Optional[Tuple[Dict[str, Dict[str, float]], Dict[str, Dict[str, int]]]]:
    """Per-sub-pattern RMSE / counts from a sibling ``predictions.csv``.

    Seeds the sub-pattern-weighted ACC (2026-10-18 weighting: family weight
    preserved, inside-family 3:1 split) for artefacts that predate it.  Returns
    ``({family: {sub: rmse}}, {family: {sub: n}})`` or ``None``.
    """
    try:
        with csv_path.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
    except OSError:
        return None

    buckets: Dict[str, Dict[str, List[float]]] = {}
    for row in rows:
        try:
            delta = float(row["delta"])
        except (KeyError, TypeError, ValueError):
            continue
        fam = (row.get("pattern") or "").strip().lower()
        sub = normalize_sub_pattern(row.get("subPattern") or "")
        if not fam or not sub:
            continue
        buckets.setdefault(fam, {}).setdefault(sub, []).append(delta)

    if not buckets:
        return None

    rmse_map: Dict[str, Dict[str, float]] = {}
    count_map: Dict[str, Dict[str, int]] = {}
    for fam, subs in buckets.items():
        for sub, deltas in subs.items():
            if not deltas:
                continue
            rmse_map.setdefault(fam, {})[sub] = math.sqrt(
                sum(d * d for d in deltas) / len(deltas)
            )
            count_map.setdefault(fam, {})[sub] = len(deltas)
    return (rmse_map, count_map) if rmse_map else None


def _close(a: Optional[float], b: Optional[float], tol: float = 2e-6) -> bool:
    """Tolerance-aware equality for the idempotency probe.

    Sub-pattern maps are persisted rounded to 6 decimals, so re-deriving the
    weighted scalar from a stored map can differ from the fresh CSV-derived
    value by ~1e-6.  Treating that as "no change" keeps the tool idempotent.
    """
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) <= tol


def recompute_accuracy_score(
    weighted_rmse: float, rho: float, macro_penalty: float = 0.0
) -> float:
    """Mirror the ACC sub-score formula from ``cab.metrics.scoring``.

    ``macro_penalty`` is the structural-inversion ("倒挂") deduction derived
    from the stored cohort anchors; legacy artefacts that predate anchor
    storage degrade to 0.0 (matching the pre-v2 behaviour).
    """
    rho_score = 60.0 * max(0.0, rho) ** 2
    rmse_score = 40.0 * math.exp(
        -ACC_RMSE_DECAY * max(0.0, weighted_rmse - ACC_RMSE_BASELINE)
    )
    return max(0.0, min(100.0, rho_score + rmse_score) - macro_penalty)


def _composite_total(
    dimension_scores: Dict[str, Optional[float]],
    is_subtier: bool,
) -> Tuple[float, Dict[str, float], Dict[str, Optional[float]]]:
    """Mirror ``calculate_cab_score``'s multiplicative composite.

    Total = ACC x PROD[1 - beta*(1 - s/100)].  A dimension that was not
    evaluated in this slice (``None``) contributes no discount, so sub-tiers
    need no renormalisation.
    """
    acc = dimension_scores.get("Ground-Truth Accuracy")
    if acc is None:
        return 0.0, {}, {}
    betas = _SUBTIER_BETAS if is_subtier else _ALL_BETAS
    total = float(acc)
    discounts: Dict[str, Optional[float]] = {"Ground-Truth Accuracy": 1.0}
    for name, beta in betas.items():
        score = dimension_scores.get(name)
        if score is None:
            discounts[name] = None
            continue
        discount = 1.0 - beta * (1.0 - float(score) / 100.0)
        discounts[name] = round(discount, 6)
        total *= discount
    return round(max(0.0, min(100.0, total)), 2), dict(betas), discounts


def _asln_from_short_ln(block: Optional[Dict[str, Any]]) -> Optional[float]:
    """Re-derive the ASLN sub-score from a stored ``dimension_5_short_ln`` block.

    Applies the two-sided band x continuous HO capability gate.
    """
    if not isinstance(block, dict):
        return None
    if block.get("ln_excluded") or (block.get("num_evaluated_maps") or 0) == 0:
        return 0.0
    itr = block.get("inflation_tendency_ratio")
    if itr is None:
        return None
    ho_delta = block.get("ho_delta_pct")
    is_brute = bool(block.get("is_brute_force_tap", False))
    return round(
        short_ln_score(float(itr), ho_delta_pct=ho_delta, is_brute_force_tap=is_brute),
        2,
    )


def _aj_from_jitter(block: Optional[Dict[str, Any]]) -> Optional[float]:
    """Re-derive the AJ sub-score from a stored ``dimension_4_jitter`` block.

    Applies micro-jitter stability x continuous arrangement probe gate.
    """
    if not isinstance(block, dict):
        return None
    if (block.get("num_evaluated_maps") or 0) == 0:
        return 0.0
    mape = block.get("mape")
    if mape is None:
        return None
    arr_sens = block.get("arrangement_sensitivity_pct")
    return round(jitter_score(float(mape), arrangement_sensitivity_pct=arr_sens), 2)


def _csv_anchors_for(json_path: Path) -> Optional[Dict[str, float]]:
    """Recover cohort anchors (ND tier -> median raw reading) from the sibling
    ``predictions.csv``.

    The calibrator's cohort centroid is the *median of the raw per-map
    readings* (``got``) grouped by ND tier (``expected``) -- both columns belong
    to the frozen 12-column predictions export, so the anchors are fully
    reconstructible without re-running any algorithm.  Returns ``None`` when
    the CSV is missing or yields no usable rows.
    """
    csv_path = json_path.parent / "predictions.csv"
    if not csv_path.is_file():
        return None

    per_tier: Dict[float, List[float]] = {}
    try:
        with csv_path.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                try:
                    tier = float(row["expected"])
                    got = float(row["got"])
                except (KeyError, TypeError, ValueError):
                    continue
                if not (math.isfinite(tier) and math.isfinite(got)):
                    continue
                per_tier.setdefault(tier, []).append(got)
    except OSError:
        return None

    if not per_tier:
        return None

    anchors: Dict[str, float] = {}
    for tier, values in per_tier.items():
        values.sort()
        n = len(values)
        median = (
            values[n // 2] if n % 2 else 0.5 * (values[n // 2 - 1] + values[n // 2])
        )
        anchors[str(float(tier))] = float(median)
    return anchors


def recompute_score_summary(
    score_summary: Dict[str, Any],
    source_path: Optional[Path] = None,
    short_ln: Optional[Dict[str, Any]] = None,
    jitter: Optional[Dict[str, Any]] = None,
    stratified_subpattern_rmse: Optional[Dict[str, Dict[str, float]]] = None,
    stratified_subpattern_counts: Optional[Dict[str, Dict[str, int]]] = None,
) -> Optional[Dict[str, Any]]:
    """Return an updated ``score_summary`` dict, or None if nothing changed.

    The ACC sub-score is re-derived from the **sub-pattern-weighted** balanced
    RMSE (2026-10-18): family weights stay fixed and, inside each family, the
    weight is split by the fixed 3:1 ratio (classified : ``Unsigned``),
    re-normalised over the sub-patterns that are present.  The per-pattern
    ``stratified_rmse`` map still yields the family-level value, kept as a
    diagnostic (``weighted_family_rmse``).

    Sub-pattern inputs come from the caller when freshly computed, otherwise
    from the stored accuracy block; artefacts that predate the weighting are
    seeded from the sibling ``predictions.csv`` by the per-tier processors.

    v2 (2026-10-17): the structural-inversion ("倒挂") penalty is re-derived
    from cohort anchors.  Anchor source ladder: stored ``raw_anchors`` ->
    sibling ``predictions.csv`` recovery (when ``source_path`` is given) ->
    stored ``macro_penalty`` (pre-anchor v2 artefacts) -> 0.0 (legacy
    artefacts).  Recovered anchors are persisted into the accuracy block so
    future passes never need the CSV again.
    """
    if score_summary.get("is_out_of_domain"):
        return None

    dims = dict(score_summary.get("dimensions") or {})
    # Copy, never replace: the stored ``accuracy`` block also carries
    # ``calibrated_rmse`` / ``domain_profile`` / ... which we must preserve.
    accuracy = dict(score_summary.get("accuracy") or {})

    # Family-level balanced RMSE (diagnostic) from the per-pattern map.
    family_weighted: Optional[float] = None
    stratified = accuracy.get("stratified_rmse")
    if stratified:
        family_weighted = recompute_weighted_stratified_rmse(
            stratified, accuracy.get("stratified_counts")
        )
    if family_weighted is None:
        family_weighted = accuracy.get("weighted_family_rmse")

    # Sub-pattern-level balanced RMSE (the scoring value).
    sub_map = stratified_subpattern_rmse or accuracy.get("stratified_subpattern_rmse")
    sub_counts = (
        stratified_subpattern_counts
        or accuracy.get("stratified_subpattern_counts")
    )
    weighted_rmse: Optional[float] = None
    if sub_map:
        weighted_rmse = recompute_weighted_subpattern_rmse(sub_map, sub_counts)
    if weighted_rmse is None:
        weighted_rmse = accuracy.get("weighted_stratified_rmse")
    if family_weighted is None:
        family_weighted = weighted_rmse
    rho = accuracy.get("spearman_rho")
    if weighted_rmse is None or rho is None:
        return None

    # Normalised copies for persistence and the idempotency probe.
    sub_map_norm: Optional[Dict[str, Dict[str, float]]] = None
    sub_counts_norm: Optional[Dict[str, Dict[str, int]]] = None
    if sub_map:
        sub_map_norm = {
            fam: {
                sub: round(float(rmse), 6)
                for sub, rmse in subs.items()
                if rmse is not None
            }
            for fam, subs in sub_map.items()
            if subs
        }
        if sub_counts:
            sub_counts_norm = {
                fam: {
                    sub: int((sub_counts or {}).get(fam, {}).get(sub, 0))
                    for sub in subs
                }
                for fam, subs in sub_map.items()
            }

    # Structural-inversion severity, from the cohort anchors.  Fallback ladder:
    # stored anchors are authoritative; otherwise recover them from the sibling
    # predictions.csv; otherwise keep a stored penalty (pre-anchor v2); a
    # legacy artefact with neither degrades to 0.0 (matching pre-v2).
    raw_anchors = accuracy.get("raw_anchors")
    if not raw_anchors and source_path is not None:
        raw_anchors = _csv_anchors_for(source_path)
    if raw_anchors:
        try:
            severity = macro_inversion_severity(
                {float(k): float(v) for k, v in raw_anchors.items()}
            )
        except (TypeError, ValueError):
            severity = 0.0
        macro_penalty = min(
            MACRO_INVERSION_PENALTY_CAP, MACRO_INVERSION_PENALTY_SCALE * severity
        )
        # Persist normalised anchors so future passes (and downstream tooling)
        # are self-contained.
        accuracy["raw_anchors"] = {
            str(float(k)): round(float(v), 6) for k, v in raw_anchors.items()
        }
    else:
        macro_penalty = float(score_summary.get("macro_penalty") or 0.0)
        severity = float(score_summary.get("macro_severity") or 0.0)

    is_subtier = bool(score_summary.get("is_subtier"))
    new_acc = round(
        recompute_accuracy_score(float(weighted_rmse), float(rho), macro_penalty), 2
    )

    # ASLN: two-sided band x continuous HO capability gate
    old_asln = dims.get("Anti-Short LN")
    new_asln = _asln_from_short_ln(short_ln)
    if new_asln is not None:
        dims["Anti-Short LN"] = new_asln

    # AJ: micro-jitter stability x continuous arrangement probe gate
    old_aj = dims.get("Anti-Jitter")
    new_aj = _aj_from_jitter(jitter)
    if new_aj is not None:
        dims["Anti-Jitter"] = new_aj

    old_acc = dims.get("Ground-Truth Accuracy")
    old_weighted = accuracy.get("weighted_stratified_rmse")
    old_family = accuracy.get("weighted_family_rmse")
    old_sub_map = accuracy.get("stratified_subpattern_rmse")
    old_penalty = score_summary.get("macro_penalty")
    old_total = score_summary.get("total_score")

    dims["Ground-Truth Accuracy"] = new_acc
    new_total, betas, discounts = _composite_total(dims, is_subtier)

    sub_changed = bool(sub_map_norm) and old_sub_map != sub_map_norm
    family_changed = not _close(old_family, family_weighted)

    # Idempotent: nothing to do when every input already reproduces itself.
    if (
        old_acc == new_acc
        and old_asln == dims.get("Anti-Short LN")
        and old_aj == dims.get("Anti-Jitter")
        and _close(old_weighted, weighted_rmse)
        and not family_changed
        and not sub_changed
        and (old_penalty or 0.0) == round(macro_penalty, 2)
        and old_total == new_total
    ):
        return None

    accuracy["weighted_stratified_rmse"] = round(float(weighted_rmse), 6)
    accuracy["weighted_family_rmse"] = round(float(family_weighted), 6)
    if sub_map_norm:
        accuracy["stratified_subpattern_rmse"] = sub_map_norm
        if sub_counts_norm:
            accuracy["stratified_subpattern_counts"] = sub_counts_norm

    updated = dict(score_summary)
    updated["dimensions"] = dims
    updated["accuracy"] = accuracy
    updated["total_score"] = new_total
    updated["betas"] = betas
    updated["discounts"] = discounts
    updated.pop("weights", None)
    updated["macro_severity"] = round(severity, 6)
    updated["macro_penalty"] = round(macro_penalty, 2)
    updated["_previous"] = {
        "total_score": old_total,
        "accuracy": old_acc,
        "weighted_rmse": old_weighted,
    }
    return updated


_BACKED_UP: set = set()


def _atomic_write(path, text: str, **_ignored) -> None:
    """Write a JSON artefact atomically, keeping one ``.bak`` snapshot.

    ``results_*`` is git-ignored on purpose (local artefacts, never published),
    so there is no version-control safety net.  A crash mid-write used to leave
    a truncated JSON that later tools would silently parse as "0 samples"; the
    ``.bak`` gives one level of recoverability without changing the CLI.
    """
    import shutil

    path = Path(path)
    if path not in _BACKED_UP and path.exists():
        bak = path.with_name(path.name + ".bak")
        try:
            if not bak.exists():
                shutil.copy2(path, bak)
        except OSError:
            pass
    _BACKED_UP.add(path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def _process_single_tier_json(path: Path, dry_run: bool) -> Optional[str]:
    data = json.loads(path.read_text(encoding="utf-8"))
    ss = data.get("score_summary")
    if not ss:
        return None

    # ``dimension_1_accuracy`` is the authoritative measurement block: it holds
    # the raw per-pattern ``stratified_rmse`` map we need to re-aggregate.  The
    # compact ``score_summary.accuracy`` block may omit it, so seed from there.
    # We *merge* into the existing block to keep ``domain_profile`` and friends.
    src_acc = data.get("dimension_1_accuracy") or {}
    acc_block = dict(ss.get("accuracy") or {})
    for key in (
        "stratified_rmse",
        "stratified_counts",
        "spearman_rho",
        "raw_anchors",
        "stratified_subpattern_rmse",
        "stratified_subpattern_counts",
    ):
        if acc_block.get(key) is None and src_acc.get(key) is not None:
            acc_block[key] = src_acc[key]
    if acc_block.get("weighted_stratified_rmse") is None:
        acc_block["weighted_stratified_rmse"] = src_acc.get("weighted_stratified_rmse")
    if acc_block.get("weighted_family_rmse") is None:
        acc_block["weighted_family_rmse"] = src_acc.get("weighted_family_rmse")

    # Seed the sub-pattern breakdown from the sibling predictions.csv when the
    # artefact predates the 2026-10-18 sub-pattern weighting.
    sub_rmse = acc_block.get("stratified_subpattern_rmse")
    sub_counts = acc_block.get("stratified_subpattern_counts")
    if not sub_rmse:
        seeded = _csv_subpattern_stats(path.parent / "predictions.csv")
        if seeded is not None:
            sub_rmse, sub_counts = seeded
    ss["accuracy"] = acc_block

    # Short-LN verdict strings are derived from the frozen ITR as well; legacy
    # artefacts still carry the one-sided / brute-force grades.
    sln_block = data.get("dimension_5_short_ln")
    grade_changed = False
    if isinstance(sln_block, dict) and sln_block.get("inflation_tendency_ratio") is not None:
        if not sln_block.get("ln_excluded"):
            new_grade = short_ln_grade(
                float(sln_block["inflation_tendency_ratio"]),
                ho_delta_pct=sln_block.get("ho_delta_pct"),
                is_brute_force_tap=bool(sln_block.get("is_brute_force_tap", False)),
            )
            if sln_block.get("immunity_grade") != new_grade:
                sln_block["immunity_grade"] = new_grade
                grade_changed = True
        # A missing max_absolute_delta means "not recorded", NOT "zero response":
        # defaulting to 0.0 asserted native immunity for the algorithm, which is
        # a factual claim the artefact never supported (CODE_REVIEW P2-23).
        if sln_block.get("max_absolute_delta") is not None:
            zero_response = float(sln_block["max_absolute_delta"]) < 1e-4
            if sln_block.get("has_native_immunity") != zero_response:
                sln_block["has_native_immunity"] = zero_response
                grade_changed = True

    updated = recompute_score_summary(
        ss,
        path,
        data.get("dimension_5_short_ln"),
        data.get("dimension_4_jitter"),
        stratified_subpattern_rmse=sub_rmse,
        stratified_subpattern_counts=sub_counts,
    )
    if updated is None:
        if grade_changed and not dry_run:
            _atomic_write(path, 
                json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
        return f"{path}: short-LN grade refreshed" if grade_changed else None

    prev = updated.pop("_previous")

    # Keep the authoritative measurement block in sync with the re-derived value.
    new_weighted = updated["accuracy"]["weighted_stratified_rmse"]
    dim1 = data.get("dimension_1_accuracy")
    if isinstance(dim1, dict):
        for key in (
            "weighted_stratified_rmse",
            "weighted_family_rmse",
            "stratified_subpattern_rmse",
            "stratified_subpattern_counts",
        ):
            value = (updated.get("accuracy") or {}).get(key)
            if value is not None:
                dim1[key] = value
        new_anchors = (updated.get("accuracy") or {}).get("raw_anchors")
        if new_anchors and not dim1.get("raw_anchors"):
            dim1["raw_anchors"] = new_anchors

    line = (
        f"{path}: total {prev['total_score']} -> {updated['total_score']} "
        f"(wRMSE {prev['weighted_rmse']} -> {new_weighted}, "
        f"ACC {prev['accuracy']} -> {updated['dimensions']['Ground-Truth Accuracy']})"
    )
    if not dry_run:
        data["score_summary"] = updated
        _atomic_write(path, 
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    return line


def _process_multitier_json(path: Path, dry_run: bool) -> list[str]:
    """Refresh each tier entry in a multi-tier summary from its sub-dir JSON.

    Runs *after* the single-tier pass, so the sub-dir JSON already carries the
    re-weighted values; we simply mirror them into the summary.  The sub-dir
    ``score_summary`` is re-derived here too, so a standalone run over a
    directory whose children were not yet touched still converges.
    """
    data = json.loads(path.read_text(encoding="utf-8"))
    tiers = data.get("tiers")
    if not isinstance(tiers, dict):
        return []

    base = path.parent
    subdir_map = {
        "all": "all",
        "number": "number_dan",
        "greek": "greek_dan",
        "inhuman": "inhuman_dan",
    }
    changes: list[str] = []
    for tier_key, entry in tiers.items():
        sub = subdir_map.get(tier_key)
        if not sub:
            continue
        sub_json = base / sub / "cab_benchmark_result.json"
        if not sub_json.is_file():
            continue
        sub_data = json.loads(sub_json.read_text(encoding="utf-8"))
        sub_ss = sub_data.get("score_summary") or {}

        # Re-derive from the raw per-pattern map in the sub-dir measurement block.
        # Merge (never replace) so ``domain_profile`` etc. survive.
        src_acc = sub_data.get("dimension_1_accuracy") or {}
        acc_block = dict(sub_ss.get("accuracy") or {})
        for key in (
            "stratified_rmse",
            "stratified_counts",
            "spearman_rho",
            "raw_anchors",
            "stratified_subpattern_rmse",
            "stratified_subpattern_counts",
        ):
            if acc_block.get(key) is None and src_acc.get(key) is not None:
                acc_block[key] = src_acc[key]
        if acc_block.get("weighted_stratified_rmse") is None:
            acc_block["weighted_stratified_rmse"] = src_acc.get(
                "weighted_stratified_rmse"
            )
        if acc_block.get("weighted_family_rmse") is None:
            acc_block["weighted_family_rmse"] = src_acc.get("weighted_family_rmse")

        sub_rmse = acc_block.get("stratified_subpattern_rmse")
        sub_counts = acc_block.get("stratified_subpattern_counts")
        if not sub_rmse:
            seeded = _csv_subpattern_stats(sub_json.parent / "predictions.csv")
            if seeded is not None:
                sub_rmse, sub_counts = seeded
        sub_ss["accuracy"] = acc_block

        refreshed = recompute_score_summary(
            sub_ss,
            sub_json,
            sub_data.get("dimension_5_short_ln"),
            # The jitter block was previously omitted here, so sub-tier AJ cells
            # kept their stale value while the total moved (CODE_REVIEW P2-24).
            sub_data.get("dimension_4_jitter"),
            stratified_subpattern_rmse=sub_rmse,
            stratified_subpattern_counts=sub_counts,
        )
        if refreshed is not None:
            refreshed.pop("_previous", None)
            sub_ss = refreshed
            if not dry_run:
                sub_data["score_summary"] = refreshed
                dim1 = sub_data.get("dimension_1_accuracy")
                if isinstance(dim1, dict):
                    for key in (
                        "weighted_stratified_rmse",
                        "weighted_family_rmse",
                        "stratified_subpattern_rmse",
                        "stratified_subpattern_counts",
                    ):
                        value = (refreshed.get("accuracy") or {}).get(key)
                        if value is not None:
                            dim1[key] = value
                    new_anchors = refreshed["accuracy"].get("raw_anchors")
                    if new_anchors and not dim1.get("raw_anchors"):
                        dim1["raw_anchors"] = new_anchors
                _atomic_write(sub_json, 
                    json.dumps(sub_data, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )

        new_total = sub_ss.get("total_score")
        if new_total is None:
            continue

        # Mirror only the balanced-RMSE scalar into the tier entry's accuracy
        # block; every other field there (domain_profile, calibrated_rmse, ...)
        # must be left untouched.
        entry_acc = dict(entry.get("accuracy") or {})
        new_weighted = (sub_ss.get("accuracy") or {}).get("weighted_stratified_rmse")
        old_weighted = entry_acc.get("weighted_stratified_rmse")
        old_total = entry.get("total_score")

        # Always mirror total AND dimension scores.  Syncing the dimensions only
        # when the total moved left stale per-dimension cells behind a fresh
        # total (observed: SPD showing 75.59 next to a total computed from
        # 57.92), which silently corrupted every regenerated table.
        new_dims = dict(sub_ss.get("dimensions") or {})
        if (
            old_total != new_total
            or old_weighted != new_weighted
            or dict(entry.get("dimension_scores") or {}) != new_dims
        ):
            entry["total_score"] = new_total
            entry["dimension_scores"] = new_dims
            entry_acc["weighted_stratified_rmse"] = new_weighted
            entry["accuracy"] = entry_acc
            changes.append(
                f"{path} [{tier_key}]: total {old_total} -> {new_total} "
                f"(wRMSE {old_weighted} -> {new_weighted})"
            )

    if changes and not dry_run:
        _atomic_write(path, 
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    return changes


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="preview changes only")
    parser.add_argument(
        "roots",
        nargs="*",
        default=None,
        help="result directories to process (default: every results_*/ in cwd)",
    )
    args = parser.parse_args()

    cwd = Path.cwd()
    roots = (
        [Path(p) for p in args.roots]
        if args.roots
        else sorted(p for p in cwd.glob("results_*") if p.is_dir())
    )
    if not roots:
        print("No result directories found.")
        return 1

    singles = 0
    multis = 0
    for root in roots:
        for json_path in sorted(root.rglob("cab_benchmark_result.json")):
            if _process_single_tier_json(json_path, args.dry_run):
                singles += 1
        for json_path in sorted(root.rglob("cab_multi_tier_summary.json")):
            for line in _process_multitier_json(json_path, args.dry_run):
                print(line)
                multis += 1

    mode = "DRY-RUN" if args.dry_run else "APPLIED"
    print(f"\n[{mode}] updated {singles} single-tier file(s), {multis} multi-tier entry/entries.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
