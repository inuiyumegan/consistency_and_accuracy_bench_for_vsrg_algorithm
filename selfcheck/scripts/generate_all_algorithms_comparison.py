import json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ALGO_METADATA = [
    ("arily", "Arily", "results_arily_standard"),
    ("sunny-rs", "Star-Rating-Rebirth", "results_sunny-rs_standard"),
    ("interlude", "YAVSRG-Interlude", "results_interlude_standard"),
    ("dan-overlay", "Dan-Overlay", "results_dan-overlay_standard"),
    ("mixed", "Mixed Estimator", "results_mixed_standard"),
    ("daniel", "Daniel", "results_daniel_standard"),
    ("companella", "Companella", "results_companella_standard"),
    ("minacalc", "MinaCalc-0.72.3", "results_minacalc_standard"),
    ("treestar", "osu-star-web", "results_treestar_standard"),
    ("osu-official", "osu!lazer (Official)", "results_osu-official_standard"),
    ("osu-mania-former", "osu!mania (pre-#24109)", "results_osu-mania-former_standard"),
]

root = Path(__file__).resolve().parent.parent.parent
# Output location: $CAB_COMPARE_OUT, or the first CLI argument, or the repo's
# charts/compare folder.  A hard-coded home directory made this script fail (or
# pollute someone else's HOME) on every other machine (CODE_REVIEW P1-46).
import os
import sys

_default_out = root / "selfcheck/charts/compare"
artifact_dir = Path(
    os.environ.get("CAB_COMPARE_OUT")
    or (sys.argv[1] if len(sys.argv) > 1 else _default_out)
).expanduser()
artifact_dir.mkdir(parents=True, exist_ok=True)

data = {}
for algo_id, display_name, res_dir in ALGO_METADATA:
    json_path = root / res_dir / "cab_multi_tier_summary.json"
    if json_path.exists():
        with open(json_path, "r", encoding="utf-8") as fp:
            data[algo_id] = {
                "display_name": display_name,
                "dir": res_dir,
                "json": json.load(fp)
            }

print(f"Loaded {len(data)} algorithm results.")

# Sort algorithms by All-Range CAB-Score descending
sorted_algos = sorted(
    data.keys(),
    key=lambda a: data[a]["json"]["tiers"]["all"]["total_score"],
    reverse=True
)

# -------------------------------------------------------------
# Plot 1: Overall CAB-Score Ranking (Horizontal Bar Chart)
names = [data[a]["display_name"] for a in reversed(sorted_algos)]
scores = [data[a]["json"]["tiers"]["all"]["total_score"] for a in reversed(sorted_algos)]


def score_to_grade(s: float) -> str:
    if s >= 90:
        return "S+"
    if s >= 80:
        return "S"
    if s >= 70:
        return "A"
    if s >= 60:
        return "B"
    if s >= 50:
        return "C"
    return "D"


grades = [score_to_grade(s) for s in scores]

plt.figure(figsize=(10, max(5.5, len(names) * 0.52)), dpi=150)

grade_colors = {
    "S+": "#F59E0B",
    "S": "#EAB308",
    "A": "#3B82F6",
    "B": "#8B5CF6",
    "C": "#10B981",
    "D": "#EF4444",
}
colors = [grade_colors.get(g, "#6B7280") for g in grades]

y_pos = np.arange(len(names))
bars = plt.barh(y_pos, scores, color=colors, alpha=0.88, edgecolor="white", height=0.65)
plt.yticks(y_pos, names, fontsize=10.5, fontweight="bold")
plt.xlabel("Standardized CAB-Score (0 - 100 points)", fontsize=10.5, fontweight="bold")
plt.title(f"CAB-VA Master Benchmark Ranking ({len(names)} Algorithms)", fontsize=13, fontweight="bold", pad=12)
plt.xlim(0, 105)
plt.grid(axis="x", linestyle=":", alpha=0.6)

for bar, s, g in zip(bars, scores, grades):
    w = bar.get_width()
    plt.text(w + 1.2, bar.get_y() + bar.get_height() / 2, f"{s:.1f}  [{g}]",
             va="center", ha="left", fontsize=9.5, fontweight="bold", color="#1F2937")

plt.tight_layout()
p1_path = artifact_dir / "all_algorithms_ranking_bar.png"
plt.savefig(p1_path)
plt.close()
print(f"Saved: {p1_path}")

# -------------------------------------------------------------
# Plot 2: 6-Dimension Grouped Bar Chart
# -------------------------------------------------------------
plt.figure(figsize=(15, 6.5), dpi=150)
dimensions = [
    "Ground-Truth Accuracy",
    "Anti-Rate-Inversion",
    "Anti-Short LN",
    "Local Continuity",
    "Computation Speed",
    "Anti-Jitter",
]
# Weight tags mirror cab.metrics.scoring (2026-10-17 rebalance: 50 / 15 / 15 / 10 / 5 / 5).
dim_labels = [
    "Accuracy\n(50%)",
    "Anti-Inversion\n(15%)",
    "Anti-Short LN\n(15%)",
    "Continuity\n(10%)",
    "Speed\n(5%)",
    "Anti-Jitter\n(5%)",
]

n_dims = len(dimensions)
n_algos = len(sorted_algos)
x = np.arange(n_dims)
bar_width = 0.85 / n_algos

palette = [
    "#EAB308",  # Amber/Gold
    "#3B82F6",  # Blue
    "#6366F1",  # Indigo
    "#8B5CF6",  # Purple
    "#06B6D4",  # Cyan
    "#10B981",  # Emerald
    "#EC4899",  # Pink
    "#EF4444",  # Red
    "#F97316",  # Orange
    "#14B8A6",  # Teal
    "#64748B",  # Slate
]

for i, a_id in enumerate(sorted_algos):
    entry = data[a_id]
    scores = [
        entry["json"]["tiers"]["all"]["dimension_scores"].get(d, 0.0) or 0.0
        for d in dimensions
    ]
    offset = (i - (n_algos - 1) / 2) * bar_width
    plt.bar(
        x + offset,
        scores,
        width=bar_width,
        label=f"{entry['display_name']} ({entry['json']['tiers']['all']['total_score']:.1f})",
        color=palette[i % len(palette)],
        alpha=0.9,
        edgecolor="white",
        linewidth=0.8,
    )

plt.xticks(x, dim_labels, fontsize=10, fontweight="bold")
plt.ylabel("Standardized Score (0 - 100 points)", fontsize=10, fontweight="bold")
plt.title(f"Six-Dimension Performance Comparison across All {len(sorted_algos)} Algorithms (All Range)", fontsize=13, fontweight="bold", pad=12)
plt.ylim(0, 115)
plt.grid(axis="y", linestyle=":", alpha=0.6)
plt.legend(frameon=True, facecolor="white", edgecolor="#E5E7EB", loc="upper right", fontsize=8.0, ncol=2)
plt.tight_layout()
p2_path = artifact_dir / "all_algorithms_dimension_breakdown.png"
plt.savefig(p2_path)
plt.close()
print(f"Saved: {p2_path}")

# -------------------------------------------------------------
# Plot 3: 4-Tier Difficulty Fitness (All, Number, Greek, Inhuman)
# -------------------------------------------------------------
plt.figure(figsize=(15, 6), dpi=150)
tier_keys = ["all", "number", "greek", "inhuman"]
tier_names = [
    "All Range (>= -2.5)\n[6 Dimensions]",
    "Number Dan ([-2.5, 10.5))\n[4 Dimensions]",
    "Greek Dan ([10.5, 15.5])\n[4 Dimensions]",
    "Inhuman Dan (> 15.5)\n[4 Dimensions]",
]

n_tiers = len(tier_keys)
x_tier = np.arange(n_tiers)
bar_width_tier = 0.85 / n_algos

for i, a_id in enumerate(sorted_algos):
    entry = data[a_id]
    t_scores = []
    for tk in tier_keys:
        t_data = entry["json"]["tiers"].get(tk, {})
        t_scores.append(t_data.get("total_score", 0.0) if not t_data.get("is_out_of_domain", False) else 0.0)
    
    offset = (i - (n_algos - 1) / 2) * bar_width_tier
    plt.bar(
        x_tier + offset,
        t_scores,
        width=bar_width_tier,
        label=entry["display_name"],
        color=palette[i % len(palette)],
        alpha=0.9,
        edgecolor="white",
        linewidth=0.8,
    )

plt.xticks(x_tier, tier_names, fontsize=10, fontweight="bold")
plt.ylabel("Standardized Tier Score (0 - 100 points)", fontsize=10, fontweight="bold")
plt.title(f"Multi-Tier Difficulty Score Comparison across All {len(sorted_algos)} Algorithms", fontsize=13, fontweight="bold", pad=12)
plt.ylim(0, 115)
plt.grid(axis="y", linestyle=":", alpha=0.6)
plt.legend(frameon=True, facecolor="white", edgecolor="#E5E7EB", loc="upper right", fontsize=8.0, ncol=2)
plt.tight_layout()
p3_path = artifact_dir / "all_algorithms_tier_breakdown.png"
plt.savefig(p3_path)
plt.close()
print(f"Saved: {p3_path}")

print("All charts generated successfully in artifact directory.")
