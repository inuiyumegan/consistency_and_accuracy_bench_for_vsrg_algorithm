#!/usr/bin/env python3
"""Regenerate the README scoreboard fragments from `results_<algo>_standard/`.

Emits (markdown, zh + en variants):

  A. the cross-algorithm main table rows (all-range, six dimensions)
  B. the three sub-range tables (number / greek / inhuman, static four dims)
  C. the domain-fitness profile rows (strengths / adequate / weaknesses)

The surrounding prose is curated by hand — this tool only produces the table
rows and section headers so the numbers always come straight from the JSON
artefacts (never re-typed).

Usage:
    python3 selfcheck/scripts/generate_scoreboard_tables.py > /tmp/scoreboard.md
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# results dir -> stable display override (JSON's own "algorithm" wins unless set)
ALGORITHMS = [
    ("results_arily_standard", None),
    ("results_sunny-rs_standard", None),
    ("results_interlude_standard", None),
    # The repository is acarranzao1a-png/Dan-Overlay, but the estimator itself
    # is called ISOR (its 4K rice engine, src/08_isor_engine/) -- 3.3.1 is the
    # E4 MoE + Phys96 build that supersedes the pre-3.3 one.
    ("results_dan-overlay_3.3.1_standard", "ISOR"),
    ("results_mixed_standard", None),
    ("results_daniel_standard", None),
    ("results_companella_standard", None),
    ("results_minacalc_0.68_standard", "MinaCalc-0.68.0"),
    ("results_minacalc_0.70_standard", "MinaCalc-0.70.0"),
    ("results_minacalc_standard", "MinaCalc-0.72.3"),
    ("results_minacalc_0.74_standard", "MinaCalc-0.74.0"),
    ("results_minacalc_0.75_standard", "MinaCalc-0.75.0"),
    # Treestar's v4 output lands in the historical directory name; the run
    # itself is the 1102/1106 batch produced after the --server mode was
    # abandoned (see cab/cli.py treestar branch).
    ("results_treestar_standard", "osu-star-web (Treestar)"),
    ("results_xdc1_standard", "xdc1"),
    ("results_enissay_experimental_standard", "Enissay-Experimental"),
    ("results_enissay_test_standard", "Enissay-Test"),
    # Quaver's Keys difficulty processor reports version 0.0.5 (early and
    # explicitly experimental upstream). Its rating is on Quaver's own scale,
    # not dan/ND, so it runs with --scale non-nd and carries no declared scope.
    ("results_quaver_standard", "Quaver"),
    # Koishi 5.1 (the AquaCrest successor). AIN needs the unclamped build: the
    # shipped model refuses readings above ND 17, which truncates the rate sweep
    # exactly where inversion would appear. See notes/koishi_scope_patch.md.
    ("results_koishi_unclamped_standard", "Koishi"),
    ("results_osu-official_standard", "osu!lazer (Official)"),
    # Historical reference variant: the official mania algorithm as of ppy/osu
    # tag 2023.815.0, i.e. immediately before ppy/osu#24109 (LN value scaling).
    # Kept in the table for comparison but not a current algorithm.
    ("results_osu-mania-former_standard", "osu!mania (pre-#24109)"),
    # Historical reference variant: molneya/osu branch `holds-fix`, i.e. the
    # LN hold-window correction applied on top of ppy/osu.  Like pre-#24109 it
    # sits in the table to show what that one change did, not as a current
    # algorithm.
    ("results_osu-hold-fix_standard", "osu!mania (holds-fix)"),
]

# Scope columns for the main table (declared-scope readings on the CURRENT batch).
#
# ISACC is the *in-scope* Accuracy sub-score: the ACC formula (60*rho^2 plus
# 40*exp(-1.2*max(0, wRMSE-0.3))) evaluated on the charts left inside the
# declared scope, with calibration anchors re-fitted on that subset **and the
# structural-inversion penalty recomputed from those in-scope anchors**.  The
# full-run penalty is never reused -- a declaration that removes the charts
# responsible for a dip leaves a largely monotonic anchor sequence, so reusing
# it would charge the same defect twice.
#
# Do not hand-edit these: run `python3 selfcheck/scripts/refresh_isacc.py`
# (add --check in CI to catch drift).  It re-derives every value from the
# current results dirs' predictions.csv.
#
# "排除 LN" excludes LN *content*, i.e. pattern == ln AND the LN dan courses
# (pattern == course / subPattern == ln course).  At 832 charts the only
# LN-course chart was still filed under ln and got excluded anyway; once the
# dan courses moved to course, a literal pattern:ln filter let 24 hard LN
# charts back in and dropped Dan-Overlay from 96.6 to 90.1.
SCOPE_INFO = {
    # Mixed: Roxy — the high-difficulty arm — declares a numeric window of
    # [11, 17) (Alpha Low .. Emik Zeta high); outside it the result is routed
    # back to Azusa. Matched here as ND in [11, 17) with LN content excluded.
    "Mixed": ("95.11", "排除 LN；11 ≤ ND < 17"),
    "Daniel": ("91.43", "排除 LN；ND ≥ 10.5"),
    "xdc1": ("94.44", "排除 LN；ND ≥ 10.5"),
    "Companella": ("88.26", "排除 LN；2 < ND < 15"),
    "MinaCalc-0.68.0": ("83.68", "排除 LN、jack"),
    "MinaCalc-0.70.0": ("76.97", "排除 LN、jack"),
    "MinaCalc-0.72.3": ("78.67", "排除 LN、jack"),
    "MinaCalc-0.74.0": ("80.09", "排除 LN、jack"),
    "MinaCalc-0.75.0": ("80.45", "排除 LN、jack"),
    "ISOR": ("98.60", "排除 LN；10.5 ≤ ND ≤ 16.5"),
    "Koishi": ("98.63", "排除 LN；11 ≤ ND < 17"),
}

ALGO_INFO = {
    "Arily": {
        "author_zh": "[arily（阿日）](https://github.com/arily)",
        "author_en": "[arily](https://github.com/arily)",
        "repo": "[ppy-sb/rosu-pp](https://github.com/ppy-sb/rosu-pp)",
        "url": "https://github.com/ppy-sb/rosu-pp",
    },
    "xdc1": {
        "author_zh": "[TheBagelOfMan](https://github.com/TheBagelOfMan)",
        "author_en": "[TheBagelOfMan](https://github.com/TheBagelOfMan)",
        "repo": "[TheBagelOfMan/xdc1](https://github.com/TheBagelOfMan/xdc1)",
        "url": "https://github.com/TheBagelOfMan/xdc1",
    },
    "Koishi": {
        "author_zh": "[AquaStoneLZS](https://github.com/AquaStoneLZS)（前身 AquaCrest）",
        "author_en": "[AquaStoneLZS](https://github.com/AquaStoneLZS) (formerly AquaCrest)",
        "repo": "[AquaStoneLZS/Koishi](https://github.com/AquaStoneLZS/Koishi)",
        "url": "https://github.com/AquaStoneLZS/Koishi",
    },
    "Quaver": {
        "author_zh": "[Quaver](https://github.com/Quaver) 开发组（Keys 难度处理器 v0.0.5）",
        "author_en": "[Quaver](https://github.com/Quaver) team (Keys difficulty processor v0.0.5)",
        "repo": "[Quaver/Quaver.API](https://github.com/Quaver/Quaver.API)",
        "url": "https://github.com/Quaver/Quaver",
    },
    "Enissay-Experimental": {
        "author_zh": "[Enissay](https://github.com/EnissayDev)（`mania-rework-experimental` 分支）",
        "author_en": "[Enissay](https://github.com/EnissayDev) (`mania-rework-experimental` branch)",
        "repo": "[EnissayDev/osu](https://github.com/EnissayDev/osu/tree/mania-rework-experimental)",
        "url": "https://github.com/EnissayDev/osu/tree/mania-rework-experimental",
    },
    "Enissay-Test": {
        "author_zh": "[Enissay](https://github.com/EnissayDev)（`enissay-mania-sr-rework-test` 分支）",
        "author_en": "[Enissay](https://github.com/EnissayDev) (`enissay-mania-sr-rework-test` branch)",
        "repo": "[EnissayDev/osu](https://github.com/EnissayDev/osu/tree/enissay-mania-sr-rework-test)",
        "url": "https://github.com/EnissayDev/osu/tree/enissay-mania-sr-rework-test",
    },
    "Star-Rating-Rebirth": {
        "author_zh": "[[Crz]sunnyxxy](https://github.com/sunnyxxy)（Rust 移植：[兔肉](https://github.com/TrueRou)）",
        "author_en": "[[Crz]sunnyxxy](https://github.com/sunnyxxy) (Rust port: [TuRou](https://github.com/TrueRou))",
        "repo": "[sunnyxxy/Star-Rating-Rebirth](https://github.com/sunnyxxy/Star-Rating-Rebirth)",
        "url": "https://github.com/sunnyxxy/Star-Rating-Rebirth",
    },
    "Mixed": {
        "author_zh": "[Leo_Black (LeoBlackMT)](https://github.com/LeoBlackMT)",
        "author_en": "[Leo_Black (LeoBlackMT)](https://github.com/LeoBlackMT)",
        "repo": "[LeoBlackMT/osumania_map_analyser](https://github.com/LeoBlackMT/osumania_map_analyser)",
        "url": "https://github.com/LeoBlackMT/osumania_map_analyser",
    },
    "ISOR": {
        "author_zh": "[acarranzao1a-png](https://github.com/acarranzao1a-png)（仓库名 Dan-Overlay）",
        "author_en": "[acarranzao1a-png](https://github.com/acarranzao1a-png) (repository: Dan-Overlay)",
        "repo": "[acarranzao1a-png/Dan-Overlay](https://github.com/acarranzao1a-png/Dan-Overlay)",
        "url": "https://github.com/acarranzao1a-png/Dan-Overlay",
    },
    "osu-star-web (Treestar)": {
        "author_zh": "[sky2002](https://github.com/sky2002)",
        "author_en": "[sky2002](https://github.com/sky2002)",
        "repo": "[sky2002/osu-star-web](https://github.com/sky2002/osu-star-web)",
        "url": "https://github.com/sky2002/osu-star-web",
    },
    "Daniel": {
        "author_zh": "[TheBagelOfMan](https://github.com/TheBagelOfMan)",
        "author_en": "[TheBagelOfMan](https://github.com/TheBagelOfMan)",
        "repo": "[TheBagelOfMan/Daniel](https://github.com/TheBagelOfMan/Daniel)",
        "url": "https://github.com/TheBagelOfMan/Daniel",
    },
    "Companella": {
        "author_zh": "[Leyna (leyna64)](https://github.com/leyna64)",
        "author_en": "[Leyna (leyna64)](https://github.com/leyna64)",
        "repo": "[leyna64/companella](https://github.com/leyna64/companella)",
        "url": "https://github.com/leyna64/companella",
    },
    "YAVSRG-Interlude": {
        "author_zh": "[YAVSRG 团队 / kbackend](https://github.com/YAVSRG)",
        "author_en": "[YAVSRG Team / kbackend](https://github.com/YAVSRG)",
        "repo": "[YAVSRG/Interlude](https://github.com/YAVSRG/Interlude)",
        "url": "https://github.com/YAVSRG/Interlude",
    },
    "osu!lazer (Official)": {
        "author_zh": "[ppy / osu! 团队](https://github.com/ppy)",
        "author_en": "[ppy / osu! team](https://github.com/ppy)",
        "repo": "[ppy/osu](https://github.com/ppy/osu)",
        "url": "https://github.com/ppy/osu",
    },
    "MinaCalc-0.68.0": {
        "author_zh": "[etternagame](https://github.com/etternagame)",
        "author_en": "[etternagame](https://github.com/etternagame)",
        "repo": "[etternagame/etterna](https://github.com/etternagame/etterna)",
        "url": "https://github.com/etternagame/etterna",
    },
    "MinaCalc-0.70.0": {
        "author_zh": "[etternagame](https://github.com/etternagame)",
        "author_en": "[etternagame](https://github.com/etternagame)",
        "repo": "[etternagame/etterna](https://github.com/etternagame/etterna)",
        "url": "https://github.com/etternagame/etterna",
    },
    "MinaCalc-0.72.3": {
        "author_zh": "[etternagame](https://github.com/etternagame)",
        "author_en": "[etternagame](https://github.com/etternagame)",
        "repo": "[etternagame/etterna](https://github.com/etternagame/etterna)",
        "url": "https://github.com/etternagame/etterna",
    },
    "MinaCalc-0.74.0": {
        "author_zh": "[etternagame](https://github.com/etternagame)",
        "author_en": "[etternagame](https://github.com/etternagame)",
        "repo": "[etternagame/etterna](https://github.com/etternagame/etterna)",
        "url": "https://github.com/etternagame/etterna",
    },
    "MinaCalc-0.75.0": {
        "author_zh": "[etternagame](https://github.com/etternagame)",
        "author_en": "[etternagame](https://github.com/etternagame)",
        "repo": "[etternagame/etterna](https://github.com/etternagame/etterna)",
        "url": "https://github.com/etternagame/etterna",
    },
    "osu!mania (pre-#24109)": {
        "author_zh": "[ppy / osu! 团队](https://github.com/ppy)（历史对照版本，tag 2023.815.0）",
        "author_en": "[ppy / osu! team](https://github.com/ppy) (Historical reference, tag 2023.815.0)",
        "repo": "[ppy/osu](https://github.com/ppy/osu)",
        "url": "https://github.com/ppy/osu",
    },
    "osu!mania (holds-fix)": {
        "author_zh": "[molneya](https://github.com/molneya)（历史对照分支，LN 修正）",
        "author_en": "[molneya](https://github.com/molneya) (Historical branch, LN fix)",
        "repo": "[molneya/osu](https://github.com/molneya/osu/tree/holds-fix)",
        "url": "https://github.com/molneya/osu/tree/holds-fix",
    },
}

# Algorithms whose model *refuses* LN charts outright (throws instead of
# returning a number), as opposed to merely declaring an LN-free scope. Only
# these get a warning mark beside the name: their ACC is computed on fewer
# charts than everyone else, so the number is not on the same footing.
#
# Measured 2026-11-30 on the 1106-chart batch: Koishi rejects 127 charts
# (lnRatio > 18% raises UnsupportedLN), leaving 979 scored. Every other
# algorithm answered all 1106 (treestar's 4 misses are timeouts on the longest
# dan courses, not refusals).
LN_REFUSING = {
    "Koishi": {"zh": "1", "en": "1", "note_zh": "拒绝 LN 谱", "note_en": "refuses LN charts"},
}

DIM_ORDER = [
    "Ground-Truth Accuracy",
    "Anti-Rate-Inversion",
    "Anti-Short LN",
    "Local Continuity",
    "Computation Speed",
    "Anti-Jitter",
]

SUBTIER_DIMS = [
    ("Ground-Truth Accuracy", "基准准确性<br>(ACC)", "Accuracy<br>(ACC)"),
    ("Anti-Short LN", "抗短面虚高<br>(ASLN)", "Anti-Short LN<br>(ASLN)"),
    ("Anti-Jitter", "抗抖动<br>(AJ)", "Anti-Jitter<br>(AJ)"),
]

TIER_ORDER = ["number", "greek", "inhuman"]
TIER_TITLE_ZH = {
    "number": "数字段（Number Dan，ND < 10.5，{n} 张）",
    "greek": "字母段（Greek Dan，10.5 ≤ ND ≤ 15.5，{n} 张）",
    "inhuman": "非人类段（Inhuman Dan，ND > 15.5，{n} 张）",
}
TIER_TITLE_EN = {
    "number": "Number Dan (ND < 10.5, {n} maps)",
    "greek": "Greek Dan (10.5 ≤ ND ≤ 15.5, {n} maps)",
    "inhuman": "Inhuman Dan (ND > 15.5, {n} maps)",
}

PATTERN_CN = {
    "jack": "叠键",
    "speed": "乱键",
    "stamina": "切换",
    "tech": "技巧",
    "ln": "面条",
    "course": "段位",
    "unsigned": "未分类",
}
PATTERN_ORDER = ["jack", "speed", "stamina", "tech", "ln", "course", "unsigned"]


def fmt(v) -> str:
    if v is None:
        return "—"
    return f"{float(v):.2f}"


def load() -> dict:
    entries = {}
    for dir_name, override in ALGORITHMS:
        d = ROOT / dir_name
        summary_path = d / "cab_multi_tier_summary.json"
        result_path = d / "cab_benchmark_result.json"
        if not summary_path.is_file():
            print(f"!! missing: {summary_path}", file=sys.stderr)
            continue
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        result = (
            json.loads(result_path.read_text(encoding="utf-8"))
            if result_path.is_file()
            else {}
        )
        name = override or summary.get("algorithm") or dir_name
        entries[name] = {
            "summary": summary,
            "result": result,
            "dir": dir_name,
        }
    return entries


def main() -> None:
    entries = load()
    if not entries:
        raise SystemExit("no results found")

    order = sorted(
        entries,
        key=lambda n: entries[n]["summary"]["tiers"]["all"]["total_score"],
        reverse=True,
    )

    out: list[str] = []

    _SCOPE_EN = {
        "排除 LN；ND ≥ 10.5": "Excl. LN; ND ≥ 10.5",
        "ND ≤ 15.5": "ND ≤ 15.5",
        "排除 LN": "Excl. LN",
        "排除 LN；10.5 ≤ ND ≤ 16.5": "Excl. LN; 10.5 ≤ ND ≤ 16.5",
        "排除 LN；2 < ND < 15": "Excl. LN; 2 < ND < 15",
        "4K；LN 比例 ≤ 18%": "4K; LN ratio ≤ 18%",
        "排除 LN；11 ≤ ND < 17": "Excl. LN; 11 ≤ ND < 17",
        "排除 LN、jack": "Excl. LN, jack",
        "Daniel 预设域（排除 LN；10.5 ≤ ND ≤ 18.5）": "Daniel's preset domain (excl. LN; 10.5 ≤ ND ≤ 18.5)",
    }

    def _num(cell: str):
        try:
            return float(str(cell).replace("*", "").strip())
        except (TypeError, ValueError):
            return None

    # ---------------- A. main table rows ----------------
    # Every numeric column gets its maximum bolded, so the best value in each
    # dimension is visible at a glance (ties are all bolded -- saturated
    # dimensions legitimately share the top value).
    for lang in ("zh", "en"):
        out.append(f"===== A. MAIN TABLE ROWS ({lang}) =====")
        table: list[list[str]] = []
        for name in order:
            t = entries[name]["summary"]["tiers"]["all"]
            dims = t["dimension_scores"]
            isacc, scope = SCOPE_INFO.get(name, ("—", "—"))
            if lang == "en":
                scope = _SCOPE_EN.get(scope, scope)
            link = ALGO_INFO.get(name, {}).get("url")
            display_name = f"[{name}]({link})" if link else name
            # Mark models that refuse LN charts: their ACC covers fewer charts
            # than the rest, so the score is not directly comparable.
            if name in LN_REFUSING:
                display_name += " †"
            table.append(
                [display_name, fmt(t["total_score"]), fmt(dims.get(DIM_ORDER[0])), isacc, scope]
                + [fmt(dims.get(k)) for k in DIM_ORDER[1:]]
            )

        # name=0, total=1, ACC=2, ISACC=3, scope=4, then the five remaining dims
        numeric_cols = [1, 2, 3] + list(range(5, 5 + len(DIM_ORDER) - 1))
        maxima = {}
        for col in numeric_cols:
            vals = [v for v in (_num(row[col]) for row in table) if v is not None]
            maxima[col] = max(vals) if vals else None

        for row in table:
            cells = list(row)
            for col in numeric_cols:
                peak = maxima[col]
                if peak is None:
                    continue
                value = _num(cells[col])
                if value is not None and abs(value - peak) < 1e-9:
                    cells[col] = f"**{cells[col]}**"
            out.append("| " + " | ".join(cells) + " |")
        out.append("")

    # ---------------- B. sub-range tables ----------------
    # Best available per-tier dataset size: the largest sample_count across all
    # runs.  A partially-failed run can only be smaller, so the max is the run
    # that evaluated the most charts and is the closest to the true dataset.
    dataset_counts: dict = {}
    for tier in TIER_ORDER:
        vals = []
        for _e in entries:
            try:
                _n = int(_e["summary"]["tiers"][tier].get("sample_count") or 0)
            except (KeyError, TypeError, ValueError):
                continue
            if _n > 0:
                vals.append(_n)
        if vals:
            dataset_counts[tier] = max(vals)
    for lang in ("zh", "en"):
        out.append(f"===== B. SUB-RANGE TABLES ({lang}) =====")
        for tier in TIER_ORDER:
            # Sample count comes from the dataset, not from whichever algorithm
            # happened to rank first: a partially-failed run used to rewrite the
            # README heading from "856 charts" to e.g. "156 charts" silently.
            t0 = entries[order[0]]["summary"]["tiers"][tier]
            n = dataset_counts.get(tier, t0.get("sample_count", "?"))
            title = (TIER_TITLE_ZH if lang == "zh" else TIER_TITLE_EN)[tier].format(n=n)
            out.append(f"### {title}")
            headers = (
                ["算法", "CAB 总分"]
                + [zh for _, zh, _ in SUBTIER_DIMS]
                if lang == "zh"
                else ["Algorithm", "Total"]
                + [en.replace("<br>", " ") for _, _, en in SUBTIER_DIMS]
            )
            out.append("| " + " | ".join(headers) + " |")
            out.append("| :--- | :---: | :---: | :---: | :---: |")
            # Each sub-range table ranks algorithms by its own total (leaders bolded).
            tier_order = sorted(
                order,
                key=lambda n: entries[n]["summary"]["tiers"][tier]["total_score"],
                reverse=True,
            )
            tier_bold = set(tier_order[:2])
            for name in tier_order:
                t = entries[name]["summary"]["tiers"][tier]
                dims = t["dimension_scores"]
                if t.get("is_out_of_domain"):
                    cells = ["—"] * 5
                else:
                    cells = [fmt(t["total_score"])] + [
                        fmt(dims.get(k)) for k, _, _ in SUBTIER_DIMS
                    ]
                if name in tier_bold:
                    disp = f"**{name}**"
                    cells[0] = f"**{cells[0]}**"
                else:
                    disp = name
                out.append("| " + " | ".join([disp] + cells) + " |")
            out.append("")

    # ---------------- C. domain profile rows ----------------
    for lang in ("zh", "en"):
        out.append(f"===== C. DOMAIN PROFILE ROWS ({lang}) =====")
        for name in order:
            dp = (
                entries[name]["result"]
                .get("dimension_1_accuracy", {})
                .get("domain_profile")
            )
            if not dp or not dp.get("has_judged"):
                out.append(f"| {name} | — | — | — |")
                continue

            verdicts = {v["pattern"]: v for v in dp.get("verdicts", [])}

            def cell(keys: list[str]) -> str:
                items = []
                for k in PATTERN_ORDER:
                    if k not in keys:
                        continue
                    v = verdicts.get(k, {})
                    ratio = v.get("ratio")
                    label = PATTERN_CN.get(k, k) if lang == "zh" else k
                    if ratio is None:
                        items.append(f"{label} {k}" if lang == "zh" else k)
                    else:
                        items.append(f"{label} {k} ({ratio:.2f}x)" if lang == "zh" else f"{k} ({ratio:.2f}x)")
                return "、".join(items) if items else "—"

            out.append(
                "| "
                + " | ".join(
                    [
                        name,
                        cell(dp.get("strengths", [])),
                        cell(dp.get("adequate", [])),
                        cell(dp.get("weaknesses", [])),
                    ]
                )
                + " |"
            )
    # ---------------- D. algorithm sources tables ----------------
    for lang in ("zh", "en"):
        out.append(f"===== D. ALGORITHM SOURCES TABLE ({lang}) =====")
        headers = (
            ["算法", "作者 / 维护团队", "开源仓库与链接"]
            if lang == "zh"
            else ["Algorithm", "Author / Maintainer", "Repository Link"]
        )
        out.append("| " + " | ".join(headers) + " |")
        out.append("| :--- | :--- | :--- |")
        for name in order:
            info = ALGO_INFO.get(name, {})
            author = info.get("author_zh" if lang == "zh" else "author_en", "—")
            repo = info.get("repo", "—")
            out.append(f"| **{name}** | {author} | {repo} |")
        out.append("")

    # ---------------- E. raw metrics tables ----------------
    # Speed is read straight from each algorithm's JSON.  The previous
    # hard-coded table disagreed with the artefacts for 3 of 4 entries (Arily
    # 0.0975 vs median 0.1930, MinaCalc 0.0129 vs 0.0554, lazer 0.1324 vs
    # 0.2811), while README claimed the column was the probe median.
    # CODE_REVIEW P1-39.
    RAW_SPEED_OVERRIDE: dict = {}
    for lang in ("zh", "en"):
        out.append(f"===== E. RAW METRICS TABLE ({lang}) =====")
        headers = (
            ["算法", "ND-RMSE ↓", "MAE ↓", "Spearman ρ ↑", "倒吸指数 ↓", "ITR %（诊断）", "短面 RMSE ↓", "粗糙度 ↓", "速度 ms/s ↓", "抖动 RMSE ↓"]
            if lang == "zh"
            else ["Algorithm", "ND-RMSE ↓", "MAE ↓", "Spearman ρ ↑", "Inversion idx ↓", "ITR % (diagnostic)", "Short-LN RMSE ↓", "Roughness ↓", "Speed ms/s ↓", "Jitter RMSE ↓"]
        )
        out.append("| " + " | ".join(headers) + " |")
        out.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
        for name in order:
            res = entries[name]["result"]
            d1 = res.get("dimension_1_accuracy", {})
            d2 = res.get("dimension_2_inversion", {})
            d3 = res.get("dimension_3_continuity", {})
            d4 = res.get("dimension_4_jitter", {})
            d5 = res.get("dimension_5_short_ln", {})
            d6 = res.get("dimension_6_speed", {})

            wrmse = f"{d1.get('weighted_stratified_rmse', 0.0):.4f}"
            mae = f"{d1.get('global_mae', 0.0):.3f}"
            rho = f"{d1.get('spearman_rho', 0.0):.3f}"
            inv = f"{d2.get('composite_inversion_index', 0.0):.2f}"
            itr = f"{d5.get('inflation_tendency_ratio', 0.0):.1f}"
            sln = f"{d5.get('short_ln_rmse', 0.0):.3f}"
            rough = f"{d3.get('mean_roughness', 0.0):.3f}"
            spd = RAW_SPEED_OVERRIDE.get(name, f"{d6.get('average_speed_ms_per_s', 0.0):.4f}")
            jit = f"{d4.get('jitter_rmse', 0.0):.3f}"

            out.append(f"| {name} | {wrmse} | {mae} | {rho} | {inv} | {itr} | {sln} | {rough} | {spd} | {jit} |")
        out.append("")

    print("\n".join(out))


if __name__ == "__main__":
    main()
