#!/usr/bin/env python3
"""Render per-algorithm expectation/prediction scatter pages.

For every algorithm in the standard scoreboard this emits one self-contained
HTML page (``charts/<slug>.html``) holding five scatter charts:

   全域 / 声明域 / 数字段 / 字母段 / 非人类段

Style follows the reference dashboard (LeoBlack's benchmark): dark surface,
x = predicted difficulty, y = expected difficulty, dashed y=x reference, and
four error bands coloured by ``|predicted - expected|``:

    exact  ≤ 0.20 · close ≤ 0.50 · moderate ≤ 1.00 · miss > 1.00

The x axis uses the *full-run* calibrated difficulty (``numericdifficulty``
from predictions.csv) for every slice, so a point keeps the same position no
matter which chart it appears in. That deliberately avoids re-fitting anchors
on a narrow slice, which can extrapolate wildly (see the filter-preset note).

Usage:
    python3 selfcheck/scripts/generate_scatter_pages.py [--out charts]
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import math
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]   # repository root (results_*/ live here)
PKG_ROOT = Path(__file__).resolve().parents[1]  # selfcheck/ — generated pages live here

# results dir -> (display name, slug)
ALGORITHMS: List[Tuple[str, str, str]] = [
    ("results_arily_standard", "Arily", "arily"),
    ("results_sunny-rs_standard", "Star-Rating-Rebirth", "star-rating-rebirth"),
    ("results_mixed_standard", "Mixed", "mixed"),
    ("results_daniel_standard", "Daniel", "daniel"),
    ("results_treestar_standard", "osu-star-web (Treestar)", "osu-star-web"),
    ("results_interlude_standard", "YAVSRG-Interlude", "interlude"),
    ("results_companella_standard", "Companella", "companella"),
    ("results_osu-official_standard", "osu!lazer (Official)", "osu-lazer"),
    ("results_minacalc_standard", "MinaCalc-0.72.3", "minacalc"),
    ("results_dan-overlay_standard", "Dan-Overlay", "dan-overlay"),
    ("results_osu-mania-former_standard", "osu!mania (pre-#24109)", "osu-mania-former"),
]

# Declared scope per algorithm, mirroring SCOPE_INFO in
# generate_scoreboard_tables.py. ``None`` = the algorithm declares nothing, so
# the 声明域 chart is omitted for it.
def _is_ln_row(r: dict) -> bool:
    """LN content = pattern ``ln`` OR any ``ln ...`` sub-pattern.

    ``ln course`` (the LN dan courses) lives in ``course/`` with
    pattern="course", subPattern="ln course"; a bare ``p != "ln"`` test kept it
    in scope and made this chart disagree with the ISACC column it claims to
    mirror (CODE_REVIEW P1-45).
    """
    return str(r.get("p", "")).lower() == "ln" or str(r.get("s", "")).lower().startswith("ln")


def _no_ln(r: dict) -> bool:
    return not _is_ln_row(r)


SCOPES: Dict[str, Optional[Tuple[str, Callable[[dict], bool]]]] = {
    "Mixed": ("排除 LN；11 ≤ ND < 17", lambda r: _no_ln(r) and 11.0 <= r["e"] < 17.0),
    "Daniel": ("排除 LN；ND ≥ 10.5", lambda r: _no_ln(r) and r["e"] >= 10.5),
    # Authoritative Companella predicate in generate_scoreboard_tables.py is
    # 2 < ND < 15, not "ND <= 15.5".
    "Companella": ("2 < ND < 15", lambda r: 2.0 < r["e"] < 15.0),
    "MinaCalc-0.72.3": ("排除 LN", _no_ln),
    "Dan-Overlay": ("排除 LN；10.5 ≤ ND ≤ 16.5", lambda r: _no_ln(r) and 10.5 <= r["e"] <= 16.5),
}

BANDS = [
    ("exact", "精准", "≤ 0.20", "#10b981"),
    ("close", "接近", "≤ 0.50", "#38bdf8"),
    ("moderate", "一般", "≤ 1.00", "#f59e0b"),
    ("miss", "误判", "> 1.00", "#f43f5e"),
]


def band_of(delta: float) -> str:
    if delta <= 0.2:
        return "exact"
    if delta <= 0.5:
        return "close"
    if delta <= 1.0:
        return "moderate"
    return "miss"


def load_rows(result_dir: Path) -> List[dict]:
    csv_path = result_dir / "all" / "predictions.csv"
    rows: List[dict] = []
    with csv_path.open(newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            try:
                exp = float(r["expected"])
                got = float(r["got"])
                pred = float(r["numericdifficulty"])
            except (KeyError, TypeError, ValueError):
                continue
            if not all(map(math.isfinite, (exp, got, pred))):
                continue
            d = abs(pred - exp)
            rows.append(
                {
                    "n": r["name"],
                    "e": round(exp, 3),
                    "g": round(pred, 3),      # calibrated prediction (x axis)
                    "raw": round(got, 3),
                    "d": round(d, 3),
                    "p": r["pattern"],
                    "s": r.get("subPattern", "") or "",
                    "b": band_of(d),
                }
            )
    return rows


def stats(rows: List[dict]) -> dict:
    if not rows:
        return {"n": 0, "mae": 0.0, "rmse": 0.0, "hit": 0.0}
    ds = [r["d"] for r in rows]
    hit = sum(1 for r in rows if r["b"] in ("exact", "close")) / len(rows)
    return {
        "n": len(rows),
        "mae": sum(ds) / len(ds),
        "rmse": math.sqrt(sum(d * d for d in ds) / len(ds)),
        "hit": hit,
    }


def build_sections(rows: List[dict], name: str) -> List[dict]:
    """Assemble the five (or four) slices for one algorithm."""
    tiers = [
        ("全域 (All Range)", f"全部 {len(rows)} 张谱面", lambda r: True),
        ("数字段 (Number Dan)", "ND ∈ [-2.5, 10.5)", lambda r: r["e"] < 10.5),
        ("字母段 (Greek Dan)", "ND ∈ [10.5, 15.5]", lambda r: 10.5 <= r["e"] <= 15.5),
        ("非人类段 (Inhuman Dan)", "ND > 15.5", lambda r: r["e"] > 15.5),
    ]
    sections: List[dict] = []
    scope = SCOPES.get(name)
    if scope is not None:
        label, pred = scope
        sections.append(
            {
                "title": "声明域 (Declared Scope)",
                "sub": label,
                "rows": [r for r in rows if pred(r)],
                "note": None,
            }
        )
    else:
        sections.append(
            {
                "title": "声明域 (Declared Scope)",
                "sub": None,
                "rows": [],
                "note": "该算法未声明适用范围，此图略。",
            }
        )
    for title, sub, pred in tiers:
        sections.append({"title": title, "sub": sub, "rows": [r for r in rows if pred(r)], "note": None})
    return sections


PAGE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{name} · 期望/预测散点图</title>
<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.js"></script>
<style>
  :root {{ color-scheme: dark; }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; padding: 28px 32px 48px;
    background: #0b1220;
    color: #e8eefc;
    font-family: -apple-system, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
  }}
  header {{ margin-bottom: 24px; }}
  h1 {{ font-size: 20px; font-weight: 600; margin: 0 0 6px; }}
  .sub {{ color: #8fa0bd; font-size: 13px; }}
  .legend {{ display: flex; gap: 18px; flex-wrap: wrap; margin: 14px 0 4px; font-size: 12px; color: #a9b8d4; }}
  .legend span.dot {{ width: 10px; height: 10px; border-radius: 50%; display: inline-block; margin-right: 6px; }}
  .card {{
    background: #0f172a; border: 1px solid #1e2a44; border-radius: 12px;
    padding: 18px 20px 10px; margin-bottom: 22px;
  }}
  .card h2 {{ font-size: 15px; font-weight: 600; margin: 0 0 2px; }}
  .card .meta {{ color: #7f90ad; font-size: 12px; margin-bottom: 12px; }}
  .card .meta b {{ color: #cfe0ff; font-weight: 600; }}
  .empty {{ color: #6b7b99; font-size: 13px; padding: 40px 0 50px; text-align: center; }}
  .wrap {{ position: relative; height: 460px; }}
  footer {{ color: #6b7b99; font-size: 12px; line-height: 1.7; margin-top: 8px; }}
  a {{ color: #7ad1ff; text-decoration: none; }}
</style>
</head>
<body>
<header>
  <h1>{name} · 期望 / 预测散点图</h1>
  <div class="sub">x = 期望难度（真值）· y = 预测难度（校准后 ND）· 虚线为 y = x 参考线</div>
  <div class="legend">
    {legend}
  </div>
</header>
{sections}
<footer>
  分级口径与参考站一致：|Δ| ≤ 0.20 精准、≤ 0.50 接近、≤ 1.00 一般、&gt; 1.00 误判。<br>
  预测值统一采用全量运行的校准后 ND，因此同一谱面在各图里位置一致；声明域只做样本筛选，不重新拟合锚点。
</footer>
<script>
const DATA = {data};
const BANDS = {bands};
function mkChart(id, rows) {{
  if (!rows.length) return;
  const pts = rows.map(r => ({{x: r.e, y: r.g, r}}));
  const xs = rows.map(r => r.e), ys = rows.map(r => r.g);
  const lo = Math.min(...xs, ...ys) - 0.6, hi = Math.max(...xs, ...ys) + 0.6;
  const datasets = BANDS.map(b => ({{
    label: b.zh,
    data: pts.filter(p => p.r.b === b.key),
    backgroundColor: b.color + 'c8',
    borderColor: b.color,
    borderWidth: 0,
    pointRadius: 4,
    pointHoverRadius: 7,
  }}));
  const diag = {{
    id: 'diag' + id,
    afterDatasetsDraw(chart) {{
      const {{ctx, chartArea, scales}} = chart;
      const p1 = scales.x.getPixelForValue(lo), p2 = scales.y.getPixelForValue(lo);
      const p3 = scales.x.getPixelForValue(hi), p4 = scales.y.getPixelForValue(hi);
      ctx.save();
      ctx.setLineDash([6, 6]);
      ctx.strokeStyle = 'rgba(148,163,184,0.85)';
      ctx.lineWidth = 1.5;
      ctx.beginPath(); ctx.moveTo(p1, p2); ctx.lineTo(p3, p4); ctx.stroke();
      ctx.restore();
    }}
  }};
  new Chart(document.getElementById(id), {{
    type: 'scatter',
    data: {{datasets}},
    plugins: [diag],
    options: {{
      responsive: true, maintainAspectRatio: false,
      animation: false,
      plugins: {{
        legend: {{ display: false }},
        tooltip: {{
          backgroundColor: 'rgba(15,23,42,0.96)',
          borderColor: '#2a3a5c', borderWidth: 1,
          titleColor: '#eef3ff', bodyColor: '#cfe0ff', padding: 10,
          callbacks: {{
            title: items => {{
              if (items.length > 1) return items.length + ' 张谱面重叠';
              return items[0].raw.r.n;
            }},
            label: item => {{
              const r = item.raw.r;
              return `exp ${{r.e.toFixed(2)}} | 预测 ${{r.g.toFixed(2)}} | delta ${{r.d.toFixed(2)}} | ${{r.p}}`;
            }},
            footer: items => (items.length > 7 ? `...以及另外 ${{items.length - 7}} 张` : '')
          }}
        }}
      }},
      scales: {{
        x: {{ min: lo, max: hi, title: {{ display: true, text: '期望', color: '#8fa0bd' }},
              grid: {{ color: 'rgba(148,163,184,0.12)' }}, ticks: {{ color: '#8fa0bd' }} }},
        y: {{ min: lo, max: hi, title: {{ display: true, text: '预测', color: '#8fa0bd' }},
              grid: {{ color: 'rgba(148,163,184,0.12)' }}, ticks: {{ color: '#8fa0bd' }} }}
      }}
    }}
  }});
}}
Object.entries(DATA).forEach(([id, rows]) => mkChart(id, rows));
</script>
</body>
</html>
"""


def render_page(name: str, sections: List[dict]) -> str:
    legend = "".join(
        f'<span><span class="dot" style="background:{color}"></span>{zh} {desc}</span>'
        for _, zh, desc, color in BANDS
    )
    body: List[str] = []
    data: Dict[str, List[dict]] = {}
    for i, sec in enumerate(sections):
        cid = f"s{i}"
        body.append('<section class="card">')
        body.append(f'<h2>{html.escape(sec["title"])}</h2>')
        if sec["sub"]:
            body.append(f'<div class="meta">范围：<b>{html.escape(sec["sub"])}</b></div>')
        if not sec["rows"]:
            body.append(f'<div class="empty">{html.escape(sec["note"] or "本切片无谱面。")}</div>')
            body.append("</section>")
            continue
        st = stats(sec["rows"])
        body.append(
            '<div class="meta">{n} 张 · MAE <b>{mae:.3f}</b> · RMSE <b>{rmse:.3f}</b> · '
            "精准+接近 <b>{hit:.1f}%</b></div>".format(
                n=st["n"], mae=st["mae"], rmse=st["rmse"], hit=st["hit"] * 100
            )
        )
        body.append(f'<div class="wrap"><canvas id="{cid}" role="img" '
                    f'aria-label="{html.escape(sec["title"])} 期望预测散点图"></canvas></div>')
        body.append("</section>")
        data[cid] = sec["rows"]

    bands = [{"key": k, "zh": zh, "color": c} for k, zh, _, c in BANDS]
    return PAGE.format(
        name=html.escape(name),
        legend=legend,
        sections="\n".join(body),
        data=json.dumps(data, ensure_ascii=False, separators=(",", ":")),
        bands=json.dumps(bands, ensure_ascii=False),
    )


INDEX = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>CAB-VA · 散点图索引</title>
<style>
 body {{ background:#0b1220; color:#e8eefc; font-family:-apple-system,"Segoe UI","PingFang SC",sans-serif;
        margin:0; padding:32px; }}
 h1 {{ font-size:20px; font-weight:600; margin:0 0 6px; }}
 p {{ color:#8fa0bd; font-size:13px; margin:0 0 24px; }}
 ul {{ list-style:none; padding:0; margin:0; display:grid; gap:8px; max-width:640px; }}
 li a {{ display:flex; justify-content:space-between; padding:12px 16px; background:#0f172a;
        border:1px solid #1e2a44; border-radius:10px; color:#cfe0ff; text-decoration:none; font-size:14px; }}
 li a:hover {{ border-color:#33507f; }}
 li span {{ color:#7f90ad; font-size:12px; }}
</style></head><body>
<h1>CAB-VA · 期望 / 预测散点图</h1>
<p>每个算法一页，内含 全域 / 声明域 / 数字段 / 字母段 / 非人类段 五张图。</p>
<ul>{items}</ul>
</body></html>
"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument(
        "--out", default=str(PKG_ROOT / "charts"),
        help="output directory (default: selfcheck/charts)",
    )
    args = ap.parse_args()

    out_dir = Path(args.out) if Path(args.out).is_absolute() else ROOT / args.out
    out_dir.mkdir(parents=True, exist_ok=True)

    items: List[str] = []
    for rel, name, slug in ALGORITHMS:
        result_dir = ROOT / rel
        if not (result_dir / "all" / "predictions.csv").is_file():
            print(f"skip {name}: no predictions.csv")
            continue
        rows = load_rows(result_dir)
        sections = build_sections(rows, name)
        page = render_page(name, sections)
        target = out_dir / f"{slug}.html"
        target.write_text(page, encoding="utf-8")
        n_charts = sum(1 for s in sections if s["rows"])
        items.append(
            f'<li><a href="{slug}.html">{html.escape(name)}<span>{n_charts} 张图 · {len(rows)} 张谱面</span></a></li>'
        )
        try:
            shown = target.relative_to(ROOT)
        except ValueError:
            shown = target
        print(f"{name:26s} -> {shown}  ({n_charts} charts, {len(rows)} maps)")

    (out_dir / "index.html").write_text(INDEX.format(items="\n".join(items)), encoding="utf-8")
    idx = out_dir / "index.html"
    try:
        idx = idx.relative_to(ROOT)
    except ValueError:
        pass
    print(f"\nindex -> {idx}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
