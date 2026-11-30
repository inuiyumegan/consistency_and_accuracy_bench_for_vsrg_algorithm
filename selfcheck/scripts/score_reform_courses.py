#!/usr/bin/env python3
"""Score the REFORM and Signicial dan courses in `samples/4k/course/` with the
five reference estimators and emit `selfcheck/data/referrence2_bench.csv`.

Scope
-----
Charts under `course/` belonging to two dan-course families:

* **REFORM** -- Title contains "REFORM" or Creator is one of the REFORM pack
  authors (Thaumiel / [GB]Thaumiel / CloverWisp / Emik03): 1st Pack, 2nd Pack,
  FINAL, FINAL (Ext.). 21 charts.
* **Signicial** -- Title matches "Signicial": Beginner / Advanced / Expert /
  Final 1st+2nd Pack / Extra. 18 charts.

Ordering: REFORM first (by `expected`), then Signicial (by `expected`), so the
Signicial block starts after `FINAL[~ FINAL-THETA ~]`.

Output columns
--------------
    song, expected, reference, Mixed, xdc1, Dan-Overlay, Daniel, Companella

`song` is compacted the same way as `reference_bench.csv`
(see `compact_song_names.py`): pack fragment + version, no "Various Artists - ",
no trailing mapper credit.

`expected` is the ND truth already recorded in `uuzs_bench.csv`. The five
algorithm columns and `reference` are all ND, converted per
`add_reference_columns.py`:

    Mixed, Companella      already ND
    Daniel, Dan-Overlay    ND = x - 0.5
    xdc1                   to_dan(points_to_raw(points))

Usage
-----
    PYTHONPATH=. python3 selfcheck/scripts/score_reform_courses.py --dry-run
    PYTHONPATH=. python3 selfcheck/scripts/score_reform_courses.py
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import math
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "adapters"))

SAMPLES = ROOT / "samples" / "4k"
DATA = ROOT / "selfcheck" / "data"
OUT_CSV = DATA / "referrence2_bench.csv"

ALGOS = ("Mixed", "xdc1", "Dan-Overlay", "Daniel", "Companella")

#: Course authors that belong to the REFORM family.
REFORM_CREATORS = re.compile(r"thaumiel|cloverwisp|emik", re.I)
#: Signicial's own course series.
SIGNICIAL_TITLE = re.compile(r"signicial", re.I)


# ---------------------------------------------------------------------------
# xdc1 official conversion (copied from Daniel/src/dan_scale.py)
# ---------------------------------------------------------------------------

def load_dan_scale():
    spec = importlib.util.spec_from_file_location(
        "xdc1_dan_scale", Path(__file__).resolve().parent / "vendor" / "xdc1_dan_scale.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["xdc1_dan_scale"] = module
    spec.loader.exec_module(module)
    return module


_DAN_SCALE = load_dan_scale()


# ---------------------------------------------------------------------------
# name compaction (same rules as compact_song_names.py)
# ---------------------------------------------------------------------------

def _clean_version(version: str) -> str:
    ver = version.strip()
    # '( Marathon )' with padding shows up in the FINAL packs.
    ver = re.sub(r"\s*\(\s*marathon\s*\)\s*$", "", ver, flags=re.I)
    return re.sub(r"\s+", " ", ver).strip()


def compact_reform(title: str, version: str) -> str:
    """'Dan ~ REFORM ~ 2nd Pack' + '~ EXTRA-ALPHA ~ (Marathon)' -> '2nd Pack[~ EXTRA-ALPHA ~]'."""
    title = re.sub(r"^Various? Artists? - ", "", title, flags=re.I).strip()
    title = re.sub(r"\s*\([^()]*\)\s*$", "", title).strip()      # drop trailing mapper

    prefix = ""
    match = re.search(r"^(.*?)\s*~\s*REFORM\s*~\s*(.*)$", title, re.I)
    if match:
        left, right = match.group(1).strip(), match.group(2).strip()
        prefix = left if re.search(r"[a-z]\.dan$", left, re.I) else ""
        title = right if not prefix else left

    title = re.sub(r"\s*Pack\s*$", "", title, flags=re.I).strip()
    title = re.sub(r"^FINAL\s*\(Ext\.\)$", "FINAL Ext", title, flags=re.I)

    ver = _clean_version(version)
    head = (prefix + " " + title).strip() if prefix else title
    return f"{head}[{ver}]" if ver else head


def compact_signicial(title: str, version: str) -> str:
    """'Dan: Signicial's Expert Courses' + 'Stage VII : Motivation [7th Dan] (Marathon)'
    -> 'Signicial Expert[Stage VII : Motivation [7th Dan]]'."""
    title = re.sub(r"^Various? Artists? - ", "", title, flags=re.I).strip()
    title = re.sub(r"\s*\([^()]*\)\s*$", "", title).strip()

    # 'Dan: Signicial's Expert Courses  ~ 1st Pack ~' -> 'Expert'
    match = re.search(r"Signicial's\s+([A-Za-z]+)\s+Courses", title, re.I)
    tier = match.group(1) if match else "Course"

    pack = ""
    pm = re.search(r"~\s*(\d+(?:st|nd|rd|th))\s*Pack\s*~", title, re.I)
    if pm:
        pack = f" {pm.group(1)}"

    ver = _clean_version(version)
    ver = re.sub(r"\s*\((\d+(?:\.\d+)?)(?:st|nd|rd|th)\s+Dan\)", "", ver, flags=re.I)
    ver = re.sub(r"\s*\((\d+(?:\.\d+)?th\s+Dan)\)", "", ver, flags=re.I)
    ver = re.sub(r"\s+", " ", ver).strip()

    head = f"Signicial {tier}{pack}".strip()
    return f"{head}[{ver}]" if ver else head


# ---------------------------------------------------------------------------
# estimator calls
# ---------------------------------------------------------------------------

def first_float(text: str) -> Optional[float]:
    for token in (text or "").replace("\n", " ").split():
        try:
            value = float(token)
        except ValueError:
            continue
        if math.isfinite(value):
            return value
    return None


class Runner:
    """Five estimators over persistent servers where available."""

    def __init__(self, verbose: bool = False):
        self.verbose = verbose
        self.node_cli = ROOT / "cab" / "adapter" / "node_runners" / "estimator_cli.mjs"
        self.overlay_cli = ROOT / "cab" / "adapter" / "dan_overlay_cli.py"
        self.xdc1_bin = ROOT / "test_algorithms" / "xdc1" / "xdc1"
        self.daniel = None

    def run_node(self, algo: str, chart: Path) -> Optional[float]:
        proc = subprocess.run(
            ["node", str(self.node_cli), "--algo", algo, "--file", str(chart)],
            capture_output=True, text=True, timeout=600,
        )
        return first_float(proc.stdout) if proc.returncode == 0 else None

    def run_xdc1(self, chart: Path) -> Optional[float]:
        proc = subprocess.run([str(self.xdc1_bin), str(chart)],
                              capture_output=True, text=True, timeout=600)
        if proc.returncode != 0:
            return None
        try:
            return float(json.loads(proc.stdout)["rating"])
        except (json.JSONDecodeError, KeyError, TypeError, ValueError):
            return first_float(proc.stdout)

    def run_overlay(self, chart: Path) -> Optional[float]:
        proc = subprocess.run([sys.executable, str(self.overlay_cli), str(chart)],
                              capture_output=True, text=True, timeout=1200, cwd=str(ROOT))
        return first_float(proc.stdout) if proc.returncode == 0 else None

    def run_daniel(self, chart: Path) -> Optional[float]:
        if self.daniel is None:
            from daniel_adapter.daniel import DanielAdapter
            self.daniel = DanielAdapter(
                daniel_root=str(ROOT / "test_algorithms" / "Daniel"), scale_type="daniel"
            )
        try:
            return float(self.daniel.calculate(str(chart)))
        except Exception:  # noqa: BLE001
            return None

    def score(self, chart: Path) -> Dict[str, Optional[float]]:
        raw = {
            "Mixed": self.run_node("mixed", chart),
            "Companella": self.run_node("companella", chart),
            "xdc1": self.run_xdc1(chart),
            "Dan-Overlay": self.run_overlay(chart),
            "Daniel": self.run_daniel(chart),
        }
        nd: Dict[str, Optional[float]] = {}
        for name, value in raw.items():
            if value is None:
                nd[name] = None
            elif name in ("Mixed", "Companella"):
                nd[name] = round(float(value), 4)
            elif name in ("Daniel", "Dan-Overlay"):
                nd[name] = round(float(value) - 0.5, 4)
            else:
                nd[name] = round(
                    _DAN_SCALE.to_dan(_DAN_SCALE.points_to_raw(float(value))), 4
                )
        return nd


# ---------------------------------------------------------------------------
# chart discovery
# ---------------------------------------------------------------------------

def read_metadata(text: str) -> Dict[str, str]:
    match = re.search(r"\[Metadata\](.*?)(?=\n\[|\Z)", text, re.S)
    meta: Dict[str, str] = {}
    for line in (match.group(1).splitlines() if match else []):
        if ":" in line:
            key, _, value = line.partition(":")
            meta[key.strip()] = value.strip()
    return meta


def collect_charts() -> List[dict]:
    rows = list(csv.DictReader((SAMPLES / "uuzs_bench.csv").open(encoding="utf-8-sig")))
    found = []
    for row in rows:
        rel = row["path"]
        if not rel.startswith("course/"):
            continue
        path = SAMPLES / rel
        if not path.exists():
            continue
        meta = read_metadata(path.read_text(encoding="utf-8", errors="replace"))
        title, creator = meta.get("Title", ""), meta.get("Creator", "")

        if re.search(r"REFORM", title, re.I) or REFORM_CREATORS.search(creator):
            family, song = 0, compact_reform(title, meta.get("Version", ""))
        elif SIGNICIAL_TITLE.search(title):
            family, song = 1, compact_signicial(title, meta.get("Version", ""))
        else:
            continue

        found.append({
            "path": rel,
            "title": title,
            "version": meta.get("Version", ""),
            "creator": creator,
            "expected": row["expected"],
            "song": song,
            "family": family,
        })

    # REFORM block first, then Signicial; each ordered by expected.
    def sort_key(chart: dict):
        try:
            value = float(chart["expected"])
        except (TypeError, ValueError):
            value = 1e9
        return (chart["family"], value, chart["song"])

    found.sort(key=sort_key)
    return found


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Score REFORM courses with five estimators.")
    ap.add_argument("--dry-run", action="store_true", help="list charts, do not score")
    ap.add_argument("--out", default=str(OUT_CSV))
    args = ap.parse_args(argv)

    charts = collect_charts()
    print(f"REFORM courses found: {len(charts)}")
    for chart in charts:
        print(f"  exp={chart['expected']:>3s}  {chart['song']}")
    if args.dry_run:
        return 0

    runner = Runner()
    rows = []
    started = time.monotonic()
    for index, chart in enumerate(charts, start=1):
        elapsed = time.monotonic() - started
        print(f"  [{index}/{len(charts)}] {chart['song'][:56]}  ({elapsed:.0f}s)", flush=True)
        nd = runner.score(SAMPLES / chart["path"])
        usable = [v for v in nd.values() if v is not None]
        reference = round(sum(usable) / len(usable), 4) if usable else None
        failures = [k for k, v in nd.items() if v is None]
        if failures:
            print(f"      [warn] failed: {', '.join(failures)}", file=sys.stderr)

        rows.append({
            "song": chart["song"],
            "expected": chart["expected"],
            "reference": "" if reference is None else f"{reference:.4f}",
            "Mixed": "" if nd["Mixed"] is None else f"{nd['Mixed']:.4f}",
            "xdc1": "" if nd["xdc1"] is None else f"{nd['xdc1']:.4f}",
            "Dan-Overlay": "" if nd["Dan-Overlay"] is None else f"{nd['Dan-Overlay']:.4f}",
            "Daniel": "" if nd["Daniel"] is None else f"{nd['Daniel']:.4f}",
            "Companella": "" if nd["Companella"] is None else f"{nd['Companella']:.4f}",
        })

    out = Path(args.out)
    fields = ["song", "expected", "reference", *ALGOS]
    with out.open("w", newline="", encoding="utf-8-sig") as fp:
        writer = csv.DictWriter(fp, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    print()
    print(f"written: {out}  ({len(rows)} rows)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
