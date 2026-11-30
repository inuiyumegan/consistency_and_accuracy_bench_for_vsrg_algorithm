#!/usr/bin/env python3
"""Compact the `song` column of the reference tables.

The raw names are OsuBeatmapSet titles ("Various Artists - Malody 4K Extra Dan
v2-Tech (zhangjunyan) [Extra-6 Death]"), which is far more text than a
difficulty table needs. This script keeps only what distinguishes one row from
another: the pack/album fragment plus the version tag.

    Various Artists - Malody 4K Extra Dan v2-Tech (zhangjunyan) [Extra-6 Death]
        -> v2-Tech[Extra-6 Death]

    Various Artists - Dan ~ REFORM ~ MissingMap (Various Mappers) [A Fool Moon Night ~ Zeta ~ (Marathon)]
        -> Missing[A Fool Moon Night ~ Zeta ~ (Marathon)]

    Various Artists - Dan ~ REFORM ~ SpeedMap Pack (DDMythical) [Edison 1.2x ~ Beta ~ (Marathon)]
        -> Speed[Edison 1.2x ~ Beta ~ (Marathon)]

    Various Artists - Dan ~ REFORM ~ v3 SAMPLE Pack 3 (DDMythical) [1st (Marathon)]
        -> v3 Pack 3 SAMPLE[1st (Marathon)]

Rewrites `selfcheck/data/reference_bench.csv` and
`selfcheck/data/todo_bench.csv` in place, preserving UTF-8 BOM + CRLF.
Idempotent: running it twice is a no-op.

Usage
-----
    python3 selfcheck/scripts/compact_song_names.py --dry-run
    python3 selfcheck/scripts/compact_song_names.py
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path
from typing import Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "selfcheck" / "data"
TARGETS = (
    (DATA / "reference_bench.csv", "song"),
    (DATA / "todo_bench.csv", "name"),
)

#: Parenthesised tokens that carry meaning and must survive `drop_trailing_mapper`.
SEMANTIC_PAREN = re.compile(
    r"(Sample|Unofficial|Marathon|Cut|Edit|Part\.?\s*\d+)", re.I
)


# ---------------------------------------------------------------------------
# parsing helpers
# ---------------------------------------------------------------------------

def strip_artist(text: str) -> str:
    """Drop the leading 'Various Artists - '."""
    return re.sub(r"^Various? Artists? - ", "", text, flags=re.I).strip()


def split_title_version(text: str) -> Tuple[str, str]:
    """Split 'Title [Version]' on ' [' so bracket metadata like ([GS]hina) survives."""
    match = re.search(r"\s+\[", text)
    if not match:
        return text.strip(), ""
    title = text[: match.start()].strip()
    version = text[match.end():].strip()
    # Drop the ']' that balances the opening bracket we just consumed.
    depth = 1
    for index, char in enumerate(version):
        if char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
            if depth == 0:
                return title, version[:index].strip()
    return title, version.rstrip().rstrip("]").strip()


def drop_trailing_mapper(text: str) -> str:
    """Remove a trailing '(mapper)' but keep semantic parentheses."""
    match = re.search(r"\s*\(([^()]*)\)\s*$", text)
    if not match:
        return text
    if SEMANTIC_PAREN.fullmatch(match.group(1).strip()):
        return text
    return text[: match.start()].strip()


# ---------------------------------------------------------------------------
# family-specific compaction
# ---------------------------------------------------------------------------

def compact_malody(title: str) -> Optional[str]:
    """'Malody 4K Extra Dan v2-Tech' -> 'v2-Tech'."""
    if not re.search(r"malody", title, re.I):
        return None

    text = drop_trailing_mapper(title)

    suffix = ""
    part = re.search(r"\(\s*Part\.?\s*(\d+)\s*\)", text, re.I)
    if part:
        suffix = f" Part{part.group(1)}"
        text = (text[: part.start()] + text[part.end():]).strip()

    text = re.sub(r"^Malody\s*4\s*K\s*", "", text, flags=re.I)
    text = re.sub(r"^(Regular|Extra)\s*Dans?\s*", "", text, flags=re.I)
    text = re.sub(r"\s*\(\s*Sample\s*\)\s*", " Sample ", text, flags=re.I)
    # Performer tags like '([GS]hina)' add nothing to the chart identity.
    text = re.sub(r"\s*\(\s*\[[^\]]*\][^()]*\)", "", text)
    text = re.sub(r"\s*([-+])\s*", r"\1", text)      # 'Sample -Jack' -> 'Sample-Jack'
    text = re.sub(r"\s+", " ", text).strip(" -")
    return (text + suffix).strip()


def compact_reform(title: str) -> Optional[str]:
    """'Dan ~ REFORM ~ SpeedMap Pack' -> 'Speed'."""
    if not re.search(r"~\s*REFORM\s*~", title, re.I):
        return None

    text = drop_trailing_mapper(title)
    left, _, right = text.partition("~ REFORM ~")
    left, right = left.strip(), right.strip()

    # 'extra.Dan ~ REFORM ~ Pack' / 'ultra.Dan ...' keep their own prefix.
    if left and re.search(r"[a-z]\.dan$", left, re.I):
        return left

    rest = right
    unofficial = ""
    match = re.search(r"\(\s*Unofficial\s*\)", rest, re.I)
    if match:
        unofficial = " (Unofficial)"
        rest = (rest[: match.start()] + rest[match.end():]).strip()

    has_sample = bool(re.search(r"\bSAMPLE\b", rest, re.I))
    rest = re.sub(r"\bSAMPLE\b", "", rest, flags=re.I)
    rest = re.sub(r"\s*Pack\s*$", "", rest, flags=re.I)
    rest = re.sub(r"\s+", " ", rest).strip(" -")
    rest = re.sub(r"^(Speed|Jack|Tech|Stamina|Missing)Map$", r"\1", rest, flags=re.I)

    if not rest:
        rest = "Dan"          # bare 'Dan ~ REFORM ~ Pack'
    if has_sample:
        rest = f"{rest} SAMPLE"
    return (rest + unofficial).strip() or right


def compact_name(raw: str) -> str:
    """Full pipeline: artist -> title/version -> family compaction."""
    text = strip_artist(raw)
    title, version = split_title_version(text)

    compacted = compact_malody(title)
    if compacted is None:
        compacted = compact_reform(title)
    if compacted is None:
        compacted = drop_trailing_mapper(title)

    return f"{compacted}[{version}]" if version else compacted


# ---------------------------------------------------------------------------
# io
# ---------------------------------------------------------------------------

def rewrite(csv_path: Path, column: str, dry_run: bool) -> int:
    if not csv_path.exists():
        print(f"skip (missing): {csv_path}", file=sys.stderr)
        return 0

    raw = csv_path.read_bytes()
    had_bom = raw[:3] == bytes([0xEF, 0xBB, 0xBF])

    with csv_path.open(encoding="utf-8-sig", newline="") as fp:
        rows = list(csv.DictReader(fp))
    if not rows or column not in rows[0]:
        print(f"skip (no column {column!r}): {csv_path}", file=sys.stderr)
        return 0

    fieldnames = list(rows[0].keys())
    changed = 0
    for row in rows:
        before = row[column]
        after = compact_name(before)
        if after != before:
            changed += 1
            row[column] = after

    print(f"{csv_path.name}: {len(rows)} rows, {changed} renamed (bom={had_bom})")
    if dry_run:
        for row in rows[:5]:
            print(f"    {row[column]}")
        return changed

    with csv_path.open("w", encoding="utf-8-sig", newline="") as fp:
        writer = csv.DictWriter(fp, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})
    return changed


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Compact song names in the reference tables.")
    ap.add_argument("--dry-run", action="store_true", help="show the result without writing")
    args = ap.parse_args(argv)

    total = 0
    for path, column in TARGETS:
        total += rewrite(path, column, args.dry_run)
    print(f"total renamed: {total}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
