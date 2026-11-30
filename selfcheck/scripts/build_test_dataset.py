#!/usr/bin/env python3
"""Build the de-leaked test dataset used for ML experiments.

Motivation
----------
`samples/4k/*.osu` carries a lot of information that predicts difficulty
without describing it. Training a model on the raw files therefore measures
label leakage, not difficulty modelling:

* `[Metadata] Version` is the worst offender -- 11.2% of the corpus spells the
  answer out (`Stage XII - Beta [12th Dan] (Marathon)`), and 88% of those read
  within 1 dan of the truth.
* `[General] AudioFilename` embeds the rate (`..._1.05_P.mp3`); 43.8% of the
  corpus carries a rate token somewhere in the file.
* `[Metadata] Creator` leaks the mapper's style, which correlates strongly with
  the difficulty bands that mapper writes for.
* `[Events]` background filenames and `BeatmapID` identify the chart outright.

What is kept
------------
Only fields that describe the chart's objective demands:

* `[General] Mode`                  -- confirm this is 4K mania
* `[Difficulty]` HP / OD / CS / AR   -- judgement parameters
* `[TimingPoints]`                   -- BPM and beat lengths
* `[HitObjects]`                     -- the notes themselves

Output
------
```
selfcheck/test/<16-hex>.osu    cleaned chart, named by content hash
selfcheck/test/labels.csv      file -> ND truth (read this at training time)
```

The hash name guarantees no filename can leak the source, the mapper, the dan
number or the rate.

`labels.csv` keeps `orig_path` and `pattern` **for traceability and grouped
cross-validation only** -- never feed them to a model as features.

Usage
-----
    PYTHONPATH=. python3 selfcheck/scripts/build_test_dataset.py
    PYTHONPATH=. python3 selfcheck/scripts/build_test_dataset.py --out DIR
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SRC = ROOT / "samples" / "4k"
DEFAULT_OUT = ROOT / "selfcheck" / "test"

#: `[Difficulty]` keys that describe the chart rather than its presentation.
KEEP_DIFFICULTY = frozenset({"HPDrainRate", "OverallDifficulty", "CircleSize", "ApproachRate"})


def parse_sections(text: str) -> dict[str, list[str]]:
    """Split a .osu file into `{section name: [raw lines]}`."""
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            current = stripped[1:-1]
            sections[current] = []
            continue
        if current is not None:
            sections[current].append(line)
    return sections


def build_clean(sections: dict[str, list[str]]) -> str:
    """Render a cleaned .osu from the parsed sections."""
    out: list[str] = ["osu file format v14", ""]

    out.append("[General]")
    out.append("Mode: 3")  # this corpus is 4K mania throughout
    out.append("")

    out.append("[Difficulty]")
    for line in sections.get("Difficulty", []):
        key = line.split(":", 1)[0].strip()
        if key in KEEP_DIFFICULTY:
            out.append(line.strip())
    out.append("")

    out.append("[TimingPoints]")
    for line in sections.get("TimingPoints", []):
        if line.strip():
            out.append(line.strip())
    out.append("")

    out.append("[HitObjects]")
    for line in sections.get("HitObjects", []):
        if line.strip():
            out.append(line.strip())
    out.append("")

    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build the de-leaked test dataset.")
    ap.add_argument("--src", default=str(DEFAULT_SRC), help="source dataset (default: samples/4k)")
    ap.add_argument("--out", default=str(DEFAULT_OUT), help="output dir (default: selfcheck/test)")
    ap.add_argument("--csv", default=None, help="labels CSV (default: <src>/uuzs_bench.csv)")
    args = ap.parse_args(argv)

    src = Path(args.src)
    out = Path(args.out)
    csv_path = Path(args.csv) if args.csv else src / "uuzs_bench.csv"

    if not csv_path.exists():
        print(f"error: labels CSV not found: {csv_path}", file=sys.stderr)
        return 2

    out.mkdir(parents=True, exist_ok=True)

    rows = list(csv.DictReader(csv_path.open(encoding="utf-8-sig", newline="")))
    written: list[dict[str, str]] = []
    seen: dict[str, str] = {}   # content hash -> orig_path that produced it
    stats = {"ok": 0, "missing": 0, "empty": 0, "dup": 0}

    for row in rows:
        src_path = src / row["path"]
        if not src_path.exists():
            stats["missing"] += 1
            continue
        sections = parse_sections(src_path.read_text(encoding="utf-8", errors="replace"))
        if not sections.get("HitObjects"):
            stats["empty"] += 1
            continue

        clean = build_clean(sections)
        digest = hashlib.sha256(clean.encode("utf-8")).hexdigest()[:16]
        name = f"{digest}.osu"

        # Byte-identical charts collapse to one hash. Keep both rows so the
        # truth file still matches the CSV, but suffix the second file rather
        # than silently overwriting (this caught a real duplicate pair:
        # tech/Tornado.osu == tech/Tornado [Devastation](interliser).osu).
        if digest in seen:
            stats["dup"] += 1
            suffix = 1
            while f"{digest}_{suffix}.osu" in seen:
                suffix += 1
            name = f"{digest}_{suffix}.osu"
        seen[name] = row["path"]

        (out / name).write_text(clean, encoding="utf-8")
        written.append({
            "file": name,
            "expected": row["expected"],
            "pattern": row["pattern"],
            "subPattern": row["subPattern"],
            # traceability + grouped CV only -- NOT a feature
            "orig_path": row["path"],
        })
        stats["ok"] += 1

    labels = out / "labels.csv"
    with labels.open("w", newline="", encoding="utf-8") as fp:
        writer = csv.DictWriter(
            fp, fieldnames=["file", "expected", "pattern", "subPattern", "orig_path"]
        )
        writer.writeheader()
        writer.writerows(written)

    print(f"source : {src}")
    print(f"output : {out}")
    print(f"written: {stats['ok']}   missing: {stats['missing']}   "
          f"empty: {stats['empty']}   duplicate-content: {stats['dup']}")
    print(f"labels : {labels}  ({len(written)} rows)")

    if stats["missing"]:
        print(f"warning: {stats['missing']} CSV row(s) had no file on disk", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
