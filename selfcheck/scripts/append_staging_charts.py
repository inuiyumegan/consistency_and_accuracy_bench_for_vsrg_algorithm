#!/usr/bin/env python3
"""Append not-yet-listed staging charts to `todo_bench.csv` with reference scores.

Finds every `.osu` under `samples/4k/_staging_*/ ` that has no row in
`todo_bench.csv`, scores it with the five estimators (same conversions as
`add_reference_columns.py`), compacts the display name the same way as
`compact_song_names.py`, and appends one row per chart.

Ordering: new rows are appended in `(pack, version)` order so the file stays
grouped by source pack.

Usage
-----
    PYTHONPATH=. python3 selfcheck/scripts/append_staging_charts.py --dry-run
    PYTHONPATH=. python3 selfcheck/scripts/append_staging_charts.py
"""

from __future__ import annotations

import argparse
import csv
import glob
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
TODO_CSV = DATA / "todo_bench.csv"
VENDOR = Path(__file__).resolve().parent / "vendor"

INPUT_COLUMNS = ("path", "name", "pattern", "subPattern", "expected", "reference")
ALGO_COLUMNS = ("Mixed", "xdc1", "Dan-Overlay", "Daniel", "Companella")
ALL_COLUMNS = INPUT_COLUMNS + ALGO_COLUMNS


def load_dan_scale():
    spec = importlib.util.spec_from_file_location("xdc1_dan_scale", VENDOR / "xdc1_dan_scale.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["xdc1_dan_scale"] = module
    spec.loader.exec_module(module)
    return module


_DAN_SCALE = load_dan_scale()


# ---------------------------------------------------------------------------
# display names
# ---------------------------------------------------------------------------

def read_meta(path: Path) -> Dict[str, str]:
    text = path.read_text(encoding="utf-8", errors="replace")
    match = re.search(r"\[Metadata\](.*?)(?=\n\[|\Z)", text, re.S)
    meta: Dict[str, str] = {}
    for line in (match.group(1).splitlines() if match else []):
        if ":" in line:
            key, _, value = line.partition(":")
            meta[key.strip()] = value.strip()
    return meta


def compact_shoegazer(title: str, version: str) -> str:
    """'4K Shoegazer Dan Course v1 ( 7th - Tachyon )' + '4k Tachyon v1'
    -> 'Shoegazer v1[Tachyon v1]'.

    Two authors ship this ladder: Thaumiel's "Course v1" and Takoke's "Dans"
    (which is v2/v3 of the same ladder). The version tag carries the tier
    (10th / Luminal / Tachyon) plus that pack's own revision, so the outer
    label only needs the ladder revision.
    """
    rev = ""
    match = re.search(r"\bCourse\s+(v\d+)", title, re.I)
    if match:
        rev = match.group(1)
    if not rev:
        rev = "v2"      # Takoke's set is the second revision of the ladder

    ver = version.strip()
    ver = re.sub(r"^\s*4\s*k\s*", "", ver, flags=re.I)   # drop the "4k " prefix
    ver = re.sub(r"\s+", " ", ver).strip()
    return f"Shoegazer {rev}[{ver}]" if ver else f"Shoegazer {rev}"


def compact_malody(title: str, version: str) -> str:
    """'Malody 4K Extra Dan v2-Jack' + 'Extra-1 Scorpion Dance' -> 'v2-Jack[Extra-1 Scorpion Dance]'."""
    title = re.sub(r"^Various? Artists? - ", "", title, flags=re.I).strip()
    title = re.sub(r"^V\.A\. - ", "", title, flags=re.I).strip()
    title = re.sub(r"\s*\([^()]*\)\s*$", "", title).strip()   # drop trailing mapper

    if re.search(r"shoegazer", title, re.I):
        return compact_shoegazer(title, version)

    if not re.search(r"malody", title, re.I):
        ver = re.sub(r"\s*\(marathon\)\s*$", "", version.strip(), flags=re.I)
        return f"{title}[{ver}]" if ver else title

    atext = title
    suffix = ""
    pm = re.search(r"\(\s*Part\.?\s*(\d+)\s*\)", atext, re.I)
    if pm:
        suffix = f" Part{pm.group(1)}"
        atext = (atext[:pm.start()] + atext[pm.end():]).strip()

    atext = re.sub(r"^Malody\s*4\s*K\s*", "", atext, flags=re.I)
    # Strip '(Sample)' before the Regular/Extra token so 'v2 (Sample)-Jack' keeps
    # the 'Sample' marker where it belongs.
    atext = re.sub(r"\s*\(\s*Sample\s*\)", " Sample", atext, flags=re.I)

    # Keep the Regular/Extra family marker: v3 exists in both flavours and a bare
    # 'v3' would be ambiguous. Turn 'Regular Dans' into 'Regular', 'Extra Dan
    # v2-Tech' into 'v2-Extra Tech' so the version stays the leading token.
    # The family token (Regular/Extra) only matters when the remaining label
    # does not already carry a version prefix: 'v2-Jack' is unambiguous, while a
    # bare 'Malody 4K Extra Dans' needs 'Extra' to mean anything.
    family = ""
    fm = re.match(r"^(Regular|Extra)\s*Dans?\s*(.*)$", atext, flags=re.I)
    if fm:
        family = "Regular" if fm.group(1).lower().startswith("reg") else "Extra"
        atext = fm.group(2).strip()
    atext = re.sub(r"^(v\d+)\s*-\s*", r"\1-", atext, flags=re.I)
    if family and not atext:
        atext = family
    elif family and not re.match(r"^v\d+", atext, re.I):
        atext = f"{family}-{atext}" if atext else family
    atext = re.sub(r"\s*\(\s*Pack\s*(\d+)\s*\)\s*", r" Pack\1", atext, flags=re.I)
    atext = re.sub(r"\s*\(\s*\[[^\]]*\][^()]*\)", "", atext)
    atext = re.sub(r"\s*([-+])\s*", r"\1", atext)
    atext = re.sub(r"\s+", " ", atext).strip(" -")

    # A bare pack with no sub-label still needs a recognisable identity: fall
    # back to the 'v1'/'v2'/'v3' fragment of the title.
    if not atext:
        vm = re.search(r"\b(v\d+)\b", title, re.I)
        atext = vm.group(1) if vm else "Malody"

    # Put the version token first so rows from one pack sort together.
    atext = re.sub(r"^(v\d+)\s+", r"\1 ", atext)
    head = (atext + suffix).strip()

    ver = version.strip()
    ver = re.sub(r"\s*\(\s*marathon\s*\)\s*$", "", ver, flags=re.I)
    ver = re.sub(r"\s+", " ", ver).strip()
    return f"{head}[{ver}]" if ver else head


# ---------------------------------------------------------------------------
# estimators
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
    def __init__(self) -> None:
        self.node_cli = ROOT / "cab" / "adapter" / "node_runners" / "estimator_cli.mjs"
        self.overlay_cli = ROOT / "cab" / "adapter" / "dan_overlay_cli.py"
        self.xdc1_bin = ROOT / "test_algorithms" / "xdc1" / "xdc1"
        self._daniel = None

    def _node(self, algo: str, chart: Path) -> Optional[float]:
        proc = subprocess.run(
            ["node", str(self.node_cli), "--algo", algo, "--file", str(chart)],
            capture_output=True, text=True, timeout=600,
        )
        return first_float(proc.stdout) if proc.returncode == 0 else None

    def _xdc1(self, chart: Path) -> Optional[float]:
        proc = subprocess.run([str(self.xdc1_bin), str(chart)],
                              capture_output=True, text=True, timeout=600)
        if proc.returncode != 0:
            return None
        try:
            return float(json.loads(proc.stdout)["rating"])
        except (json.JSONDecodeError, KeyError, TypeError, ValueError):
            return first_float(proc.stdout)

    def _overlay(self, chart: Path) -> Optional[float]:
        proc = subprocess.run([sys.executable, str(self.overlay_cli), str(chart)],
                              capture_output=True, text=True, timeout=1200, cwd=str(ROOT))
        return first_float(proc.stdout) if proc.returncode == 0 else None

    def _daniel_impl(self, chart: Path) -> Optional[float]:
        if self._daniel is None:
            from daniel_adapter.daniel import DanielAdapter
            self._daniel = DanielAdapter(
                daniel_root=str(ROOT / "test_algorithms" / "Daniel"), scale_type="daniel"
            )
        try:
            return float(self._daniel.calculate(str(chart)))
        except Exception:  # noqa: BLE001
            return None

    def score(self, chart: Path) -> Dict[str, Optional[float]]:
        raw = {
            "Mixed": self._node("mixed", chart),
            "Companella": self._node("companella", chart),
            "xdc1": self._xdc1(chart),
            "Dan-Overlay": self._overlay(chart),
            "Daniel": self._daniel_impl(chart),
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
                nd[name] = round(_DAN_SCALE.to_dan(_DAN_SCALE.points_to_raw(float(value))), 4)
        return nd


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Append unscored staging charts to todo_bench.csv.")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    with TODO_CSV.open(encoding="utf-8-sig", newline="") as fp:
        rows = list(csv.DictReader(fp))
    known = {r["path"] for r in rows if (r.get("path") or "").strip()}

    # `_staging_all_zip/*/*.osu` already reaches the `shoegazer dan` subfolder,
    # so listing it separately would score those charts twice.
    pending: List[Path] = []
    for pattern in ("_staging_malody_dan/*/*.osu", "_staging_all_zip/*/*.osu"):
        for path in sorted(SAMPLES.glob(pattern)):
            rel = path.relative_to(SAMPLES).as_posix()
            if rel not in known:
                pending.append(path)

    print(f"known rows      : {len(rows)}")
    print(f"unscored charts : {len(pending)}")
    if not pending:
        return 0

    if args.dry_run:
        for path in pending:
            meta = read_meta(path)
            print(f"  {compact_malody(meta.get('Title',''), meta.get('Version',''))}")
        return 0

    runner = Runner()
    started = time.monotonic()
    added = 0
    for index, path in enumerate(pending, start=1):
        rel = path.relative_to(SAMPLES).as_posix()
        meta = read_meta(path)
        name = compact_malody(meta.get("Title", ""), meta.get("Version", ""))
        elapsed = time.monotonic() - started
        print(f"  [{index}/{len(pending)}] {name[:58]}  ({elapsed:.0f}s)", flush=True)

        nd = runner.score(path)
        usable = [v for v in nd.values() if v is not None]
        gaps = [k for k, v in nd.items() if v is None]
        if gaps:
            print(f"      [warn] failed: {', '.join(gaps)}", file=sys.stderr)

        rows.append({
            "path": rel,
            "name": name,
            "pattern": "",
            "subPattern": "",
            "expected": "",
            "reference": f"{sum(usable)/len(usable):.4f}" if usable else "",
            **{k: ("" if nd[k] is None else f"{nd[k]:.4f}") for k in ALGO_COLUMNS},
        })
        added += 1

    with TODO_CSV.open("w", encoding="utf-8-sig", newline="") as fp:
        writer = csv.DictWriter(fp, fieldnames=ALL_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in ALL_COLUMNS})

    print()
    print(f"appended {added} rows -> {TODO_CSV}")
    print(f"total rows now : {len(rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
