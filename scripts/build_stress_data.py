#!/usr/bin/env python3
"""Build static dataset site/stress_data.json for the Extreme / Stress Diagnostics tab."""

from __future__ import annotations

import csv
import json
import math
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from cab.metrics.calibration import ScaleCalibrator

STRESS_MANIFEST = REPO_ROOT / "samples" / "stress" / "manifest.json"
STRESS_RESULTS_DIR = REPO_ROOT / "selfcheck" / "results_stress"
STANDARD_RESULTS_DIR = REPO_ROOT / "selfcheck" / "results_1686"
SITE_DATA_JSON = REPO_ROOT / "site" / "data.json"
OUT_JSON = REPO_ROOT / "site" / "stress_data.json"
TODO_DIR = REPO_ROOT / "selfcheck" / "todo"
STRESS_BG_DIR = REPO_ROOT / "site" / "stress_bgs"
BG_EVENT_RE = re.compile(r'(?m)^0,0,"([^"]+)"')

CHART_OVERRIDES: Dict[str, Dict[str, Any]] = {
    "kmlkmljkl - Puffs Rave": {
        "short": "Puffs Rave [SDVX]",
        "tags_zh": ["PP大丰收"],
        "tags_en": ["PP Farm"],
    },
    "DJ Technetium - Voyage 1969": {
        "short": "Voyage 1969 [2005]",
        "tags_zh": ["耐力满叠"],
        "tags_en": ["Extreme Stamina Densejack"],
    },
    "Lv.4 - Angel dust": {
        "short": "Angel dust [1.0x]",
        "tags_zh": ["耐力秒杀"],
        "tags_en": ["Stamina Vibro"],
    },
    "Various Artists - wds0 Dan - BOSS": {
        "short": "Firmament Castle Velier - Final Certificate",
        "tags_zh": ["我已经通过了最终的证明，现在我需要进入天空之城。"],
        "tags_en": ["I have passed the final proof, now I need to enter the Firmament Castle."],
    },
    "Upsilon - Vertex Beta": {
        "short": "Vertex Beta [Upsilon]",
        "tags_zh": ["耐力秒杀","Vibro Control"],
        "tags_en": ["Stamina Vibro","Vibro Control"],
    },
    "Silvia - Vertex BETA": {
        "short": "Vertex BETA [ATTang]",
        "tags_zh": ["满叠"],
        "tags_en": ["Densejack"],
    },
    "arpia97's Vibro Anthology": {
        "short": "Electric Butterfly [ATTang]",
        "tags_zh": ["秒杀"],
        "tags_en": ["Vibro"],
    },
    "nao.paradigm - Reincarnation": {
        "short": "Reincarnation [Challenge]",
        "tags_zh": ["神图"],
        "tags_en": ["S**t"],
    },
    "Sharpnel Sounds - We Luv Lama": {
        "short": "We Luv Lama [Challenge]",
        "tags_zh": ["IcuWorld"],
        "tags_en": ["IcuWorld"],
    },
    "12 - Shun no Shifudo": {
        "short": "Shun no Shifudo o Ikashita Kare Fumi Paeria",
        "tags_zh": ["Dense Vibro"],
        "tags_en": ["Dense Vibro"],
    },
    "Manowar - The Last Winged Unicorn": {
        "short": "Last Winged Unicorn [Lv.82]",
        "tags_zh": ["ATTang"],
        "tags_en": ["ATTang"],
    },
    "betcover!! - bosen": {
        "short": "bosen [ashi o awasete!]",
        "tags_zh": ["神图"],
        "tags_en": ["I love it."],
    },
    "Gems Pack 12 - LN Master 4th": {
        "short": "A Fool Moon Night",
        "tags_zh": ["Hello, hello,"],
        "tags_en": ["Hello, hello,"],
    },
    "ModelActriz - Doves": {
        "short": "Doves [A third of stars]",
        "tags_zh": ["神图"],
        "tags_en": ["Ranked"],
    },
    "Caravan 1.0x": {
        "short": "Caravan [[Crz]hibiki232]",
        "tags_zh": ["单轨纵"],
        "tags_en": ["One-Hand Vibro"],
    },
    "Camellia - Fastest Crash": {
        "short": "Fastest Crash [inteliser]",
        "tags_zh": ["最简单的3星图"],
        "tags_en": ["The easiest 3-star chart"],
    },
}


def fit_calibrator(algo_id: str) -> Dict[str, Any]:
    pred_csv = STANDARD_RESULTS_DIR / algo_id / "predictions.csv"
    exp_l, got_l, nd_l = [], [], []
    with pred_csv.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            try:
                e = float(row["expected"])
                g = float(row["got"])
                nd = float(row["numericdifficulty"])
            except (TypeError, ValueError, KeyError):
                continue
            if math.isfinite(e) and math.isfinite(g) and math.isfinite(nd):
                exp_l.append(e)
                got_l.append(g)
                nd_l.append(nd)

    exp_a = np.array(exp_l, dtype=float)
    got_a = np.array(got_l, dtype=float)
    nd_a = np.array(nd_l, dtype=float)
    is_nd = bool(np.allclose(got_a, nd_a, atol=1e-4))
    is_dan = bool((not is_nd) and np.allclose(got_a - 0.5, nd_a, atol=1e-4))
    stype = "nd" if is_nd else ("daniel" if is_dan else "non-nd")

    cal = ScaleCalibrator(min_cohort_size=3).calibrate(exp_a, got_a, is_nd_native=is_nd, scale_type=stype)

    # Compute stable tail secant slopes for extreme out-of-domain extrapolation
    # (prevents single-knot PCHIP edge derivative spikes when > max_algo_val).
    slope_high = 1.0
    slope_low = 1.0
    if not is_nd and not is_dan and cal.pava_anchors:
        pts = sorted((nd, val) for nd, val in cal.pava_anchors.items())
        if len(pts) >= 2:
            top_nd, top_val = pts[-1]
            mid_candidates = [p for p in pts if p[0] <= 13.5]
            mid_nd, mid_val = mid_candidates[-1] if mid_candidates else pts[0]
            if top_val > mid_val + 1e-6:
                slope_high = max(0.1, min(6.0, (top_nd - mid_nd) / (top_val - mid_val)))
            low_nd, low_val = pts[0]
            hi_low_candidates = [p for p in pts if p[0] >= 5.0]
            hl_nd, hl_val = hi_low_candidates[0] if hi_low_candidates else pts[-1]
            if hl_val > low_val + 1e-6:
                slope_low = max(0.1, min(6.0, (hl_nd - low_nd) / (hl_val - low_val)))

    return {"kind": stype, "cal": cal, "slope_high": slope_high, "slope_low": slope_low}


def predict_nd(cal_info: Dict[str, Any], raw_val: Optional[float]) -> Optional[float]:
    if raw_val is None or not math.isfinite(raw_val):
        return None
    kind = cal_info["kind"]
    if kind == "nd":
        return round(float(raw_val), 3)
    if kind == "daniel":
        return round(float(raw_val) - 0.5, 3)
    cal = cal_info["cal"]
    if cal.calibrator_fn is None:
        return round(float(raw_val), 3)
    if raw_val > cal.max_algo_val:
        val = cal.max_nd + cal_info["slope_high"] * (raw_val - cal.max_algo_val)
        return round(float(val), 3)
    if raw_val < cal.min_algo_val:
        val = cal.min_nd + cal_info["slope_low"] * (raw_val - cal.min_algo_val)
        return round(float(val), 3)
    val = float(cal.calibrator_fn(raw_val))
    return round(val, 3)


def ensure_bg_webp(raw_chart: Dict[str, Any]) -> Optional[str]:
    """Build (or reuse) a 640px WebP thumbnail under site/stress_bgs/<bid>.webp."""
    bid = raw_chart.get("bid")
    if not bid:
        return None
    rel_out = f"stress_bgs/{bid}.webp"
    dst = REPO_ROOT / "site" / rel_out
    if dst.is_file():
        return rel_out

    osu_path = REPO_ROOT / "samples" / "stress" / raw_chart["file"]
    if not osu_path.is_file() or not TODO_DIR.is_dir():
        return None

    text = osu_path.read_text(encoding="utf-8", errors="replace")
    m = BG_EVENT_RE.search(text)
    if not m:
        return None
    bg_name = m.group(1).strip()

    # Locate matching .osu folder inside selfcheck/todo by BeatmapID or filename
    src_img: Optional[Path] = None
    bid_marker = f"BeatmapID:{bid}"
    for cand_osu in TODO_DIR.glob("*/*.osu"):
        cand_txt = cand_osu.read_text(encoding="utf-8", errors="replace")[:2048]
        if bid_marker in cand_txt or cand_osu.name == raw_chart["file"]:
            parent = cand_osu.parent
            direct = parent / bg_name
            if direct.is_file():
                src_img = direct
                break
            for f in parent.iterdir():
                if f.is_file() and f.name.lower() == bg_name.lower():
                    src_img = f
                    break
            if src_img is not None:
                break

    if src_img is None:
        return None

    from PIL import Image

    STRESS_BG_DIR.mkdir(parents=True, exist_ok=True)
    with Image.open(src_img) as im:
        if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
            rgba = im.convert("RGBA")
            bg = Image.new("RGB", rgba.size, (15, 23, 42))
            bg.paste(rgba, mask=rgba.split()[3])
            rgb = bg
        else:
            rgb = im.convert("RGB")
        max_w = 640
        if rgb.width > max_w:
            new_h = max(1, round(rgb.height * max_w / rgb.width))
            rgb = rgb.resize((max_w, new_h), Image.Resampling.LANCZOS)
        rgb.save(dst, "WEBP", quality=82, method=6)
    return rel_out


def chart_meta(raw_chart: Dict[str, Any], idx: int) -> Dict[str, Any]:
    fname = raw_chart["file"]
    override = None
    for pat, ov in CHART_OVERRIDES.items():
        if pat.lower() in fname.lower():
            override = ov
            break
    short = override["short"] if override else f"{raw_chart['title']} [{raw_chart['version']}]"
    return {
        "idx": idx,
        "name": short,
        "file": fname,
        "title": raw_chart["title"],
        "artist": raw_chart["artist"],
        "version": raw_chart["version"],
        "bid": raw_chart["bid"],
        "bg": ensure_bg_webp(raw_chart),
        "notes": raw_chart["notes"],
        "ln_pct": raw_chart["ln_pct"],
        "duration_s": raw_chart["duration_s"],
        "nps": raw_chart["nps"],
        "od": raw_chart["od"],
        "bpm_min": raw_chart["bpm_min"],
        "bpm_max": raw_chart["bpm_max"],
        "note": raw_chart.get("note", ""),
        "tags_zh": override["tags_zh"] if override else [],
        "tags_en": override["tags_en"] if override else [],
    }


def main() -> int:
    manifest = json.loads(STRESS_MANIFEST.read_text(encoding="utf-8"))
    site_data = json.loads(SITE_DATA_JSON.read_text(encoding="utf-8"))
    rates = [round(float(r), 2) for r in manifest["rates"]]
    charts = [chart_meta(c, i) for i, c in enumerate(manifest["charts"])]
    idx_100 = rates.index(1.0)
    idx_150 = rates.index(1.5)
    idx_075 = rates.index(0.75)

    # Sort charts cleanly by 1.0x NPS descending so most extreme charts lead
    # Wait: keep manifest indices aligned with raw/nd arrays, or reorder both?
    # Reordering by NPS descending makes the matrix & selector immediately intuitive!
    order = sorted(range(len(charts)), key=lambda i: (-charts[i]["nps"], -charts[i]["ln_pct"]))
    charts_sorted = []
    for new_i, old_i in enumerate(order):
        c = dict(charts[old_i])
        c["idx"] = new_i
        charts_sorted.append(c)

    algos_out = []
    for a in site_data["algorithms"]:
        aid = a["id"]
        stress_file = STRESS_RESULTS_DIR / f"{aid}.json"
        if not stress_file.is_file():
            print(f"[warn] missing stress file for {aid}", file=sys.stderr)
            continue
        sdoc = json.loads(stress_file.read_text(encoding="utf-8"))
        cal_info = fit_calibrator(aid)

        raw_sorted: List[List[Optional[float]]] = []
        nd_sorted: List[List[Optional[float]]] = []
        err_sorted: List[List[Optional[str]]] = []
        chart_stats: List[Dict[str, Any]] = []
        total_ok = 0
        refused_charts = 0
        total_invs = 0

        for old_i in order:
            r_row = [
                round(float(v), 4) if v is not None and math.isfinite(float(v)) else None
                for v in sdoc["raw"][old_i]
            ]
            e_row = sdoc["errors"][old_i]
            n_row = [predict_nd(cal_info, v) for v in r_row]
            raw_sorted.append(r_row)
            nd_sorted.append(n_row)
            err_sorted.append(e_row)

            ok_r = sum(1 for v in n_row if v is not None)
            total_ok += ok_r
            if ok_r == 0:
                refused_charts += 1

            invs = 0
            prev = None
            for v in n_row:
                if v is not None:
                    if prev is not None and v < prev - 0.02:
                        invs += 1
                    prev = v
            total_invs += invs

            nd_100 = n_row[idx_100]
            nd_150 = n_row[idx_150]
            nd_075 = n_row[idx_075]
            ratio_150_100 = (
                round(nd_150 / nd_100, 3)
                if nd_150 is not None and nd_100 is not None and nd_100 > 0.5
                else None
            )
            ratio_150_075 = (
                round(nd_150 / nd_075, 3)
                if nd_150 is not None and nd_075 is not None and nd_075 > 0.5
                else None
            )
            chart_stats.append({
                "ok": ok_r,
                "nd_100": nd_100,
                "raw_100": r_row[idx_100],
                "ratio_150_100": ratio_150_100,
                "ratio_150_075": ratio_150_075,
                "invs": invs,
            })

        algos_out.append({
            "id": aid,
            "name": a["name"],
            "total": a.get("total"),
            "scale_kind": cal_info["kind"],
            "ok_count": total_ok,
            "total_count": len(charts_sorted) * len(rates),
            "refused_charts": refused_charts,
            "total_invs": total_invs,
            "raw": raw_sorted,
            "nd": nd_sorted,
            "errors": err_sorted,
            "chart_stats": chart_stats,
        })

    payload = {
        "rates": rates,
        "charts": charts_sorted,
        "algorithms": algos_out,
    }
    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {OUT_JSON} ({OUT_JSON.stat().st_size / 1024:.1f} KB, {len(algos_out)} algos, {len(charts_sorted)} charts)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
