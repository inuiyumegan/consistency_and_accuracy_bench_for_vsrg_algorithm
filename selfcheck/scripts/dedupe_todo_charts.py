#!/usr/bin/env python3
"""Remove duplicate charts from the todo staging set.

Applies the four dedup rules agreed with the maintainer:

1. **A chart already in the main dataset wins.** The staging copy is dropped.
   The main library keeps its original-speed chart plus every rate variant that
   has no duplicate; only the *new* pack copy of an already-listed song goes.

2. **REFORM packs repeat each other.** When two packs carry the same chart
   (identical note count + duration), keep the newer pack. Version precedence,
   oldest to newest:

       sample v3 < sample v2 < v2 < v1 < pre-v1 < extra.Dan < ultra.Dan

3. **Upload errors.** `Boulafacet` appears twice in the Malody set with a
   different BPM; the "Sample" copy is the broken upload and is dropped.

4. **Empty rows** in the CSV are dropped.

Rewrites `todo_bench.csv` (UTF-8 BOM + CRLF) and deletes the removed `.osu`
files from disk.

Usage
-----
    PYTHONPATH=. python3 selfcheck/scripts/dedupe_todo_charts.py --dry-run
    PYTHONPATH=. python3 selfcheck/scripts/dedupe_todo_charts.py
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
SAMPLES = ROOT / "samples" / "4k"
DATA = ROOT / "selfcheck" / "data"
TODO_CSV = DATA / "todo_bench.csv"
MAIN_CSV = SAMPLES / "uuzs_bench.csv"

#: REFORM pack precedence, oldest -> newest. Higher wins.
#:
#: `Dan - Pre-v1` is the *earliest* REFORM dump -- it holds the whole 1st-10th
#: set and the numbered packs are its successors, so it must rank below v1/v2
#: despite the "Pre-v1" in its folder name.
PACK_RANK: Dict[str, int] = {
    "Dan - Pre-v1": 5,
    "1st Pack - Sample v3": 10, "2nd Pack - Sample v3": 10, "3rd Pack - Sample v3": 10,
    "1st Pack - Sample": 20, "2nd Pack - Sample": 20, "3rd Pack - Sample": 20,
    "3.5th Pack - Sample": 20, "4th Pack (Unofficial) - Sample": 20,
    "Zeta - v1": 25,
    "Jack - v2": 30, "Speed - v2": 30, "Stamina - v2": 30, "Tech - v2": 30,
    "Missing - Miscellaneous": 30,
    "1st Pack - v2": 35,
    "1st Pack - v1": 40, "2nd Pack - v1": 40,
    "1st Pack - Pre-v1": 50, "2nd Pack - Pre-v1": 50,
    "extra.Dan - Pre-v1": 70,
    "ultra.Dan - Pre-v1": 80,
}

#: Charts flagged as bad uploads: (song fragment, pack to drop).
BAD_UPLOADS = (("boulafacet", "sample"),)


@dataclass
class Chart:
    row: dict
    path: str
    name: str
    title: str
    version: str
    notes: int
    duration: float
    bpm: float
    folder: str
    beatmap_id: str

    @property
    def signature(self) -> Tuple[int, int]:
        """Identity used to spot copies: note count + duration (rounded)."""
        return (self.notes, round(self.duration))


# ---------------------------------------------------------------------------
# .osu parsing
# ---------------------------------------------------------------------------

def read_metadata(text: str) -> Dict[str, str]:
    match = re.search(r"\[Metadata\](.*?)(?=\n\[|\Z)", text, re.S)
    meta: Dict[str, str] = {}
    for line in (match.group(1).splitlines() if match else []):
        if ":" in line:
            key, _, value = line.partition(":")
            meta[key.strip()] = value.strip()
    return meta


def read_bpm(text: str) -> float:
    start = text.find("[TimingPoints]")
    if start < 0:
        return 0.0
    end = text.find("\n[", start + 14)
    for line in text[start + 14: end if end > 0 else len(text)].splitlines():
        parts = line.strip().split(",")
        if len(parts) < 2:
            continue
        try:
            beat_length = float(parts[1])
        except ValueError:
            continue
        if beat_length > 0:
            return 60000.0 / beat_length
    return 0.0


def read_notes(text: str) -> Tuple[int, float]:
    start = text.find("[HitObjects]")
    if start < 0:
        return 0, 0.0
    times: List[int] = []
    for line in text[start:].splitlines():
        if not re.match(r"^\d+,", line):
            continue
        try:
            times.append(int(line.split(",")[2]))
        except (IndexError, ValueError):
            continue
    if not times:
        return 0, 0.0
    return len(times), (max(times) - min(times)) / 1000.0


def folder_of(rel_path: str) -> str:
    parts = rel_path.split("/")
    return parts[1] if rel_path.startswith("_staging") else parts[0]


def load_chart(row: dict) -> Optional[Chart]:
    rel = (row.get("path") or "").strip()
    if not rel:
        return None
    path = SAMPLES / rel
    if not path.exists():
        return None
    text = path.read_text(encoding="utf-8", errors="replace")
    meta = read_metadata(text)
    notes, duration = read_notes(text)
    return Chart(
        row=row, path=rel, name=row.get("name", ""),
        title=meta.get("Title", ""), version=meta.get("Version", ""),
        notes=notes, duration=duration, bpm=read_bpm(text),
        folder=folder_of(rel), beatmap_id=meta.get("BeatmapID", "").strip(),
    )


# ---------------------------------------------------------------------------
# rules
# ---------------------------------------------------------------------------

#: Titles that name a *pack* rather than a song; the real song is in Version.
PACK_TITLES = re.compile(
    r"(malody|~\s*REFORM\s*~|^various artists|impossible jack|inner universe|odoro?bo)",
    re.I,
)


def _normalise(text: str) -> str:
    """Strip rate markers, mapper credit, pack ordinals and punctuation."""
    text = re.sub(r"\s*\(\s*\d+(?:\.\d+)?\s*x\s*\)", " ", text, flags=re.I)
    text = re.sub(r"\s*\[\s*\d+(?:\.\d+)?\s*x\s*rate\s*\]", " ", text, flags=re.I)
    text = re.sub(r"\s*\d+(?:\.\d+)?\s*x\b", " ", text, flags=re.I)
    text = re.sub(r"\s*[\{\(]\s*cut\s*[\}\)]", " ", text, flags=re.I)
    text = re.sub(r"\s*\(\s*(?:radio\s*edit|edit|remix|ver\.?|version)[^()]*\)", " ", text, flags=re.I)
    text = re.sub(r"\s*//.*$", "", text)
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip().lower()


def song_key(chart: Chart) -> str:
    """Normalised song identity.

    Prefers the *Title* because that is the real song for ordinary charts. When
    the Title is a pack name instead ("Malody 4K ...", "Dan ~ REFORM ~ ..."),
    the song lives in the Version tag, so it is read from there.
    """
    title = chart.title.strip()
    version = chart.version.strip()

    if title and not PACK_TITLES.search(title):
        key = _normalise(title)
        if key:
            return key

    # Song hidden in the version tag: strip the dan prefix, then the rate/mapper.
    text = version
    text = re.sub(r"^(?:reg|regular|extra|sp|extra-final|extra-boss|intro|special|last|final)[-\s:]*\d+[a-z]?\s*", "", text, flags=re.I)
    text = re.sub(r"^~\s*(?:extra-)?[\w-]+\s*~\s*", "", text, flags=re.I)
    text = re.sub(r"^u\.dan\d+\s*", "", text, flags=re.I)
    text = re.sub(r"\s*\(marathon\)\s*$", "", text, flags=re.I)
    text = re.sub(r"~.*$", "", text)
    key = _normalise(text)
    if key:
        return key
    return _normalise(version)


#: Staging files that are duplicates of a main-dataset chart but whose CSV row
#: was already removed by hand, leaving the file behind. Song-name matching is
#: NOT used here: the REFORM packs legitimately share song names, and an
#: automatic match deleted 94 valid charts when tried. These are curated.
ORPHAN_FILES: Tuple[str, ...] = (
    # Tobu - Dusk: already in the main set as jack/Dusk(mintapril)[.x1.x]
    "_staging_malody_dan/2408052_v2_reg_1/Various Artists - Malody 4K Dan v2 (Regular)-1 (Leo_Black) [Regular-9 Dusk].osu",
    "_staging_all_zip/Jack - v2/Various Artists - Dan ~ REFORM ~ JackMap Pack (DDMythical) [Dusk ~ 8th ~ (Marathon)].osu",
)


def find_orphan_duplicates(main_songs: set) -> List[Tuple[Path, str]]:
    """Curated staging files that duplicate a main-dataset song."""
    orphans: List[Tuple[Path, str]] = []
    for rel in ORPHAN_FILES:
        path = SAMPLES / rel
        if path.exists():
            orphans.append((path, "duplicate of a main-dataset chart"))
    return orphans


def plan_deletions(charts: List[Chart], main_songs: set) -> List[Tuple[Chart, str]]:
    """Return [(chart, reason)] for everything that should go."""
    doomed: List[Tuple[Chart, str]] = []
    doomed_paths = set()

    # --- rule 1: chart already in the main dataset -------------------------
    for chart in charts:
        key = song_key(chart)
        if not key:
            continue
        if any(key and key in main for main in main_songs):
            doomed.append((chart, "already in main dataset"))
            doomed_paths.add(chart.path)

    # --- rule 3: broken uploads -------------------------------------------
    for chart in charts:
        if chart.path in doomed_paths:
            continue
        haystack = (chart.name + " " + chart.version).lower()
        for fragment, bad_pack in BAD_UPLOADS:
            if fragment in haystack and bad_pack in chart.folder.lower():
                doomed.append((chart, f"broken upload ({fragment})"))
                doomed_paths.add(chart.path)
                break

    # --- rule 2: REFORM packs repeating each other ------------------------
    by_signature: Dict[Tuple[int, int], List[Chart]] = defaultdict(list)
    for chart in charts:
        if chart.path in doomed_paths:
            continue
        if chart.folder not in PACK_RANK:
            continue
        by_signature[chart.signature].append(chart)

    for signature, items in by_signature.items():
        if len(items) < 2:
            continue
        if len({c.folder for c in items}) < 2:
            continue        # same pack twice is not this rule's business
        keep = max(items, key=lambda c: PACK_RANK[c.folder])
        for chart in items:
            if chart is not keep:
                doomed.append((chart, f"superseded by {keep.folder}"))
                doomed_paths.add(chart.path)

    return doomed


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Remove duplicate charts from the todo set.")
    ap.add_argument("--dry-run", action="store_true", help="report only, change nothing")
    ap.add_argument("--keep-files", action="store_true",
                    help="rewrite the CSV but leave the .osu files on disk")
    args = ap.parse_args(argv)

    rows = list(csv.DictReader(TODO_CSV.open(encoding="utf-8-sig", newline="")))
    fieldnames = list(rows[0].keys()) if rows else []

    empty_rows = [r for r in rows if not (r.get("path") or "").strip()]
    live_rows = [r for r in rows if (r.get("path") or "").strip()]

    charts = [c for c in (load_chart(r) for r in live_rows) if c is not None]

    main_songs = {
        song_key(Chart(row={}, path=r["path"], name="", title="", version="",
                       notes=0, duration=0.0, bpm=0.0, folder="", beatmap_id=""))
        for r in csv.DictReader(MAIN_CSV.open(encoding="utf-8-sig"))
    }
    main_songs.discard("")

    doomed = plan_deletions(charts, main_songs)
    doomed_paths = {c.path for c, _ in doomed}

    print(f"todo rows        : {len(rows)}")
    print(f"  empty rows     : {len(empty_rows)}")
    print(f"  live charts    : {len(charts)}")
    print(f"  to delete      : {len(doomed)}")
    print(f"  remaining      : {len(charts) - len(doomed)}")
    print()

    if doomed:
        print("=" * 92)
        print("DELETIONS")
        print("=" * 92)
        by_reason: Dict[str, List[Chart]] = defaultdict(list)
        for chart, reason in doomed:
            by_reason[reason].append(chart)
        for reason, items in sorted(by_reason.items(), key=lambda x: -len(x[1])):
            print(f"\n[{len(items)}] {reason}")
            for chart in items:
                print(f"    {chart.notes:5d}音符 {chart.bpm:7.2f}bpm  {chart.name[:56]}")
                print(f"        {chart.path}")
        print()

    if args.dry_run:
        print("dry run -- nothing changed")
        return 0

    kept_rows = [r for r in live_rows if (r.get("path") or "").strip() not in doomed_paths]
    with TODO_CSV.open("w", encoding="utf-8-sig", newline="") as fp:
        writer = csv.DictWriter(fp, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in kept_rows:
            writer.writerow({k: row.get(k, "") for k in fieldnames})

    removed_files = 0
    if not args.keep_files:
        for chart in [c for c, _ in doomed]:
            target = SAMPLES / chart.path
            if target.exists():
                target.unlink()
                removed_files += 1

    # Orphans: song already covered by the main dataset, row already gone from
    # the CSV, but the .osu file is still sitting in a staging folder.
    orphans = find_orphan_duplicates(main_songs)
    if orphans:
        print()
        print("=" * 92)
        print("ORPHAN STAGING FILES (already in main dataset)")
        print("=" * 92)
        for path, reason in orphans:
            print(f"    {path.relative_to(SAMPLES).as_posix()}")
            print(f"        {reason}")
        if not args.keep_files:
            for path, _ in orphans:
                path.unlink()
            removed_files += len(orphans)
            print(f"  removed {len(orphans)} orphan file(s)")

    print()
    print(f"CSV written      : {len(kept_rows)} rows (dropped {len(empty_rows)} empty)")
    print(f"files removed    : {removed_files}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
