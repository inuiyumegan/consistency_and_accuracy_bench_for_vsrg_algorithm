#!/usr/bin/env python3
"""List charts that look like the same underlying map across different packs.

Motivation
----------
The same song is often re-packaged by several dan systems (Malody, REFORM,
"Missing", official courses). Filenames do not reveal this -- the Dusk case
only became visible by reading `.osu` metadata. This script surfaces candidate
duplicates by comparing three cheap, objective signals:

* **song name**   -- normalised title (rate / mapper / pack prefix stripped)
* **note count**  -- identical or near-identical note counts
* **BPM**         -- identical BPM means the same rate; a different BPM means a
                     rate-shifted copy, which is *not* a duplicate

It only reports candidates; nothing is deleted or rewritten.

Usage
-----
    PYTHONPATH=. python3 selfcheck/scripts/find_duplicate_charts.py
    PYTHONPATH=. python3 selfcheck/scripts/find_duplicate_charts.py --scope todo
    PYTHONPATH=. python3 selfcheck/scripts/find_duplicate_charts.py --note-tol 0 --bpm-tol 0.01
"""

from __future__ import annotations

import argparse
import csv
import os
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]
SAMPLES = ROOT / "samples" / "4k"
DATA = ROOT / "selfcheck" / "data"

#: Rate suffixes/markers stripped before comparing song names.
RATE_PATTERNS = (
    r"\s*\(\s*\d+(?:\.\d+)?\s*x\s*\)",          # (1.2x)
    r"\s*\[\s*\d+(?:\.\d+)?\s*x\s*rate\s*\]",  # [1.2x Rate]
    r"\s*\d+(?:\.\d+)?\s*x\b",                     # 1.2x
    r"\s*\{\s*cut\s*\}",
    r"\s*\(\s*cut\s*\)",
)

#: Pack prefixes that say nothing about the song itself.
PACK_PATTERNS = (
    r"^v\d+(?:\s+pack\s+\d+)?(?:\s+sample)?\s*",    # 'v3 Pack 1 SAMPLE'
    r"^(?:dan\s*sample|pack\s*\d+(?:\.\d+)?\s*sample|pack\s*\d+(?:\.\d+)?)\s*",
    r"^(?:missing|jack|speed|tech|stamina|dan|extra\.dan|ultra\.dan)\s*",
    r"^v\d+(?:\s+sample)?(?:-[\w+]+)?\s*",              # 'v2-Tech'
)


@dataclass
class Chart:
    path: str
    name: str
    title: str
    version: str
    creator: str
    notes: int
    bpm: float
    duration: float
    song_key: str


def read_meta(text: str) -> Dict[str, str]:
    match = re.search(r"\[Metadata\](.*?)(?=\n\[|\Z)", text, re.S)
    meta: Dict[str, str] = {}
    for line in (match.group(1).splitlines() if match else []):
        if ":" in line:
            key, _, value = line.partition(":")
            meta[key.strip()] = value.strip()
    return meta


def read_timing_bpm(text: str) -> float:
    """First uninherited timing point's BPM (60000 / beatLength)."""
    start = text.find("[TimingPoints]")
    if start < 0:
        return 0.0
    end = text.find("\n[", start + 14)
    block = text[start + 14: end if end > 0 else len(text)]
    for line in block.splitlines():
        parts = line.strip().split(",")
        if len(parts) < 2:
            continue
        try:
            beat_length = float(parts[1])
        except ValueError:
            continue
        # uninherited points have positive beat length
        if beat_length > 0:
            return 60000.0 / beat_length
    return 0.0


def read_notes(text: str) -> Tuple[int, float]:
    """(note count, duration in seconds) from [HitObjects]."""
    start = text.find("[HitObjects]")
    if start < 0:
        return 0, 0.0
    times: List[int] = []
    for line in text[start:].splitlines():
        if not re.match(r"^\d+,", line):
            continue
        parts = line.split(",")
        try:
            times.append(int(parts[2]))
        except (IndexError, ValueError):
            continue
    if not times:
        return 0, 0.0
    return len(times), (max(times) - min(times)) / 1000.0


def song_key_of(title: str, version: str) -> str:
    """Best-effort song identity: title, then version with rate/mapper removed."""
    key = title.strip()
    if not key or key.lower() in ("various artists", ""):
        key = version
    for pattern in RATE_PATTERNS:
        key = re.sub(pattern, " ", key, flags=re.I)
    key = re.sub(r"\s*//.*$", "", key)                 # drop '// mapper'
    key = re.sub(r"~\s*(?:extra-)?[\w-]+\s*~", " ", key, flags=re.I)   # '~ 8th ~'
    key = re.sub(r"\b(?:marathon|extra|regular)\b", " ", key, flags=re.I)
    key = re.sub(r"\b\d+(?:st|nd|rd|th)\b", " ", key, flags=re.I)       # '8th'
    key = re.sub(r"[^\w\s]", " ", key)
    key = re.sub(r"\s+", " ", key).strip().lower()
    for pattern in PACK_PATTERNS:
        key = re.sub(pattern, "", key, flags=re.I).strip()
    return key


def song_from_version(version: str) -> str:
    """Song name buried in a version tag: 'Reg-9 Dusk' -> 'dusk'."""
    text = version
    text = re.sub(r"^(?:reg|regular|extra|sp|extra-final|extra-boss)[-\s]*\d*[a-z]?\s*", "", text, flags=re.I)
    text = re.sub(r"^~\s*(?:extra-)?[\w-]+\s*~\s*", "", text, flags=re.I)
    text = re.sub(r"\s*\(marathon\)\s*$", "", text, flags=re.I)
    for pattern in RATE_PATTERNS:
        text = re.sub(pattern, " ", text, flags=re.I)
    text = re.sub(r"\s*//.*$", "", text)
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip().lower()


def load_charts(paths: Sequence[Path], names: Dict[str, str]) -> List[Chart]:
    charts: List[Chart] = []
    for path in paths:
        rel = path.relative_to(SAMPLES).as_posix()
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        meta = read_meta(text)
        notes, duration = read_notes(text)
        if notes == 0:
            continue
        title = meta.get("Title", "")
        version = meta.get("Version", "")
        charts.append(Chart(
            path=rel,
            name=names.get(rel) or meta.get("Version", ""),
            title=title,
            version=version,
            creator=meta.get("Creator", ""),
            notes=notes,
            bpm=read_timing_bpm(text),
            duration=duration,
            song_key=song_key_of(title, version) or song_from_version(version),
        ))
    return charts


def group_candidates(
    charts: Sequence[Chart],
    note_tol: int,
    bpm_tol: float,
) -> List[List[Chart]]:
    """Group charts sharing a song key, then split by note count and BPM."""
    by_song: Dict[str, List[Chart]] = defaultdict(list)
    for chart in charts:
        if chart.song_key:
            by_song[chart.song_key].append(chart)

    groups: List[List[Chart]] = []
    for key, items in by_song.items():
        if len(items) < 2:
            continue
        # Cluster by (note count, bpm) so rate-shifted copies stay separate.
        items = sorted(items, key=lambda c: (c.notes, c.bpm))
        cluster: List[Chart] = []
        for chart in items:
            if cluster:
                ref = cluster[0]
                close = (
                    abs(chart.notes - ref.notes) <= note_tol
                    and (bpm_tol <= 0 or abs(chart.bpm - ref.bpm) <= bpm_tol)
                )
                if not close:
                    if len(cluster) > 1:
                        groups.append(cluster)
                    cluster = []
            cluster.append(chart)
        if len(cluster) > 1:
            groups.append(cluster)
    return groups


def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Report likely duplicate charts.")
    ap.add_argument("--scope", choices=["todo", "main", "all"], default="todo",
                    help="todo = selfcheck/data/todo_bench.csv, main = uuzs_bench.csv, all = every .osu")
    ap.add_argument("--note-tol", type=int, default=5,
                    help="max note-count difference inside one duplicate group (default 5)")
    ap.add_argument("--bpm-tol", type=float, default=0.5,
                    help="max BPM difference (default 0.5; 0 = ignore BPM)")
    ap.add_argument("--csv", default=str(DATA / "todo_bench.csv"))
    args = ap.parse_args(argv)

    names: Dict[str, str] = {}
    if args.scope == "todo":
        rows = list(csv.DictReader(Path(args.csv).open(encoding="utf-8-sig")))
        rels = [(r.get("path") or "").strip() for r in rows]
        names = {(r.get("path") or "").strip(): (r.get("name") or "") for r in rows}
        paths = [SAMPLES / r for r in rels if r and (SAMPLES / r).exists()]
    elif args.scope == "main":
        rows = list(csv.DictReader((SAMPLES / "uuzs_bench.csv").open(encoding="utf-8-sig")))
        rels = [r["path"] for r in rows]
        paths = [SAMPLES / r for r in rels if (SAMPLES / r).exists()]
    else:
        paths = [p for p in SAMPLES.rglob("*.osu")]

    charts = load_charts(paths, names)
    print(f"scope={args.scope}  charts={len(charts)}  "
          f"note_tol={args.note_tol}  bpm_tol={args.bpm_tol}")
    print()

    groups = group_candidates(charts, args.note_tol, args.bpm_tol)
    if not groups:
        print("no duplicate candidates")
        return 0

    print(f"{len(groups)} candidate group(s)\n")
    for index, group in enumerate(sorted(groups, key=lambda g: -len(g)), start=1):
        bpms = {round(c.bpm, 2) for c in group}
        notes = [c.notes for c in group]
        print(f"[{index}] song={group[0].song_key!r}  "
              f"n={len(group)}  notes={min(notes)}-{max(notes)}  bpm={'/'.join(f'{b:g}' for b in sorted(bpms))}")
        for chart in sorted(group, key=lambda c: c.notes):
            print(f"      {chart.notes:5d} notes  {chart.bpm:7.2f} bpm  {chart.duration:6.1f}s  "
                  f"{chart.path}")
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
