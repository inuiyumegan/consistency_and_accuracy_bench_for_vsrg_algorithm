#!/usr/bin/env python3
"""xdc1 adapter: drive the native binary and convert points to ND.

xdc1 prints JSON on stdout with a "rating" field in *points*, which is
POINTS_A * ln(1 + raw / POINTS_C) -- a log scale, not a dan level. The dan
conversion lives in the vendored copy of Daniel's dan_scale.py, which is the
algorithm author's own curve rather than something this benchmark invented.

Persistent-server mode is not offered: the binary is a one-shot process and
exits after printing, so there is nothing to keep alive. Startup is cheap
(~10 ms) and the harness already reports it through the overhead probe.

Usage:
    python3 cab/adapter/xdc1_cli.py chart.osu
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from typing import Optional

# Lives at selfcheck/adapters/xdc1/, so the repo root is three levels up.
ROOT = Path(__file__).resolve().parents[3]
VENDOR = ROOT / "selfcheck" / "scripts" / "vendor" / "xdc1_dan_scale.py"
BINARY = ROOT / "test_algorithms" / "xdc1" / "xdc1"


def load_scale():
    spec = importlib.util.spec_from_file_location("xdc1_dan_scale", VENDOR)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


TIMEOUT_SECONDS = 600


def points_to_nd(points: float, scale) -> float:
    """Points -> raw strain -> dan. Mirrors the pipeline in add_reference_columns."""
    return float(scale.to_dan(scale.points_to_raw(points)))


def run(chart: Path) -> Optional[float]:
    if not BINARY.is_file():
        print(f"error: xdc1 binary not found at {BINARY}", file=sys.stderr)
        return None
    proc = subprocess.run(
        [str(BINARY), str(chart)],
        capture_output=True, text=True, timeout=TIMEOUT_SECONDS,
    )
    if proc.returncode != 0:
        print((proc.stderr or "xdc1 failed").strip()[:400], file=sys.stderr)
        return None
    try:
        points = float(json.loads(proc.stdout)["rating"])
    except (json.JSONDecodeError, KeyError, TypeError, ValueError):
        text = (proc.stdout or "").strip()
        print(f"error: unparsable xdc1 output: {text[:200]!r}", file=sys.stderr)
        return None
    return points_to_nd(points, load_scale())


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: xdc1_cli.py chart.osu", file=sys.stderr)
        return 2
    value = run(Path(argv[0]))
    if value is None:
        return 1
    print(f"{value:.6f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
