#!/usr/bin/env python3
"""Derive per-song note counts for a chart, following the osu-split convention.

Motivation
----------
The manifest's key_count column historically used a fixed 3000 ms silence
threshold to split courses into songs. That heuristic is blunt: a course whose
songs run into each other without a long pause splits too coarsely, and a song
with a genuine 3-second hold or breather splits into meaningless fragments.

This tool implements the convention used by the osu!mania community tool
'nonebot-plugin-osumania-toolkit' (LeoBlackMT), whose note-splitting logic is
ported from 'uzxn/osu-split' (osu-split.c), with two domain refinements:

  1. Courses default to 4 songs instead of guessing song count from every break
     interval. Exceptions (e.g. 3-song jack courses such as Cyclone / Joker /
     Stellar Extra, or other 2/3/5/6/7-song packs) live in a table at
     'selfcheck/course_song_counts.csv' and can also be pinned via '--songs'.
  2. When a course has more '[Events]' breaks than 'songs - 1', breaks that
     coincide with an uninherited red TimingPoint (new song BPM reset) take
     priority over mid-song breathers, with break duration as tie-breaker.
  3. When there are fewer breaks than cuts, fall back to the widest gaps
     between consecutive note starts, then equal time division.

Weighting follows the same tool: RC counts 1, and LN optionally counts 2
('--sv2'), matching the "SV2" note-weight convention used by the dan-course
community. Non-course charts stay a single segment unless '--songs' is given.

Usage
-----
    # single chart: charts under course/ default to 4 songs (or table value)
    PYTHONPATH=. python3 selfcheck/tools/note_count_split.py \
        'samples/4k/course/Various Artists - Dan ~ REFORM ~ v3 SAMPLE Pack 2 (DDMythical) [6th (Marathon)].osu'

    # pin the number of songs explicitly
    PYTHONPATH=. python3 selfcheck/tools/note_count_split.py chart.osu --songs 3

    # compare pattern=course rows in uuzs_bench.csv (dry run)
    PYTHONPATH=. python3 selfcheck/tools/note_count_split.py --manifest

    # scan a specific folder (skips non-course charts known to the CSV)
    PYTHONPATH=. python3 selfcheck/tools/note_count_split.py --dir samples/4k/course

    # write recomputed key_count for pattern=course back to CSV (writes .bak first)
    PYTHONPATH=. python3 selfcheck/tools/note_count_split.py --manifest --apply
"""

from __future__ import annotations

import argparse
import bisect
import csv
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple, Union

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from cab.parser.osu_parser import Beatmap  # noqa: E402

SAMPLES = ROOT / "samples" / "4k"
CSV_UUZS = SAMPLES / "uuzs_bench.csv"
DEFAULT_SONG_COUNTS_CSV = ROOT / "selfcheck" / "course_song_counts.csv"

#: Standard dan courses contain 4 songs unless overridden in course_song_counts.csv
#: or via '--songs'.
DEFAULT_COURSE_SONGS = 4

#: Legacy '--auto-songs' minimum break duration threshold.
DEFAULT_MIN_BREAK_MS = 2000

#: LN is type bit 128, the same bit the osu! file format uses.
LN_TYPE_BIT = 128


@dataclass
class Segment:
    start_ms: int
    end_ms: int
    notes: int
    weighted: int

    @property
    def duration_s(self) -> float:
        return (self.end_ms - self.start_ms) / 1000.0


@dataclass
class SplitResult:
    segments: List[Segment] = field(default_factory=list)
    cut_source: str = "equal"          # "breaks" | "gaps" | "equal" | "none"
    total_notes: int = 0
    total_weighted: int = 0
    sv2: bool = False

    @property
    def counts(self) -> str:
        """Per-segment counts in the mode the split was made with.

        With '--sv2' this is the weighted column, because that is the number
        the caller asked for; 'plain_counts' always gives the unweighted one.
        """
        return self.weighted_counts if self.sv2 else self.plain_counts

    @property
    def plain_counts(self) -> str:
        return "-".join(str(s.notes) for s in self.segments)

    @property
    def weighted_counts(self) -> str:
        return "-".join(str(s.weighted) for s in self.segments)


def _normalize_chart_key(value: Union[Path, str]) -> str:
    return str(value).strip().replace("\\", "/")


def _is_in_course_dir(path: Path) -> bool:
    return any(part.lower() == "course" for part in path.parts[:-1])


def _is_subpath(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def load_song_count_overrides(
    table_path: Optional[Path] = DEFAULT_SONG_COUNTS_CSV,
) -> Dict[str, int]:
    """Load chart -> song-count overrides from a CSV table ('chart,songs,...')."""
    if table_path is None or not table_path.is_file():
        return {}

    overrides: Dict[str, int] = {}
    with table_path.open(encoding="utf-8-sig", newline="") as fp:
        reader = csv.DictReader(fp)
        for row in reader:
            raw_chart = (row.get("chart") or "").strip()
            if not raw_chart or raw_chart.startswith("#"):
                continue
            raw_songs = (row.get("songs") or "").strip()
            try:
                songs = int(raw_songs)
            except ValueError as exc:
                raise ValueError(
                    f"invalid songs value {raw_songs!r} for {raw_chart!r} in {table_path}"
                ) from exc
            if songs < 1:
                raise ValueError(
                    f"songs must be >= 1 for {raw_chart!r} in {table_path}, got {songs}"
                )
            key = _normalize_chart_key(raw_chart)
            if key in overrides and overrides[key] != songs:
                raise ValueError(
                    f"conflicting overrides for {key!r} in {table_path}: "
                    f"{overrides[key]} vs {songs}"
                )
            overrides[key] = songs
    return overrides


def resolve_course_songs(
    chart_path: Union[Path, str],
    overrides: Optional[Dict[str, int]] = None,
    default_songs: int = DEFAULT_COURSE_SONGS,
    samples_dir: Path = SAMPLES,
) -> Tuple[int, str]:
    """Resolve expected song count for a course chart as (songs, source_label)."""
    if overrides:
        p = Path(chart_path)
        candidates: List[str] = []
        if p.is_absolute():
            try:
                candidates.append(_normalize_chart_key(p.resolve().relative_to(samples_dir.resolve())))
            except ValueError:
                pass
        candidates.append(_normalize_chart_key(chart_path))
        candidates.append(p.name)
        for key in candidates:
            if key in overrides:
                return overrides[key], "table"
    return default_songs, "default"


DEFAULT_BREAK_IGNORES_CSV = ROOT / "selfcheck" / "course_break_ignores.csv"
_BREAK_IGNORES: Optional[Dict[Tuple[str, str], Set[int]]] = None


def load_break_ignores(
    table_path: Path = DEFAULT_BREAK_IGNORES_CSV,
) -> Dict[Tuple[str, str], Set[int]]:
    """(Title, Version) -> '[Events]' break start times that are NOT seams.

    For courses where a mid-song breather is indistinguishable from a real
    inter-song break; table columns: 'title,version,ignore_break_starts,note'
    ('ignore_break_starts' is ';'-separated ms values).
    """
    table: Dict[Tuple[str, str], Set[int]] = {}
    if not table_path.is_file():
        return table
    with table_path.open(encoding="utf-8-sig", newline="") as fp:
        for row in csv.DictReader(fp):
            title = (row.get("title") or "").strip()
            if not title or title.startswith("#"):
                continue
            key = (title, (row.get("version") or "").strip())
            raw = (row.get("ignore_break_starts") or "").replace(",", ";")
            table.setdefault(key, set()).update(
                int(v) for v in raw.split(";") if v.strip()
            )
    return table


def _ignored_break_starts(beatmap: Beatmap) -> Set[int]:
    global _BREAK_IGNORES
    if _BREAK_IGNORES is None:
        _BREAK_IGNORES = load_break_ignores()
    meta = getattr(beatmap, "metadata", {}) or {}
    return _BREAK_IGNORES.get(
        (str(meta.get("Title", "")).strip(), str(meta.get("Version", "")).strip()),
        set(),
    )


def parse_breaks(beatmap: Beatmap) -> List[Tuple[int, int]]:
    """Extract '[Events]' break periods as (start_ms, end_ms), start-sorted.

    Accepts both the numeric form ('2,start,end') and the legacy keyword form
    ('Break,start,end'), which some old maps still carry.
    """
    breaks: List[Tuple[int, int]] = []
    for raw in beatmap.events:
        line = raw.strip()
        if not line or line.startswith("//"):
            continue
        parts = [part.strip() for part in line.split(",")]
        if len(parts) < 3:
            continue
        if parts[0] not in ("2", "Break"):
            continue
        try:
            start = int(float(parts[1]))
            end = int(float(parts[2]))
        except ValueError:
            continue
        if end > start:
            breaks.append((start, end))
    breaks.sort()
    return breaks


def note_points(beatmap: Beatmap) -> List[Tuple[int, int]]:
    """(start_ms, is_ln) per object, sorted by start time.

    Only the head counts as a note; an LN's tail is not a separate press. That
    matches both the upstream tool and CAB-VA's own key_count definition, which
    counts '[HitObjects]' rows rather than LN endpoints.
    """
    return sorted(
        ((obj.time, bool(obj.type & LN_TYPE_BIT)) for obj in beatmap.hit_objects),
        key=lambda item: item[0],
    )


def widest_gaps(points: List[Tuple[int, int]], count: int) -> List[float]:
    """Midpoints of the 'count' widest gaps between consecutive note starts."""
    if count <= 0 or len(points) < 2:
        return []
    gaps = []
    for index in range(len(points) - 1):
        left = points[index][0]
        right = points[index + 1][0]
        if right > left:
            gaps.append((right - left, left, right))
    if not gaps:
        return []
    gaps.sort(key=lambda item: (-item[0], item[1]))
    chosen = sorted(gaps[:count], key=lambda item: item[1])
    return [(left + right) / 2.0 for _, left, right in chosen]


def automatic_cuts(breaks: List[Tuple[int, int]], min_break_ms: int) -> List[float]:
    """Every break long enough to be a real inter-song pause, as midpoints."""
    return [
        (start + end) / 2.0
        for start, end in breaks
        if (end - start) >= min_break_ms
    ]


def _uninherited_tp_times(beatmap: Beatmap) -> List[float]:
    return sorted(
        float(tp.time)
        for tp in beatmap.timing_points
        if tp.uninherited and tp.beat_length > 0
    )


def _break_has_red_tp(
    break_span: Tuple[int, int],
    note_times: List[int],
    red_tp_times: List[float],
) -> bool:
    """True when an uninherited BPM timing point resets around this break."""
    if not red_tp_times:
        return False
    start, end = break_span
    mid = (start + end) / 2.0
    next_idx = bisect.bisect_right(note_times, mid)
    next_note = note_times[next_idx] if next_idx < len(note_times) else end
    lo = start - 500
    hi = max(end + 2000, min(end + 5000, next_note + 500))
    tp_idx = bisect.bisect_left(red_tp_times, lo)
    return tp_idx < len(red_tp_times) and red_tp_times[tp_idx] <= hi


MAX_ISLAND_NOTES = 1
GAP_BREAK_EXCLUDE_MS = 3000


def _merge_adjacent_breaks(
    breaks: List[Tuple[int, int]],
    note_times: List[int],
) -> List[Tuple[int, int]]:
    """Drop breaks that only bracket a handful of stray notes.

    Two breaks with <= MAX_ISLAND_NOTES notes between them are a mid-song
    breather around an isolated note, not an inter-song seam, so the whole
    cluster is discarded (the widest-gap fill then finds the real seams).
    """
    groups: List[List[Tuple[int, int]]] = []
    for start, end in sorted(breaks):
        if groups:
            prev_end = max(e for _, e in groups[-1])
            between = bisect.bisect_left(note_times, start) - bisect.bisect_right(
                note_times, prev_end
            )
            if between <= MAX_ISLAND_NOTES:
                groups[-1].append((start, end))
                continue
        groups.append([(start, end)])
    return [g[0] for g in groups if len(g) == 1]


def _breaks_plus_gaps(
    breaks: List[Tuple[int, int]],
    points: List[Tuple[int, int]],
    required: int,
) -> List[float]:
    """Too few breaks: keep them all and fill the rest with widest note gaps."""
    cuts = [(s + e) / 2.0 for s, e in breaks]
    if not cuts:
        return []
    candidates = []
    for index in range(len(points) - 1):
        left, right = points[index][0], points[index + 1][0]
        mid = (left + right) / 2.0
        if right <= left:
            continue
        if any(
            s - GAP_BREAK_EXCLUDE_MS <= mid <= e + GAP_BREAK_EXCLUDE_MS
            for s, e in breaks
        ):
            continue
        candidates.append((right - left, left, mid))
    candidates.sort(key=lambda item: (-item[0], item[1]))
    cuts.extend(mid for _, _, mid in candidates[: required - len(cuts)])
    return sorted(cuts) if len(cuts) == required else []


def select_break_cuts(
    beatmap: Beatmap,
    breaks: List[Tuple[int, int]],
    points: List[Tuple[int, int]],
    required: int,
) -> List[float]:
    """Choose 'required' break midpoints when enough '[Events]' breaks exist.

    When there are more breaks than seams, inter-song breaks that accompany an
    uninherited timing point (BPM change/reset for the incoming chart) are
    preferred over mid-song breathers, with break duration breaking ties.
    """
    if required <= 0:
        return []
    ignored = _ignored_break_starts(beatmap)
    if ignored:
        breaks = [b for b in breaks if b[0] not in ignored]
    note_times = [p[0] for p in points]
    breaks = _merge_adjacent_breaks(breaks, note_times)
    if len(breaks) < required:
        return _breaks_plus_gaps(breaks, points, required)
    if len(breaks) == required:
        return [(s + e) / 2.0 for s, e in breaks]

    red_tps = _uninherited_tp_times(beatmap)
    ranked = sorted(
        breaks,
        key=lambda item: (
            _break_has_red_tp(item, note_times, red_tps),
            item[1] - item[0],
            item[0],
        ),
        reverse=True,
    )[:required]
    return [(s + e) / 2.0 for s, e in sorted(ranked)]


def split_notes(
    beatmap: Beatmap,
    songs: Optional[int] = None,
    sv2: bool = False,
    min_break_ms: int = DEFAULT_MIN_BREAK_MS,
    is_course: bool = False,
    auto_songs: bool = False,
) -> SplitResult:
    """Split a chart's notes into per-song buckets.

    For course charts ('is_course=True'), omitted 'songs' defaults to 4 songs
    unless 'auto_songs=True' (legacy break-threshold detection). Single charts
    ('is_course=False' and 'songs is None') stay one segment.
    """
    points = note_points(beatmap)
    result = SplitResult()
    if not points:
        return result

    weight = (lambda is_ln: 2 if (sv2 and is_ln) else 1)

    target_songs = songs
    if target_songs is None and is_course and not auto_songs:
        target_songs = DEFAULT_COURSE_SONGS

    if target_songs is not None and target_songs <= 1:
        start, end = points[0][0], max(p[0] for p in points)
        notes = len(points)
        weighted = sum(weight(is_ln) for _, is_ln in points)
        result.segments = [Segment(start, end, notes, weighted)]
        result.cut_source = "none"
        result.total_notes = notes
        result.total_weighted = weighted
        result.sv2 = sv2
        return result

    breaks = parse_breaks(beatmap)

    if target_songs is not None:
        required = target_songs - 1
        cuts = select_break_cuts(beatmap, breaks, points, required)
        source = "breaks" if cuts else "equal"
        if not cuts:
            cuts = widest_gaps(points, required)
            if cuts:
                source = "gaps"
        if not cuts:
            start = points[0][0]
            span = max(p[0] for p in points) - start
            cuts = [start + span * i / target_songs for i in range(1, target_songs)]
            source = "equal"
    elif is_course:
        cuts = automatic_cuts(breaks, min_break_ms)
        source = "breaks" if cuts else "none"
    else:
        cuts = []
        source = "none"

    cuts.sort()
    bounds = [points[0][0] - 1e-9] + cuts + [float("inf")]
    buckets: List[List[Tuple[int, int]]] = [[] for _ in range(len(bounds) - 1)]
    index = 0
    for time_ms, is_ln in points:
        while index < len(cuts) and time_ms > cuts[index]:
            index += 1
        buckets[index].append((time_ms, is_ln))

    for position, bucket in enumerate(buckets):
        if not bucket:
            continue
        start = max(bucket[0][0], int(bounds[position]))
        end = max(item[0] for item in bucket)
        notes = len(bucket)
        weighted = sum(weight(is_ln) for _, is_ln in bucket)
        result.segments.append(Segment(start, end, notes, weighted))

    result.cut_source = source
    result.total_notes = len(points)
    result.total_weighted = sum(weight(is_ln) for _, is_ln in points)
    result.sv2 = sv2
    return result


def describe(
    path: Path,
    songs: Optional[int],
    sv2: bool,
    min_break_ms: int,
    is_course: bool = False,
    overrides: Optional[Dict[str, int]] = None,
    default_songs: int = DEFAULT_COURSE_SONGS,
    auto_songs: bool = False,
) -> None:
    beatmap = Beatmap.parse(path)
    breaks = parse_breaks(beatmap)
    effective_songs = songs
    song_source = "cli"
    if effective_songs is None and is_course and not auto_songs:
        effective_songs, song_source = resolve_course_songs(
            path, overrides=overrides, default_songs=default_songs
        )

    result = split_notes(
        beatmap,
        songs=effective_songs,
        sv2=sv2,
        min_break_ms=min_break_ms,
        is_course=is_course,
        auto_songs=auto_songs,
    )

    print(path.name)
    print("  objects      : %d  (LN weighted: %d)" % (result.total_notes, result.total_weighted))
    print("  breaks       : %s" % (breaks if breaks else "none"))
    if effective_songs is not None:
        print("  target songs : %d (%s)" % (effective_songs, song_source))
    elif auto_songs:
        print("  target songs : auto (>= %d ms)" % min_break_ms)
    print("  cut source   : %s" % result.cut_source)
    print("  segments     : %d" % len(result.segments))
    for number, segment in enumerate(result.segments, start=1):
        print("      %d. %5d notes  %6.1f s  [%d .. %d]"
              % (number, segment.notes, segment.duration_s, segment.start_ms, segment.end_ms))
    print("  key_count    : %s" % (result.counts or "0"))
    if sv2:
        print("  sv2 weighted : %s" % (result.weighted_counts or "0"))


def _wanted_patterns(raw_patterns: Optional[Sequence[str]]) -> Optional[Set[str]]:
    if not raw_patterns:
        return {"course"}
    cleaned = {p.strip().lower() for p in raw_patterns if p.strip()}
    if not cleaned or "all" in cleaned:
        return None
    return cleaned


def run_manifest(args, overrides: Dict[str, int]) -> int:
    csv_path: Path = args.csv
    samples_dir: Path = args.samples_dir
    with csv_path.open(encoding="utf-8-sig", newline="") as fp:
        reader = csv.DictReader(fp)
        fields = list(reader.fieldnames or [])
        rows = list(reader)

    wanted = _wanted_patterns(args.pattern)
    targets = rows
    if wanted is not None:
        targets = [r for r in targets if (r.get("pattern") or "").strip().lower() in wanted]
    if args.dir is not None:
        targets = [
            r for r in targets
            if _is_subpath(samples_dir / (r.get("path") or "").strip(), args.dir)
        ]

    changed = 0
    for row in targets:
        rel = (row.get("path") or "").strip()
        file_path = samples_dir / rel
        if not file_path.is_file():
            print("  [skip] missing: %s" % rel)
            continue

        is_course = (row.get("pattern") or "").strip().lower() == "course"
        row_songs = args.songs
        song_source = "cli"
        if row_songs is None and is_course and not args.auto_songs:
            row_songs, song_source = resolve_course_songs(
                rel, overrides=overrides, default_songs=args.default_songs, samples_dir=samples_dir
            )

        beatmap = Beatmap.parse(file_path)
        result = split_notes(
            beatmap,
            songs=row_songs,
            sv2=args.sv2,
            min_break_ms=args.min_break_ms,
            is_course=is_course,
            auto_songs=args.auto_songs,
        )
        computed = result.counts or "0"
        stored = (row.get("key_count") or "").strip()
        same = (computed == stored)
        if not same:
            changed += 1
        if args.verbose or (not same and not args.apply):
            tag = "match" if same else "diff"
            songs_tag = (
                "auto"
                if (is_course and args.auto_songs and args.songs is None)
                else ("%d:%s" % (row_songs, song_source) if row_songs is not None else "single")
            )
            print("  [%s] %s  (songs=%s)" % (tag, rel, songs_tag))
            print("      stored  : %s" % (stored or "(empty)"))
            print("      computed: %s  [%s]" % (computed, result.cut_source))
        if not same and args.apply:
            row["key_count"] = computed

    print()
    if args.apply and changed:
        backup = csv_path.with_suffix(".csv.bak")
        shutil.copy2(csv_path, backup)
        print("backup -> %s" % backup)
        tmp = csv_path.with_suffix(".csv.tmp")
        with tmp.open("w", encoding="utf-8-sig", newline="") as fp:
            writer = csv.DictWriter(fp, fieldnames=fields, lineterminator="\r\n")
            writer.writeheader()
            writer.writerows(rows)
        tmp.replace(csv_path)
        print("rewrote %s (%d row(s) updated, %d inspected)"
              % (csv_path, changed, len(targets)))
    else:
        print("%d row(s) differ from the stored key_count (%d inspected)%s"
              % (changed, len(targets), "" if args.apply else "; dry run"))
    return 0


def run_dir(args, overrides: Dict[str, int]) -> int:
    dir_path: Path = args.dir
    if not dir_path.is_dir():
        print("error: not a directory: %s" % dir_path, file=sys.stderr)
        return 2

    csv_path: Path = args.csv
    samples_dir: Path = args.samples_dir
    csv_index: Dict[Path, Dict[str, str]] = {}
    if csv_path.is_file():
        with csv_path.open(encoding="utf-8-sig", newline="") as fp:
            for row in csv.DictReader(fp):
                rel = (row.get("path") or "").strip()
                if rel:
                    csv_index[(samples_dir / rel).resolve()] = row

    wanted = _wanted_patterns(args.pattern)
    files = sorted(dir_path.rglob("*.osu"))

    inspected = 0
    skipped = 0
    differs = 0
    for file_path in files:
        row = csv_index.get(file_path.resolve())
        if row is not None and wanted is not None:
            pat = (row.get("pattern") or "").strip().lower()
            if pat not in wanted:
                skipped += 1
                continue

        is_course = (
            True
            if row is None or (row.get("pattern") or "").strip().lower() == "course"
            else False
        )
        chart_songs = args.songs
        song_source = "cli"
        if chart_songs is None and is_course and not args.auto_songs:
            chart_songs, song_source = resolve_course_songs(
                file_path, overrides=overrides, default_songs=args.default_songs, samples_dir=samples_dir
            )

        beatmap = Beatmap.parse(file_path)
        result = split_notes(
            beatmap,
            songs=chart_songs,
            sv2=args.sv2,
            min_break_ms=args.min_break_ms,
            is_course=is_course,
            auto_songs=args.auto_songs,
        )
        inspected += 1
        computed = result.counts or "0"
        stored = (row.get("key_count") or "").strip() if row is not None else None
        try:
            disp = str(file_path.resolve().relative_to(dir_path.resolve()))
        except ValueError:
            disp = str(file_path)

        same = stored is not None and computed == stored
        if stored is not None and not same:
            differs += 1

        if args.verbose or row is None or not same:
            songs_tag = (
                "auto"
                if (is_course and args.auto_songs and args.songs is None)
                else ("%d:%s" % (chart_songs, song_source) if chart_songs is not None else "single")
            )
            if stored is None:
                print("  %s  (songs=%s) -> %s [%s]" % (disp, songs_tag, computed, result.cut_source))
            else:
                tag = "match" if same else "diff"
                print("  [%s] %s  (songs=%s)" % (tag, disp, songs_tag))
                print("      stored  : %s" % (stored or "(empty)"))
                print("      computed: %s  [%s]" % (computed, result.cut_source))

    print()
    print("inspected %d file(s) in %s (skipped %d non-target, %d differ from %s)"
          % (inspected, dir_path, skipped, differs, csv_path.name if csv_index else "no CSV"))
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description="Per-song note counts using the osu-split break/gap convention.")
    ap.add_argument("chart", nargs="?", type=Path, help="a single .osu file")
    ap.add_argument("--songs", type=int, default=None,
                    help="pin the song count explicitly for all target charts")
    ap.add_argument("--default-songs", type=int, default=DEFAULT_COURSE_SONGS,
                    help="default song count for course charts when not in override table "
                         "(default %d)" % DEFAULT_COURSE_SONGS)
    ap.add_argument("--song-counts", type=Path, default=DEFAULT_SONG_COUNTS_CSV,
                    help="CSV override table mapping course charts to song counts "
                         "(default %s; pass 'none' to disable)" % DEFAULT_SONG_COUNTS_CSV)
    ap.add_argument("--auto-songs", action="store_true",
                    help="legacy mode: auto-detect course song count from every break >= --min-break-ms")
    ap.add_argument("--sv2", action="store_true",
                    help="count LNs as 2 notes (the community SV2 convention)")
    ap.add_argument("--min-break-ms", type=int, default=DEFAULT_MIN_BREAK_MS,
                    help="minimum break ms used with '--auto-songs' (default %d)"
                         % DEFAULT_MIN_BREAK_MS)
    ap.add_argument("--course", action="store_true",
                    help="treat a single chart as a course (inferred automatically for paths "
                         "inside a 'course/' directory)")
    ap.add_argument("--manifest", action="store_true",
                    help="walk rows in '--csv' (default uuzs_bench.csv)")
    ap.add_argument("--dir", type=Path, default=None,
                    help="scan a folder of .osu files (or with --manifest, filter CSV rows to this folder)")
    ap.add_argument("--csv", type=Path, default=CSV_UUZS,
                    help="manifest CSV path (default %s)" % CSV_UUZS)
    ap.add_argument("--samples-dir", type=Path, default=SAMPLES,
                    help="root directory containing manifest chart paths (default %s)" % SAMPLES)
    ap.add_argument("--pattern", nargs="+", default=["course"],
                    help="restrict --manifest / --dir to these CSV pattern values "
                         "(default: course; pass 'all' to include every pattern)")
    ap.add_argument("--apply", action="store_true",
                    help="with --manifest, write the recomputed key_count back")
    ap.add_argument("--verbose", action="store_true",
                    help="with --manifest or --dir, print rows/files that already match")
    args = ap.parse_args(argv)

    table_arg = args.song_counts
    if table_arg is not None and str(table_arg).lower() == "none":
        overrides: Dict[str, int] = {}
    else:
        overrides = load_song_count_overrides(table_arg)

    if args.manifest:
        return run_manifest(args, overrides)

    if args.dir is not None:
        if args.apply:
            ap.error("--apply requires --manifest")
        return run_dir(args, overrides)

    if args.chart is None:
        ap.error("give a chart path, --dir, or --manifest")
    if not args.chart.is_file():
        print("error: not a file: %s" % args.chart, file=sys.stderr)
        return 2

    describe(
        args.chart,
        args.songs,
        args.sv2,
        args.min_break_ms,
        is_course=args.course or _is_in_course_dir(args.chart),
        overrides=overrides,
        default_songs=args.default_songs,
        auto_songs=args.auto_songs,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
