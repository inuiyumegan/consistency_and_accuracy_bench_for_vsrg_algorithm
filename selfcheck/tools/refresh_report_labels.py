#!/usr/bin/env python3
"""Refresh Markdown reports to the ACC-backbone / discount-beta model.

The composite score stopped being a weighted average on 2026-10-17: it is now
``ACC x PROD[1 - beta*(1 - s/100)]``.  ``recompute_scores.py`` rewrites the
JSON, but the already-rendered Markdown keeps the old wording ("权重 40%") and
the old numbers.  This tool back-fills both, **without re-running any
algorithm** -- every value comes from the sibling ``cab_benchmark_result.json``.

What it rewrites (single-tier reports):
  * section headers  "权重 X%"  ->  "折扣 β Y%"  (ACC -> "分数主干")
  * the executive scorecard header row and its data row
  * the pattern-balanced RMSE bullet
  * the short-LN immunity lines (grade + zero-response flag)

Multi-tier summaries: the per-tier ``综合得分`` bullets and the header note.

Idempotent. Use ``--dry-run`` to preview.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from cab.metrics.scoring import (  # noqa: E402
    BETA_INVERSION,
    BETA_JITTER,
    BETA_SHORT_LN,
    BETA_SPEED,
    BETA_CONTINUITY,
)

_DIM_ORDER = [
    "Ground-Truth Accuracy",
    "Anti-Rate-Inversion",
    "Anti-Short LN",
    "Local Continuity",
    "Computation Speed",
    "Anti-Jitter",
]

# Header keyword -> beta (None = backbone)
_HEADER_BETAS = {
    "维度二": BETA_INVERSION,
    "维度三": BETA_SHORT_LN,
    "维度四": BETA_CONTINUITY,
    "维度五": BETA_SPEED,
    "维度六": BETA_JITTER,
}

_SCORECARD_HEADER = (
    "| 标准化 CAB-Score (总分) | 准确性 (主干) "
    f"| 抗倒吸 (β {BETA_INVERSION * 100:g}%) "
    f"| 抗短面 (β {BETA_SHORT_LN * 100:g}%) "
    f"| 局部连续 (β {BETA_CONTINUITY * 100:g}%) "
    f"| 计算速度 (β {BETA_SPEED * 100:g}%) "
    f"| 抗抖动 (β {BETA_JITTER * 100:g}%) |"
)


def _fmt(value) -> str:
    if value is None:
        return "-"
    return f"{float(value):.1f}"


def _patch_single(md_path: Path, result_path: Path, dry_run: bool) -> list[str]:
    if not md_path.is_file() or not result_path.is_file():
        return []
    data = json.loads(result_path.read_text(encoding="utf-8"))
    ss = data.get("score_summary") or {}
    if not ss or ss.get("is_out_of_domain"):
        return []

    text = md_path.read_text(encoding="utf-8")
    orig = text
    changes: list[str] = []

    # 1) section headers: ", 权重 X%)" -> ", 折扣 β Y%)"
    for dim_key, beta in _HEADER_BETAS.items():
        text = re.sub(
            rf"({dim_key}[^\n]*?), 权重 [\d.]+%\)",
            rf"\1, 折扣 β {beta * 100:g}%)",
            text,
        )
    text = re.sub(
        r"(维度一[^\n]*?), 权重 [\d.]+%\)",
        r"\1, 分数主干，不参与折扣)",
        text,
    )

    # 2) executive scorecard header row
    # The scorecard header prefix varies across report vintages
    # ("标准化 CAB-Score (总分)" vs "CAB 总分"); match on its shape, then
    # normalise to one canonical form.
    text = re.sub(
        r"^\|[^|\n]*总分[^|\n]*\|[^\n]*准确性 \([^)]*\)[^\n]*$",
        _SCORECARD_HEADER,
        text,
        count=1,
        flags=re.M,
    )

    # 3) executive scorecard data row (the bold-total row right after the sep)
    dims = ss.get("dimensions") or {}
    new_row = (
        f"| **`{ss.get('total_score'):.1f}`** / 100 | "
        + " | ".join(_fmt(dims.get(k)) for k in _DIM_ORDER)
        + " |"
    )
    text = re.sub(
        r"^\| \*\*`[\d.]+`\*\* / 100 \|.*$", new_row, text, count=1, flags=re.M
    )

    # 4) balanced RMSE bullet (rewrite label + value to the 2026-10-18 wording)
    acc = ss.get("accuracy") or {}
    wrmse = acc.get("weighted_stratified_rmse") or (data.get("dimension_1_accuracy") or {}).get(
        "weighted_stratified_rmse"
    )
    if wrmse is not None:
        text = re.sub(
            r"\*\*(?:子键型加权 RMSE \(Sub-Pattern Weighted RMSE[^*]*\)|键型加权 RMSE \(Weighted Stratified RMSE\))\*\*: `[\d.]+`",
            "**子键型加权 RMSE (Sub-Pattern Weighted RMSE, 家族权重 × 族内 3:1)**: "
            f"`{float(wrmse):.4f}`",
            text,
        )

    # 5) short-LN block: grade + zero-response wording
    sln = data.get("dimension_5_short_ln") or {}
    grade = sln.get("immunity_grade")
    if grade:
        text = re.sub(
            r"(- \*\*短面鲁棒性评级\*\*: \*\*`)[^`]*(`\*\*)",
            rf"\g<1>{grade}\g<2>",
            text,
        )
    if "is_brute_force_tap" in sln or "has_native_immunity" in sln:
        zero = bool(sln.get("has_native_immunity"))
        text = re.sub(
            r"- \*\*(原生短面免疫判定 \(Native Immunity\)|零响应判定 \(Zero-Response Probe\))\*\*: `[^`]*`",
            "- **零响应判定 (Zero-Response Probe)**: "
            f"`{'是 (输出完全未变化)' if zero else '否 (输出有变化)'}`",
            text,
        )
        text = re.sub(
            r"- \*\*短面鲁棒性评级\*\*: \*\*`([^`]*)`\*\*",
            r"- **双侧容差带评级 (Two-Sided Band)**: **`\1`**",
            text,
        )

    # 6) subtier note (old renormalisation wording)
    text = text.replace(
        "> **注**: 当前档位为子难度档位，权重重新分配为静态 4 维度 "
        "(ACC 66.67%, ASLN 20%, SPD 6.67%, AJ 6.67%)，动态倍速测试 "
        "(抗倒吸/局部连续) 不在此档位单独计算。",
        "> **注**: 当前档位为子难度档位。总分 = ACC × Π[1 − β·(1 − s/100)]，"
        "仅对已评测的 ASLN / SPD / AJ 施加折扣；动态倍速维度（抗倒吸 / 局部连续）"
        "不在此档位评测，其折扣直接不参与乘积（无需重新归一化）。",
    )

    if text != orig:
        changes.append(f"{md_path} (scorecard/header)")
        if not dry_run:
            md_path.write_text(text, encoding="utf-8")
    return changes


def _patch_multi(md_path: Path, root: Path, dry_run: bool) -> list[str]:
    if not md_path.is_file():
        return []
    text = md_path.read_text(encoding="utf-8")
    orig = text
    tier_dirs = ["all", "number_dan", "greek_dan", "inhuman_dan"]

    totals = []
    for sub in tier_dirs:
        rp = root / sub / "cab_benchmark_result.json"
        if not rp.is_file():
            return []
        ss = json.loads(rp.read_text(encoding="utf-8")).get("score_summary") or {}
        totals.append(ss.get("total_score"))

    it = iter(totals)
    def _sub(m):
        try:
            val = next(it)
        except StopIteration:
            return m.group(0)
        return f"{m.group(1)}{val:.1f}` / 100**"

    text = re.sub(r"(- \*\*综合得分\*\*: \*\*`)[\d.]+` / 100\*\*", _sub, text)

    if text != orig:
        if not dry_run:
            md_path.write_text(text, encoding="utf-8")
        return [f"{md_path} (tier totals)"]
    return []


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("roots", nargs="*", default=None)
    args = ap.parse_args()

    cwd = Path.cwd()
    roots = [Path(p) for p in args.roots] if args.roots else sorted(
        p for p in cwd.glob("results_*") if p.is_dir()
    )
    if not roots:
        print("No result directories found.")
        return 1

    changed = 0
    for root in roots:
        for md in sorted(root.rglob("CAB_BENCHMARK_REPORT.md")):
            changed += len(_patch_single(md, md.parent / "cab_benchmark_result.json", args.dry_run))
        for md in sorted(root.glob("CAB_MULTI_TIER_SUMMARY.md")):
            changed += len(_patch_multi(md, md.parent, args.dry_run))

    mode = "DRY-RUN" if args.dry_run else "APPLIED"
    print(f"[{mode}] refreshed {changed} file(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
