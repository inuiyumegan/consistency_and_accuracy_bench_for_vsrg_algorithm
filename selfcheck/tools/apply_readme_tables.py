#!/usr/bin/env python3
"""Splice the generated scoreboard fragments into README.md / README_EN.md.

`generate_scoreboard_tables.py` only *prints* markdown; until now pasting it
back into the READMEs was a manual (and repeatedly re-invented) step. This tool
runs that generator, parses its sections, and rewrites the three table bodies
in both language variants:

  A. the cross-algorithm main table
  C. the per-pattern domain-fitness table
  +  the raw-metrics table, which is rebuilt from the result JSONs here

Only the rows between each table header and the next blank line are touched, so
hand-written prose (and the notes between sections) survives untouched.

Usage:
    python3 selfcheck/tools/apply_readme_tables.py            # write
    python3 selfcheck/tools/apply_readme_tables.py --dry-run  # report only
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GENERATOR = ROOT / "selfcheck/scripts/generate_scoreboard_tables.py"

# Scoreboard row order (by CAB score) -> JSON key on disk.
# Scoreboard row order. Kept in sync with the "algorithm" field of each
# results_*_standard/cab_benchmark_result.json after load_results strips the
# parenthesised qualifiers.
ORDER = [
    "xdc1", "Arily", "Star-Rating-Rebirth", "Enissay-Test", "Enissay-Experimental",
    "Koishi", "Mixed", "Dan-Overlay", "osu-star-web", "Daniel", "Companella",
    "MinaCalc-0.68.0", "osu!mania-holds", "MinaCalc-0.70.0", "YAVSRG-Interlude",
    "osu!lazer", "MinaCalc-0.72.3", "osu!mania", "MinaCalc-0.74.0",
    "MinaCalc-0.75.0", "Quaver",
]
DISPLAY = {
    "osu-star-web": "osu-star-web (Treestar)",
    "osu!mania": "osu!mania (pre-#24109)",
    "osu!mania-holds": "osu!mania (holds-fix)",
    "osu!lazer": "osu!lazer (Official)",
}

TARGETS = {
    "README.md": dict(lang="zh", main="| 算法 | CAB 总分 |", domain="| 算法 | 擅长 |",
                      raw="| 算法 | ND-RMSE ↓ |"),
    "README_EN.md": dict(lang="en", main="| Algorithm | CAB Score |", domain="| Algorithm | Strength |",
                         raw="| Algorithm | ND-RMSE ↓ |"),
}


def load_results() -> dict:
    out = {}
    for path in glob.glob(str(ROOT / "results_*_standard/cab_benchmark_result.json")):
        if "scope" in path:
            continue
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
        key = (doc["algorithm"].replace(" (Official)", "").replace(" (Treestar)", "")
               .replace(" (pre-#24109)", "").replace(" (holds-fix)", "-holds"))
        out[key] = doc
    return out


def generator_sections() -> dict:
    proc = subprocess.run([sys.executable, str(GENERATOR)], capture_output=True, text=True, check=True)
    parts = re.split(r"^===== (.+?) =====$", proc.stdout, flags=re.M)
    return {parts[i]: [l for l in parts[i + 1].splitlines() if l.strip()]
            for i in range(1, len(parts), 2)}


def raw_rows(data: dict) -> list[str]:
    rows = []
    for key in ORDER:
        m = data[key]
        acc, inv = m["dimension_1_accuracy"], m["dimension_2_inversion"]
        cont, jit = m["dimension_3_continuity"], m["dimension_4_jitter"]
        ln, spd = m["dimension_5_short_ln"], m["dimension_6_speed"]
        rows.append((
            "| {n} | {rmse:.4f} | {mae:.3f} | {rho:.3f} | {iv:.2f} | {itr:.1f} | "
            "{lnr:.3f} | {rf:.3f} | {sp:.4f} | {jt:.3f} |").format(
            n=DISPLAY.get(key, key),
            rmse=acc["weighted_stratified_rmse"], mae=acc["global_mae"], rho=acc["spearman_rho"],
            iv=inv["composite_inversion_index"], itr=ln["inflation_tendency_ratio"],
            lnr=ln["short_ln_rmse"], rf=cont["mean_roughness"],
            sp=spd["average_speed_ms_per_s"], jt=jit["jitter_rmse"]))
    return rows


def replace_block(text: str, anchor: str, rows: list[str], label: str) -> tuple[str, int]:
    lines = text.split("\n")
    idx = next((i for i, l in enumerate(lines) if l.startswith(anchor)), None)
    if idx is None:
        raise SystemExit(f"{label}: anchor not found -> {anchor!r}")
    head = idx + 2                      # skip the header row and the separator
    end = head
    while end < len(lines) and lines[end].startswith("|"):
        end += 1
    # Row counts are allowed to differ: the generator is the source of truth,
    # and a new algorithm legitimately adds a row.  The old hard abort meant
    # every roster change needed a hand-edit of both READMEs first, which is
    # exactly the manual step this tool exists to remove.
    existing = lines[head:end]
    changed = sum(1 for a, b in zip(existing, rows) if a != b)
    changed += abs(len(existing) - len(rows))
    if existing != rows:
        print(f"  {label}: {len(existing)} rows -> {len(rows)} rows")
    return "\n".join(lines[:head] + rows + lines[end:]), changed


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    data = load_results()
    # ORDER is only a diagnostic now: the raw table is taken from the generator
    # (single source of truth), so a new algorithm can no longer make the row
    # count mismatch and abort the whole splice.
    missing = [k for k in ORDER if k not in data]
    if missing:
        print(f"[warn] no standard results for: {', '.join(missing)}", file=sys.stderr)

    gen = generator_sections()
    total_changed = 0
    for name, cfg in TARGETS.items():
        path = ROOT / name
        text = path.read_text(encoding="utf-8")
        suffix = "(zh)" if cfg["lang"] == "zh" else "(en)"
        for key, anchor, rows in (
            ("main", cfg["main"], gen[f"A. MAIN TABLE ROWS {suffix}"]),
            ("domain", cfg["domain"], gen[f"C. DOMAIN PROFILE ROWS {suffix}"]),
            # Use the generator's own raw table: it already contains all 15
            # rows (incl. the extra MinaCalc versions), whereas raw_rows() only
            # knew 11 and tripped the row-count guard (CODE_REVIEW P1-40/P1-4).
            ("raw", cfg["raw"], gen[f"E. RAW METRICS TABLE {suffix}"][2:]),
        ):
            text, changed = replace_block(text, anchor, rows, f"{name}:{key}")
            total_changed += changed
            print(f"  {name:<14} {key:<7} {changed:>2} row(s) changed")
        if not args.dry_run:
            path.write_text(text, encoding="utf-8")

    print(f"\n{'would change' if args.dry_run else 'changed'} {total_changed} row(s) in total")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
