#!/usr/bin/env python3
"""Score one chart with the five reference estimators and print the ND mean.

Used to fill a single row that was added to `todo_bench.csv` after the batch
run (e.g. a chart restored from an older pack). Conversions match
`add_reference_columns.py`: Mixed/Companella are already ND, Daniel and
Dan-Overlay are shifted by -0.5, xdc1 goes through its official dan curve.

Usage
-----
    PYTHONPATH=. python3 selfcheck/scripts/score_one_chart.py <chart.osu>
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "adapters"))

VENDOR = Path(__file__).resolve().parent / "vendor"
ALGOS = ("Mixed", "xdc1", "Dan-Overlay", "Daniel", "Companella")


def load_dan_scale():
    spec = importlib.util.spec_from_file_location("xdc1_dan_scale", VENDOR / "xdc1_dan_scale.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["xdc1_dan_scale"] = module
    spec.loader.exec_module(module)
    return module


def first_float(text: str):
    for token in (text or "").replace("\n", " ").split():
        try:
            value = float(token)
        except ValueError:
            continue
        if math.isfinite(value):
            return value
    return None


def score(chart: Path) -> dict:
    dan_scale = load_dan_scale()
    node_cli = ROOT / "cab" / "adapter" / "node_runners" / "estimator_cli.mjs"
    overlay_cli = ROOT / "cab" / "adapter" / "dan_overlay_cli.py"
    xdc1_bin = ROOT / "test_algorithms" / "xdc1" / "xdc1"

    raw: dict = {}

    for algo in ("mixed", "companella"):
        proc = subprocess.run(
            ["node", str(node_cli), "--algo", algo, "--file", str(chart)],
            capture_output=True, text=True, timeout=600,
        )
        raw[algo] = first_float(proc.stdout) if proc.returncode == 0 else None

    proc = subprocess.run([str(xdc1_bin), str(chart)], capture_output=True, text=True, timeout=600)
    value = None
    if proc.returncode == 0:
        try:
            value = float(json.loads(proc.stdout)["rating"])
        except (json.JSONDecodeError, KeyError, TypeError, ValueError):
            value = first_float(proc.stdout)
    raw["xdc1"] = value

    proc = subprocess.run(
        [sys.executable, str(overlay_cli), str(chart)],
        capture_output=True, text=True, timeout=900, cwd=str(ROOT),
    )
    raw["overlay"] = first_float(proc.stdout) if proc.returncode == 0 else None

    from daniel_adapter.daniel import DanielAdapter

    daniel = DanielAdapter(daniel_root=str(ROOT / "test_algorithms" / "Daniel"), scale_type="daniel")
    try:
        raw["daniel"] = float(daniel.calculate(str(chart)))
    except Exception:  # noqa: BLE001
        raw["daniel"] = None

    nd = {}
    for key, value in raw.items():
        if value is None:
            nd[key] = None
        elif key in ("mixed", "companella"):
            nd[key] = round(float(value), 4)
        elif key in ("daniel", "overlay"):
            nd[key] = round(float(value) - 0.5, 4)
        else:  # xdc1
            nd[key] = round(dan_scale.to_dan(dan_scale.points_to_raw(float(value))), 4)

    return {
        "raw": raw,
        "nd": nd,
        "Mixed": nd["mixed"],
        "xdc1": nd["xdc1"],
        "Dan-Overlay": nd["overlay"],
        "Daniel": nd["daniel"],
        "Companella": nd["companella"],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Score one chart with the five estimators.")
    ap.add_argument("chart")
    ap.add_argument("--json", action="store_true", help="emit machine-readable output")
    args = ap.parse_args(argv)

    chart = Path(args.chart)
    if not chart.exists():
        print(f"error: not found: {chart}", file=sys.stderr)
        return 2

    result = score(chart)
    values = [result["nd"][k] for k in ("mixed", "xdc1", "overlay", "daniel", "companella")]
    usable = [v for v in values if v is not None]
    reference = round(sum(usable) / len(usable), 4) if usable else None

    if args.json:
        print(json.dumps({**result, "reference": reference}, ensure_ascii=False))
        return 0

    print(f"chart : {chart.name}")
    for key, label in (("mixed", "Mixed"), ("xdc1", "xdc1"),
                       ("overlay", "Dan-Overlay"), ("daniel", "Daniel"),
                       ("companella", "Companella")):
        r, n = result["raw"][key], result["nd"][key]
        print(f"  {label:14s} raw={r if r is None else round(r, 4)!s:>10s}  nd={n}")
    print(f"  {'reference':14s} {'':>14s}  {reference}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
