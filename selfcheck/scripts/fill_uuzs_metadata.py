#!/usr/bin/env python3
"""Fill `key_count`, `bpm`, and `length` columns in `samples/4k/uuzs_bench.csv`.

- `key_count`: for `course` charts, splits `[HitObjects]` via
  `note_count_split` (default 4 songs, exceptions from
  `selfcheck/course_song_counts.csv`, break priority by red TimingPoint then
  duration, falling back to widest note-start gaps); for single charts, records
  total hit-object count.
- `bpm`: snap-calibrated equivalent BPM per chart (or per course segment).
  - `jack course`: every segment uses `jack` rules.
  - `ln course`: every segment uses `ln` rules.
  - `rc course`: standard 4-song courses follow `[jack, tech, speed, stamina]`,
    so slot 3 (`idx == 2`) applies the `speed` `/2` rule (except non-standard
    packs such as Shoegazer).
- `length`: rounded playable span in seconds (`Beatmap.duration_seconds`).

By default only fills empty cells so manual overrides are preserved; pass
`--overwrite` to recompute all rows (or add `--courses-only` to refresh only
`pattern == course` rows).
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, List, Optional

from cab.parser.osu_parser import Beatmap

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from selfcheck.tools import note_count_split as ncs  # noqa: E402

DEFAULT_SAMPLES = REPO_ROOT / "samples" / "4k"
DEFAULT_CSV = DEFAULT_SAMPLES / "uuzs_bench.csv"

_SONG_COUNT_OVERRIDES: Optional[dict[str, int]] = None


def _get_song_count_overrides() -> dict[str, int]:
    global _SONG_COUNT_OVERRIDES
    if _SONG_COUNT_OVERRIDES is None:
        _SONG_COUNT_OVERRIDES = ncs.load_song_count_overrides(
            ncs.DEFAULT_SONG_COUNTS_CSV
        )
    return _SONG_COUNT_OVERRIDES


def split_course_segments(
    bm: Beatmap,
    gap_ms: int = 3000,
    songs: Optional[int] = None,
    chart_path: str = "",
) -> list[tuple[int, int, int]]:
    """Return list of (count, t_start, t_end) per song segment in a course."""
    target_songs = songs
    if target_songs is None:
        target_songs, _ = ncs.resolve_course_songs(
            chart_path or "",
            overrides=_get_song_count_overrides(),
            default_songs=ncs.DEFAULT_COURSE_SONGS,
        )
    res = ncs.split_notes(
        bm,
        songs=target_songs,
        min_break_ms=gap_ms,
        is_course=True,
    )
    return [(seg.notes, seg.start_ms, seg.end_ms) for seg in res.segments]


def compute_key_count(
    bm: Beatmap,
    is_course: bool,
    gap_ms: int = 3000,
    chart_path: str = "",
    songs: Optional[int] = None,
) -> str:
    if not is_course:
        return str(len(bm.hit_objects))
    segs = split_course_segments(bm, gap_ms=gap_ms, songs=songs, chart_path=chart_path)
    return "-".join(str(cnt) for cnt, _, _ in segs)


def _dominant_bpm_in_span(bm: Beatmap, t_min: int, t_max: int) -> str:
    red_pts = [tp for tp in bm.timing_points if tp.uninherited == 1 and tp.beat_length > 0]
    if not red_pts:
        return ""
    red_pts.sort(key=lambda tp: tp.time)
    # Find the active red timing point at t_min
    active_idx = 0
    for i, tp in enumerate(red_pts):
        if tp.time <= t_min:
            active_idx = i
        else:
            break
    dur_by_bpm: dict[float, float] = defaultdict(float)
    for i in range(active_idx, len(red_pts)):
        tp = red_pts[i]
        if tp.time >= t_max and i > active_idx:
            break
        start = max(float(t_min), tp.time)
        next_t = red_pts[i + 1].time if i + 1 < len(red_pts) else float(t_max)
        end = min(float(t_max), next_t)
        dur = max(0.0, end - start)
        bpm_val = round(60000.0 / tp.beat_length, 2)
        dur_by_bpm[bpm_val] += dur
    if not dur_by_bpm or max(dur_by_bpm.values()) <= 0:
        bpm = 60000.0 / red_pts[active_idx].beat_length
    else:
        bpm = max(dur_by_bpm.items(), key=lambda kv: kv[1])[0]
    bpm_r = round(bpm, 2)
    return str(int(bpm_r)) if abs(bpm_r - round(bpm_r)) < 1e-6 else f"{bpm_r:g}"


_SNAP_RATIOS = (0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 4.0)
# Stream-oriented families whose snap-derived BPM is halved (see below).
_HALVED_PATTERNS = ("speed", "tech")


def _effective_bpm_in_span(bm: Beatmap, pat: str, t_min: int, t_max: int) -> str:
    """Compute snap-calibrated effective BPM in [t_min, t_max]."""
    from collections import Counter

    objs = sorted(bm.hit_objects, key=lambda o: o.time)
    times = sorted(set(o.time for o in objs if t_min <= o.time <= t_max))
    red_pts = sorted(
        (tp for tp in bm.timing_points if tp.uninherited == 1 and tp.beat_length > 0),
        key=lambda tp: tp.time,
    )
    if not red_pts or len(times) < 2:
        return _dominant_bpm_in_span(bm, t_min, t_max)

    ri = 0
    # Group the raw inter-row gaps by the snap ratio they land on.  The ratio
    # only has to be right to the nearest 1/8 step; the BPM itself is then
    # measured from the gaps we actually saw, which is what lets a course
    # whose songs were re-timed onto one shared red line still report a
    # different BPM per song.
    gaps_by_r: Dict[float, List[float]] = {}
    fast_counts: Counter[float] = Counter()
    all_counts: Counter[float] = Counter()
    for i in range(len(times) - 1):
        t1, t2 = times[i], times[i + 1]
        dt = t2 - t1
        if dt < 12 or dt > 600:
            continue
        while ri + 1 < len(red_pts) and red_pts[ri + 1].time <= t1:
            ri += 1
        bl = red_pts[ri].beat_length
        best_r = None
        best_err = 1e9
        for r in _SNAP_RATIOS:
            exp_dt = (bl / 4.0) / r
            err = abs(dt - exp_dt)
            if err <= max(2.0, exp_dt * 0.05) and err < best_err:
                best_err = err
                best_r = r
        if best_r is not None:
            gaps_by_r.setdefault(best_r, []).append(dt)
            all_counts[best_r] += 1
            if best_r >= 1.0:
                fast_counts[best_r] += 1
    if not all_counts:
        return _dominant_bpm_in_span(bm, t_min, t_max)
    fast_total = sum(fast_counts.values())
    all_total = sum(all_counts.values())
    if fast_total > 0 and (all_total - fast_total) / all_total < 0.65:
        chosen_r = fast_counts.most_common(1)[0][0]
    else:
        chosen_r = all_counts.most_common(1)[0][0]
    # exp_dt = (bl / 4) / r  and  bpm = 60000 / bl   =>   bpm = 15000 / (r * dt)
    median_dt = sorted(gaps_by_r[chosen_r])[len(gaps_by_r[chosen_r]) // 2]
    eff_14 = round(15000.0 / (chosen_r * median_dt), 2)
    # No halving step here any more.  The old formula multiplied the red
    # line's BPM by the snap ratio (rb * r) and then halved the stream
    # families to undo the 1/4-stream inflation.  Measuring from the gaps
    # instead, bpm = 15000 / (r * dt), already divides the ratio out, so
    # every ratio returns the song's own tempo and a second halving would
    # report half of it.  'pat' stays in the signature because callers pass
    # it and future per-family tuning may need it again.
    out = eff_14
    return str(int(round(out))) if abs(out - round(out)) < 1e-4 else f"{out:g}"


_SLOT_OVERRIDES: Optional[dict[str, list[str]]] = None


def _load_slot_overrides() -> dict[str, list[str]]:
    """chart path -> positional slot pattern list (see course_slot_patterns.csv)."""
    global _SLOT_OVERRIDES
    if _SLOT_OVERRIDES is not None:
        return _SLOT_OVERRIDES
    table = Path(__file__).resolve().parent.parent / "course_slot_patterns.csv"
    out: dict[str, list[str]] = {}
    if table.is_file():
        with table.open(encoding="utf-8-sig", newline="") as fp:
            for row in csv.DictReader(fp):
                raw = (row.get("chart") or "").strip()
                if not raw or raw.startswith("#"):
                    continue
                slots = [
                    s.strip().lower()
                    for s in (row.get("slot_patterns") or "").replace(",", "-").split("-")
                    if s.strip()
                ]
                if slots:
                    out[raw.replace("\\", "/")] = slots
    _SLOT_OVERRIDES = out
    return out


def _course_slot_pattern(
    sub_pattern: str,
    seg_index: int,
    num_segments: int,
    chart_path: str = "",
) -> str:
    sp = (sub_pattern or "").strip().lower()
    # An explicit per-chart order wins over every heuristic below: packs
    # differ (haku dan runs jack->stamina->speed->tech, Malody Regular v2 has
    # no per-slot type at all), so the order cannot be inferred from the
    # sub-pattern alone.
    overrides = _load_slot_overrides()
    if overrides:
        key = (chart_path or "").strip().replace("\\", "/")
        slots = overrides.get(key)
        if slots and 0 <= seg_index < len(slots):
            return slots[seg_index]
    if sp == "jack course":
        return "jack"
    if sp == "ln course":
        return "ln"
    if sp == "speed course":
        return "speed"
    if sp == "tech course":
        return "tech"
    if sp == "stamina course":
        return "stamina"
    if sp == "rc course" and num_segments == 4 and seg_index == 2:
        if "shoegazer" not in (chart_path or "").lower():
            return "speed"
    return "course"


def _dominant_of(values: List[str]) -> str:
    """Most common reading; ties broken toward the earliest, then numerically."""
    counted = Counter(values)
    if not counted:
        return ""
    best = max(counted.values())
    tied = [v for v, n in counted.items() if n == best]
    if len(tied) == 1:
        return tied[0]
    return min(tied, key=lambda v: (values.index(v), float(v)))


def compute_dominant_bpm(
    bm: Beatmap,
    is_course: bool = False,
    gap_ms: int = 3000,
    pattern: str = "",
    sub_pattern: str = "",
    chart_path: str = "",
    songs: Optional[int] = None,
) -> str:
    pat = (pattern or "").strip().lower()
    if is_course:
        segs = split_course_segments(
            bm, gap_ms=gap_ms, songs=songs, chart_path=chart_path
        )
        if len(segs) > 1:
            per_seg = [
                _effective_bpm_in_span(
                    bm,
                    _course_slot_pattern(sub_pattern, si, len(segs), chart_path),
                    s,
                    e,
                )
                for si, (_, s, e) in enumerate(segs)
            ]
            # Each song keeps its own reading: the four songs of a course
            # routinely sit at different BPMs, and flattening them to one
            # modal value destroys that information.  The list is positional
            # and must stay aligned with the key_count segments.
            return "-".join(per_seg)
    t_min = min(o.time for o in bm.hit_objects)
    t_max = max(max(o.time, o.end_time) for o in bm.hit_objects)
    return _effective_bpm_in_span(bm, pat, t_min, t_max)


def fill_metadata(
    csv_path: Path = DEFAULT_CSV,
    samples_dir: Path = DEFAULT_SAMPLES,
    overwrite: bool = False,
    gap_ms: int = 3000,
    courses_only: bool = False,
) -> tuple[int, int]:
    with csv_path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fields = list(reader.fieldnames or [])
        rows = list(reader)

    for col in ("key_count", "bpm", "length"):
        if col not in fields:
            fields.append(col)

    updated = 0
    for r in rows:
        is_course = (r.get("pattern") or "").strip().lower() == "course"
        if courses_only and not is_course:
            continue
        need_kc = overwrite or not (r.get("key_count") or "").strip()
        need_bpm = overwrite or not (r.get("bpm") or "").strip()
        need_len = overwrite or not (r.get("length") or "").strip()
        if not (need_kc or need_bpm or need_len):
            continue
        rel = (r.get("path") or "").strip()
        chart_file = samples_dir / rel
        if not chart_file.is_file():
            continue
        bm = Beatmap.parse(chart_file)
        sub_pat = r.get("subPattern") or ""
        old_row = (r.get("key_count"), r.get("bpm"), r.get("length"))
        if need_kc:
            r["key_count"] = compute_key_count(
                bm, is_course=is_course, gap_ms=gap_ms, chart_path=rel
            )
        if need_bpm:
            r["bpm"] = compute_dominant_bpm(
                bm,
                is_course=is_course,
                gap_ms=gap_ms,
                pattern=r.get("pattern") or "",
                sub_pattern=sub_pat,
                chart_path=rel,
            )
        if need_len and not courses_only:
            r["length"] = str(int(round(bm.duration_seconds)))
        elif need_len and courses_only and not (r.get("length") or "").strip():
            r["length"] = str(int(round(bm.duration_seconds)))
        if (r.get("key_count"), r.get("bpm"), r.get("length")) != old_row:
            updated += 1

    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(
            f, fieldnames=fields, extrasaction="ignore", lineterminator="\r\n"
        )
        w.writeheader()
        w.writerows(rows)

    return len(rows), updated


def main() -> None:
    ap = argparse.ArgumentParser(description="Fill key_count, bpm, length in uuzs_bench.csv.")
    ap.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    ap.add_argument("--samples-dir", type=Path, default=DEFAULT_SAMPLES)
    ap.add_argument("--overwrite", action="store_true", help="Overwrite existing non-empty values.")
    ap.add_argument("--courses-only", action="store_true", help="Only update pattern=course rows.")
    ap.add_argument("--gap-ms", type=int, default=3000, help="Legacy gap threshold (used with --auto-songs).")
    args = ap.parse_args()
    total, updated = fill_metadata(
        csv_path=args.csv,
        samples_dir=args.samples_dir,
        overwrite=args.overwrite,
        gap_ms=args.gap_ms,
        courses_only=args.courses_only,
    )
    print(f"Processed {total} rows, updated {updated} rows -> {args.csv}")


if __name__ == "__main__":
    main()
