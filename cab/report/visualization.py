"""Visualization engine producing charts (Radar, Calibration, Rate Curves)."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional
import numpy as np

try:
    import matplotlib
    matplotlib.use("Agg")  # Non-interactive backend
    import matplotlib.pyplot as plt
    HAS_MPL = True
except ImportError:
    HAS_MPL = False

from cab.runner.config import (
    DEFAULT_TIERS,
    TIER_ALL,
    TIER_DEFINITIONS,
    TIER_GREEK,
    TIER_INHUMAN,
    TIER_NUMBER,
)
from cab.runner.suite import BenchmarkRunResult, MultiTierBenchmarkResult


def generate_all_plots(result: BenchmarkRunResult | MultiTierBenchmarkResult, output_dir: str | Path) -> Dict[str, str]:
    """Generate diagnostic plots and return mapping from plot name to absolute image path."""
    if not HAS_MPL:
        return {}

    out_dir = Path(output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    paths: Dict[str, str] = {}

    # 1. Radar Chart
    try:
        radar_path = out_dir / "cab_radar_chart.png"
        # Remove a stale chart first: if this run's plot fails, the report must
        # not link to the previous run's image.
        radar_path.unlink(missing_ok=True)
        plot_radar_chart(result, radar_path)
        if radar_path.exists():
            paths["radar"] = str(radar_path)
    except Exception as e:
        print(f"Warning: Failed to generate radar chart: {e}")

    # 2. Calibration Curve
    try:
        calib_path = out_dir / "cab_calibration_curve.png"
        calib_path.unlink(missing_ok=True)
        plot_calibration_curve(result, calib_path)
        # ND-native algorithms legitimately produce no calibration curve; only
        # register the path when a file was actually written.
        if calib_path.exists():
            paths["calibration"] = str(calib_path)
    except Exception as e:
        print(f"Warning: Failed to generate calibration curve: {e}")

    # 3. Inversion Profiles
    try:
        inv_path = out_dir / "cab_inversion_profiles.png"
        inv_path.unlink(missing_ok=True)
        plot_inversion_profiles(result, inv_path)
        if inv_path.exists():
            paths["inversion"] = str(inv_path)
    except Exception as e:
        print(f"Warning: Failed to generate inversion profiles: {e}")

    # 4. Multi-Tier Comparison (if multi-tier result)
    if isinstance(result, MultiTierBenchmarkResult):
        try:
            comp_path = out_dir / "cab_multi_tier_comparison.png"
            comp_path.unlink(missing_ok=True)
            plot_multi_tier_comparison(result, comp_path)
            if comp_path.exists():
                paths["multi_tier_comparison"] = str(comp_path)
        except Exception as e:
            print(f"Warning: Failed to generate multi-tier comparison chart: {e}")

    return paths


def plot_radar_chart(result: BenchmarkRunResult, output_path: Path):
    _betas = getattr(result.score, "dimension_betas", {}) or {}

    def _wpct(name: str, fallback: str) -> str:
        v = _betas.get(name)
        return f"β {round(v * 100, 2):g}%" if v is not None else fallback

    # Only plot the dimensions actually evaluated in this slice.  Sub-tiers skip
    # AIN / CT / SP (cab.metrics.scoring reports None for them), and drawing
    # those axes at 0 would read as "scored zero" instead of "not evaluated".
    dim_scores = getattr(result.score, "dimension_scores", None) or {}
    specs = [
        ("Ground-Truth Accuracy", "Accuracy", None),
        ("Anti-Rate-Inversion", "Anti-Inversion", _wpct("Anti-Rate-Inversion", "β 15%")),
        ("Anti-Short LN", "Anti-Short LN", _wpct("Anti-Short LN", "β 15%")),
        ("Local Continuity", "Continuity", _wpct("Local Continuity", "β 10%")),
        ("Computation Speed", "Speed", _wpct("Computation Speed", "β 5%")),
        ("Anti-Jitter", "Anti-Jitter", _wpct("Anti-Jitter", "β 5%")),
    ]
    kept = [
        (label, tag, float(dim_scores[key]))
        for key, label, tag in specs
        if dim_scores.get(key) is not None
    ]
    if not kept:
        return
    categories = [
        f"{label}\n(backbone)" if tag is None else f"{label}\n({tag})"
        for label, tag, _ in kept
    ]
    scores = [value for *_, value in kept]

    num_vars = len(categories)
    angles = np.linspace(0, 2 * np.pi, num_vars, endpoint=False).tolist()
    scores += scores[:1]
    angles += angles[:1]

    fig, ax = plt.subplots(figsize=(6.5, 6.5), subplot_kw=dict(polar=True), dpi=150)
    ax.set_theta_offset(np.pi / 2)
    ax.set_theta_direction(-1)

    plt.xticks(angles[:-1], categories, color="#333333", size=9.5, weight="bold")
    ax.set_rlabel_position(0)
    plt.yticks([25, 50, 75, 100], ["25", "50", "75", "100"], color="#888888", size=8)
    plt.ylim(0, 100)

    # Plot data
    ax.plot(angles, scores, linewidth=2, linestyle="solid", color="#2563EB")
    ax.fill(angles, scores, color="#3B82F6", alpha=0.35)

    title = f"CAB-VA Score: {result.score.total_score:.1f}/100\nAlgorithm: {result.algorithm_name}"
    plt.title(title, size=12, color="#111827", weight="bold", y=1.1)
    plt.tight_layout()
    plt.savefig(output_path)
    plt.close(fig)


def plot_calibration_curve(result: BenchmarkRunResult, output_path: Path):
    calib = result.accuracy.calibration
    if calib.is_nd or not calib.raw_anchors:
        return

    raw_tiers = np.array(sorted(calib.raw_anchors.keys()))
    raw_vals = np.array([calib.raw_anchors[t] for t in raw_tiers])
    pava_vals = np.array([calib.pava_anchors.get(t, calib.raw_anchors[t]) for t in raw_tiers])

    fig, ax = plt.subplots(figsize=(8, 5), dpi=150)

    ax.scatter(raw_vals, raw_tiers, color="#9CA3AF", label="Raw Cohort Centroids", alpha=0.7, zorder=3)
    ax.step(pava_vals, raw_tiers, color="#EF4444", where="post", linestyle="--", label="Weighted PAVA Anchors", zorder=4)

    # Mapping curve
    if calib.conversion_formula == "daniel":
        x_dense = np.linspace(min(raw_vals), max(raw_vals), 200)
        y_ideal = x_dense - 0.5
        ax.plot(
            x_dense,
            y_ideal,
            color="#10B981",
            linewidth=2.5,
            label="Theoretical Conversion Standard: daniel - 0.5 = ND",
            zorder=5,
        )
        ax.scatter([15.5], [15.0], color="#F59E0B", s=80, zorder=6, label="Anchor Check: 15.5 <=> ND 15.0")
    elif calib.calibrator_fn:
        x_dense = np.linspace(min(pava_vals), max(pava_vals), 200)
        y_dense = calib.predict(x_dense)
        ax.plot(x_dense, y_dense, color="#2563EB", linewidth=2, label="Calibrated f_calib(y) -> ND", zorder=5)

    ax.set_xlabel(f"Algorithm Output ({result.algorithm_name})", fontsize=10, fontweight="bold")
    ax.set_ylabel("Ground Truth Difficulty (ND)", fontsize=10, fontweight="bold")
    ax.set_title("Cross-Scale Calibration: Cohort Centroids & PAVA Smoothing", fontsize=12, fontweight="bold")
    ax.grid(True, linestyle=":", alpha=0.6)
    ax.legend(frameon=True, facecolor="white", edgecolor="#E5E7EB")
    plt.tight_layout()
    plt.savefig(output_path)
    plt.close(fig)


def plot_inversion_profiles(result: BenchmarkRunResult, output_path: Path):
    from cab.runner.config import resolve_tier_rate_policy

    curves = result.rate_curves
    if not curves:
        return

    cfg = getattr(result, "config", None)
    tier_bounds = bool(getattr(cfg, "tier_rate_bounds", False))
    expected_by_name = {
        s.name: float(s.expected)
        for s in (getattr(result, "samples", None) or ())
    }
    eligible_names = [
        name
        for name in curves
        if (
            not tier_bounds
            or name not in expected_by_name
            or resolve_tier_rate_policy(
                expected_by_name[name],
                rate_min=float(getattr(cfg, "rate_min", 1.0)),
                rate_max=float(getattr(cfg, "rate_max", 2.0)),
                rate_max_greek=float(getattr(cfg, "rate_max_greek", 1.5)),
                rate_max_inhuman=float(getattr(cfg, "rate_max_inhuman", 1.25)),
                tier_rate_bounds=True,
            ).evaluate_dynamic_rates
        )
    ]
    pool_names = eligible_names if eligible_names else list(curves.keys())

    fig, ax = plt.subplots(figsize=(8, 5), dpi=150)

    # Pick up to 5 interesting curves from the AIN/CT-eligible pool
    worst_names = [m.map_name for m in result.inversion.worst_maps[:3]] if result.inversion is not None else []
    other_names = [k for k in pool_names if k not in worst_names][:3]
    selected_names = worst_names + other_names

    for name in selected_names[:6]:
        curve = curves[name]
        rates = [pt[0] for pt in curve]
        diffs = [pt[1] for pt in curve]
        is_worst = name in worst_names
        line_style = "--" if is_worst else "-"
        label = f"{name[:25]} (Inverted)" if is_worst else name[:25]
        ax.plot(rates, diffs, line_style, marker="o", markersize=3, label=label)

    ax.set_xlabel("Clock Rate Scaling Factor (r)", fontsize=10, fontweight="bold")
    ax.set_ylabel(f"Calculated Difficulty ({result.algorithm_name})", fontsize=10, fontweight="bold")
    title = (
        "Clock Rate Scaling Profiles (<10.5: 2.0x, 10.5-15.5: 1.5x)"
        if tier_bounds
        else "Clock Rate Scaling Profiles (1.0x - 2.0x)"
    )
    ax.set_title(title, fontsize=12, fontweight="bold")
    ax.grid(True, linestyle=":", alpha=0.6)
    ax.legend(fontsize=8, frameon=True, facecolor="white", edgecolor="#E5E7EB")
    plt.tight_layout()
    plt.savefig(output_path)
    plt.close(fig)


def plot_multi_tier_comparison(result: MultiTierBenchmarkResult, output_path: Path):
    """Generate multi-tier score breakdown grouped bar chart."""
    tier_order = [TIER_ALL, TIER_NUMBER, TIER_GREEK, TIER_INHUMAN]
    active_tiers = [t for t in tier_order if t in result.tier_results]
    if not active_tiers:
        return

    tier_labels = {
        TIER_ALL: "All Range (>= -2.5)",
        TIER_NUMBER: "Number Dan ([-2.5, 10.5))",
        TIER_GREEK: "Greek Dan ([10.5, 15.5])",
        TIER_INHUMAN: "Inhuman Dan (> 15.5)",
    }
    tier_colors = {
        TIER_ALL: "#2563EB",      # Blue
        TIER_NUMBER: "#10B981",   # Emerald
        TIER_GREEK: "#8B5CF6",    # Purple
        TIER_INHUMAN: "#EF4444",  # Red
    }

    # Compute the beta tags from the single source of truth (cab.metrics.scoring)
    # so the chart can never drift from the active scoring definition again.
    # beta = the discount applied when that dimension scores 0; ACC is the
    # backbone and carries no beta.
    from cab.metrics.scoring import (
        BETA_CONTINUITY,
        BETA_INVERSION,
        BETA_JITTER,
        BETA_SHORT_LN,
        BETA_SPEED,
    )

    def _pct(v: float) -> str:
        return f"β {round(v * 100, 2):g}%"

    # Only the four dimensions evaluated in EVERY slice.  AIN / CT / SP are
    # all-range-only (see cab.metrics.scoring): including them here drew a single
    # bar for All Range next to three empty slots, which reads as "scored 0"
    # rather than "not evaluated".  Their per-tier detail lives in the radar
    # charts instead.
    metrics = [
        "CAB-Score\n(Total)",
        "Accuracy\n(backbone)",
        f"Anti-Short LN\n({_pct(BETA_SHORT_LN)})",
        f"Anti-Jitter\n({_pct(BETA_JITTER)})",
    ]

    n_metrics = len(metrics)
    n_tiers = len(active_tiers)
    x = np.arange(n_metrics)
    width = 0.8 / n_tiers

    fig, ax = plt.subplots(figsize=(11, 6), dpi=150)

    for i, t_id in enumerate(active_tiers):
        tr = result.tier_results[t_id]
        raw_vals = [
            tr.score.total_score if not tr.score.is_out_of_domain else None,
            tr.score.s_accuracy if not tr.score.is_out_of_domain else None,
            tr.score.s_short_ln if not tr.score.is_out_of_domain else None,
            tr.score.s_jitter if not tr.score.is_out_of_domain else None,
        ]
        bar_heights = [(v if v is not None else 0.0) for v in raw_vals]

        offset = (i - (n_tiers - 1) / 2) * width
        rects = ax.bar(
            x + offset,
            bar_heights,
            width,
            label=f"{tier_labels.get(t_id, t_id)}",
            color=tier_colors.get(t_id, "#6B7280"),
            alpha=0.9,
            edgecolor="white",
            linewidth=1.2,
        )
        for val, rect in zip(raw_vals, rects):
            if val is not None:
                height = rect.get_height()
                ax.annotate(
                    f"{height:.0f}",
                    xy=(rect.get_x() + rect.get_width() / 2, height),
                    xytext=(0, 3),
                    textcoords="offset points",
                    ha="center",
                    va="bottom",
                    fontsize=7.5,
                    fontweight="bold",
                    color="#374151",
                )
            else:
                txt = "N/A" if tr.score.is_out_of_domain else "-"
                ax.annotate(
                    txt,
                    xy=(rect.get_x() + rect.get_width() / 2, 2.0),
                    xytext=(0, 3),
                    textcoords="offset points",
                    ha="center",
                    va="bottom",
                    fontsize=7.0,
                    color="#9CA3AF",
                )

    ax.set_ylabel("Standardized Score (0 - 100 pts)", fontsize=10, fontweight="bold")
    ax.set_title(
        f"CAB-VA Multi-Tier Benchmark Comparison: {result.algorithm_name} (Mode: {result.config.mode.upper()})",
        fontsize=12,
        fontweight="bold",
        pad=15,
    )
    ax.set_xticks(x)
    ax.set_xticklabels(metrics, fontsize=9.5, fontweight="bold")
    ax.set_ylim(0, 115)
    ax.grid(axis="y", linestyle=":", alpha=0.6)
    ax.legend(frameon=True, facecolor="white", edgecolor="#E5E7EB", loc="upper right")

    plt.tight_layout(rect=(0.0, 0.035, 1.0, 1.0))
    # AIN / CT / SP are scored in the All-Range slice only; without this line the
    # chart looks like the benchmark has only four dimensions.
    fig.text(
        0.5,
        0.012,
        "Anti-Inversion / Continuity / Speed are evaluated in the All-Range slice only "
        "(see the per-tier radar charts).",
        ha="center",
        va="bottom",
        fontsize=7.5,
        color="#6B7280",
    )
    plt.savefig(output_path)
    plt.close(fig)

