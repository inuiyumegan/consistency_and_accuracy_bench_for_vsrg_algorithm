"""Guards for selfcheck/tools/note_count_split.py and selfcheck/course_song_counts.csv.

The tool reimplements the osu-split break/gap convention used by the osu!mania
community (uzxn/osu-split, via LeoBlackMT/nonebot-plugin-osumania-toolkit),
refined for CAB-VA courses:

* course charts default to 4 songs instead of guessing count from every break;
* exceptions (e.g. 3-song jack courses such as Cyclone / Joker / Stellar Extra)
  live in selfcheck/course_song_counts.csv and can be pinned with --songs;
* when more breaks exist than cuts, breaks matching a red TimingPoint reset beat
  longer mid-song breathers;
* single (non-course) charts stay one segment unless --songs is passed.
"""

import csv
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

SELFCHECK = Path(__file__).resolve().parent.parent
REPO_ROOT = SELFCHECK.parent
TOOLS = SELFCHECK / "tools"
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(REPO_ROOT))

from cab.parser.osu_parser import Beatmap, HitObject, TimingPoint  # noqa: E402

import note_count_split as ncs  # noqa: E402


def _beatmap(times, breaks=(), ln_at=(), red_tps=(), key_count=4):
    """Build a minimal Beatmap in memory."""
    beatmap = Beatmap()
    beatmap.difficulty["CircleSize"] = str(key_count)
    beatmap.hit_objects = [
        HitObject(
            x=64 + (index % key_count) * 128,
            y=192,
            time=time_ms,
            type=128 if time_ms in ln_at else 1,
            hit_sound=0,
            end_time=time_ms + 500 if time_ms in ln_at else time_ms,
            key_count=key_count,
        )
        for index, time_ms in enumerate(times)
    ]
    beatmap.events = ["//Break Periods"] + ["2,%d,%d" % (s, e) for s, e in breaks]
    beatmap.timing_points = [
        TimingPoint(
            time=float(t),
            beat_length=500.0,
            meter=4,
            sample_set=1,
            sample_index=0,
            volume=100,
            uninherited=True,
            effects=0,
        )
        for t in red_tps
    ]
    return beatmap


class TestBreakParsing(unittest.TestCase):
    def test_numeric_and_keyword_breaks_both_parse(self):
        beatmap = Beatmap()
        beatmap.events = [
            "//Break Periods",
            "2,1000,2000",
            "Break,3000,4500",
            "0,0,\"bg.jpg\",0,0",
            "2,5000,4000",     # end before start -> ignored
            "2,6000,9999",
        ]
        self.assertEqual(
            ncs.parse_breaks(beatmap),
            [(1000, 2000), (3000, 4500), (6000, 9999)],
        )

    def test_comment_lines_are_ignored(self):
        beatmap = Beatmap()
        beatmap.events = ["//2,1000,2000"]
        self.assertEqual(ncs.parse_breaks(beatmap), [])


class TestCourseSplitting(unittest.TestCase):
    def test_course_defaults_to_four_songs(self):
        # 4 songs separated by 3 breaks: 2, 3, 4, 5 notes.
        times = [
            0, 100,
            10000, 10100, 10200,
            20000, 20100, 20200, 20300,
            30000, 30100, 30200, 30300, 30400,
        ]
        beatmap = _beatmap(
            times,
            breaks=[(500, 9000), (10500, 19000), (20500, 29000)],
        )
        result = ncs.split_notes(beatmap, is_course=True)
        self.assertEqual(result.cut_source, "breaks")
        self.assertEqual(result.counts, "2-3-4-5")

    def test_explicit_songs_three_picks_two_breaks(self):
        times = [
            0, 100, 200, 300, 400,
            10000, 10100, 10200, 10300,
            20000, 20100, 20200, 20300, 20400, 20500,
        ]
        beatmap = _beatmap(times, breaks=[(500, 9000), (10400, 19900)])
        result = ncs.split_notes(beatmap, songs=3, is_course=True)
        self.assertEqual(result.cut_source, "breaks")
        self.assertEqual(result.counts, "5-4-6")

    def test_auto_songs_keeps_legacy_threshold_behavior(self):
        # The 1200 ms break is ignored in --auto-songs mode (< 2000 ms).
        times = [0, 100, 200, 5000, 5100, 5200]
        beatmap = _beatmap(times, breaks=[(250, 1450)])
        result = ncs.split_notes(beatmap, is_course=True, auto_songs=True)
        self.assertEqual(result.counts, "6")

    def test_excess_breaks_prefers_red_tp_over_longer_mid_song_breather(self):
        # Songs: 2 notes, 2 notes, 4 notes (with 8s mid-song break), 2 notes.
        # Inter-song break #2 is only 6s, shorter than the 8s mid-song break,
        # but break #2 has a red TimingPoint reset right at song 3's start.
        times = [
            100, 200,
            10000, 10100,
            18000, 18100,
            28000, 28100,
            38000, 38100,
        ]
        breaks = [
            (1000, 9000),   # 8000ms (song 1->2, TP at 10000)
            (11000, 17000), # 6000ms (song 2->3, TP at 18000)
            (19000, 27000), # 8000ms (mid-song break inside song 3, NO red TP)
            (29000, 37000), # 8000ms (song 3->4, TP at 38000)
        ]
        beatmap = _beatmap(times, breaks=breaks, red_tps=[100, 10000, 18000, 38000])
        result = ncs.split_notes(beatmap, songs=4, is_course=True)
        self.assertEqual(result.cut_source, "breaks")
        self.assertEqual(result.counts, "2-2-4-2")


class TestSongCountOverrides(unittest.TestCase):
    def test_loads_and_resolves_relative_path_and_basename(self):
        with tempfile.TemporaryDirectory() as tmp:
            table = Path(tmp) / "counts.csv"
            table.write_text(
                "chart,songs,category,note\n"
                "course/Test Pack [Psi].osu,3,joker,\n"
                "Named Only [Boss].osu,5,custom,\n",
                encoding="utf-8",
            )
            overrides = ncs.load_song_count_overrides(table)
            self.assertEqual(
                ncs.resolve_course_songs("course/Test Pack [Psi].osu", overrides),
                (3, "table"),
            )
            self.assertEqual(
                ncs.resolve_course_songs(Path("/some/dir/Named Only [Boss].osu"), overrides),
                (5, "table"),
            )
            self.assertEqual(
                ncs.resolve_course_songs("course/Regular [4th].osu", overrides),
                (4, "default"),
            )

    def test_real_override_table_parses_cleanly(self):
        overrides = ncs.load_song_count_overrides(ncs.DEFAULT_SONG_COUNTS_CSV)
        self.assertGreater(len(overrides), 0)
        self.assertEqual(
            ncs.resolve_course_songs(
                "Various Artist - Cyclone of Jack Ver.3 ([Crz]Rachel) [Gemini Dan [96% Clear (Marathon)]].osu",
                overrides,
            ),
            (3, "table"),
        )


class TestSingleChartIsNotSplit(unittest.TestCase):
    def test_internal_break_keeps_one_segment(self):
        """A single chart's breaks are breathers, not song seams."""
        times = [0, 100, 200, 5000, 5100, 5200]
        beatmap = _beatmap(times, breaks=[(250, 4950)])
        result = ncs.split_notes(beatmap, is_course=False)
        self.assertEqual(result.cut_source, "none")
        self.assertEqual(len(result.segments), 1)
        self.assertEqual(result.counts, "6")

    def test_single_chart_total_equals_object_count(self):
        times = list(range(0, 1000, 50))
        beatmap = _beatmap(times, breaks=[(200, 600)])
        result = ncs.split_notes(beatmap, is_course=False)
        self.assertEqual(result.total_notes, len(times))
        self.assertEqual(result.counts, str(len(times)))


class TestSv2Weighting(unittest.TestCase):
    def test_ln_counts_as_two_only_with_sv2(self):
        times = [0, 100, 200, 300]
        beatmap = _beatmap(times, ln_at={100, 200})
        plain = ncs.split_notes(beatmap, is_course=False, sv2=False)
        weighted = ncs.split_notes(beatmap, is_course=False, sv2=True)
        self.assertEqual(plain.counts, "4")
        self.assertEqual(weighted.counts, "6")   # 2 RC + 2 LN(2)
        self.assertEqual(weighted.weighted_counts, "6")


class TestSegmentInvariants(unittest.TestCase):
    def test_segments_never_exceed_the_note_total(self):
        times = list(range(0, 4000, 25))
        beatmap = _beatmap(times, breaks=[(500, 1500), (2000, 3000)])
        result = ncs.split_notes(beatmap, songs=3, is_course=True)
        self.assertEqual(
            sum(segment.notes for segment in result.segments),
            len(times),
            "the per-song counts must add back up to the object total",
        )

    def test_empty_beatmap_is_handled(self):
        result = ncs.split_notes(Beatmap(), is_course=True)
        self.assertEqual(result.segments, [])
        self.assertEqual(result.counts, "")


class TestDirScanning(unittest.TestCase):
    def test_dir_scan_skips_non_course_rows_from_csv(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            course_dir = root / "course"
            tech_dir = root / "tech"
            course_dir.mkdir()
            tech_dir.mkdir()

            def write_osu(target: Path, times, breaks):
                lines = [
                    "osu file format v14",
                    "[General]",
                    "Mode: 3",
                    "[Difficulty]",
                    "CircleSize: 4",
                    "[Events]",
                ]
                lines.extend(f"2,{s},{e}" for s, e in breaks)
                lines.append("[TimingPoints]")
                lines.append("0,500,4,1,0,100,1,0")
                lines.append("[HitObjects]")
                for idx, t in enumerate(times):
                    x = 64 + (idx % 4) * 128
                    lines.append(f"{x},192,{t},1,0,0:0:0:0:")
                target.write_text("\n".join(lines) + "\n", encoding="utf-8")

            c_path = course_dir / "pack.osu"
            t_path = tech_dir / "single.osu"
            write_osu(c_path, [0, 100, 10000, 10100, 20000, 20100, 30000, 30100],
                      [(500, 9000), (10500, 19000), (20500, 29000)])
            write_osu(t_path, [0, 100, 200], [])

            csv_path = root / "bench.csv"
            with csv_path.open("w", encoding="utf-8", newline="") as fp:
                w = csv.writer(fp)
                w.writerow(["path", "pattern", "key_count"])
                w.writerow(["course/pack.osu", "course", "2-2-2-2"])
                w.writerow(["tech/single.osu", "tech", "3"])

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = ncs.main([
                    "--dir", str(root),
                    "--csv", str(csv_path),
                    "--samples-dir", str(root),
                    "--song-counts", "none",
                ])
            self.assertEqual(rc, 0)
            out = buf.getvalue()
            self.assertIn("inspected 1 file(s)", out)
            self.assertIn("skipped 1 non-target", out)
            self.assertIn("0 differ", out)


class TestRealDataset(unittest.TestCase):
    """End-to-end checks against real courses, when samples/4k exists."""

    def _split_real(self, rel: str):
        path = REPO_ROOT / "samples" / "4k" / rel
        if not path.is_file():
            self.skipTest("requires samples/4k dataset")
        overrides = ncs.load_song_count_overrides(ncs.DEFAULT_SONG_COUNTS_CSV)
        songs, _ = ncs.resolve_course_songs(rel, overrides)
        return ncs.split_notes(Beatmap.parse(path), songs=songs, is_course=True)

    def test_reform_4th_splits_cleanly(self):
        result = self._split_real(
            "course/Various Artists - Dan ~ REFORM ~ 1st Pack (Thaumiel) [~ 4th ~ (Marathon)].osu"
        )
        self.assertEqual(result.cut_source, "breaks")
        self.assertEqual(result.counts, "980-1499-1283-2071")

    def test_reform_v3_sample_6th_ignores_longer_mid_song_break(self):
        result = self._split_real(
            "course/Various Artists - Dan ~ REFORM ~ v3 SAMPLE Pack 2 (DDMythical) [6th (Marathon)].osu"
        )
        self.assertEqual(result.cut_source, "breaks")
        self.assertEqual(result.counts, "1196-1477-1811-2166")

    def test_reform_final_eta_ignores_longer_mid_song_break(self):
        result = self._split_real(
            "course/Various Artists - Dan ~ REFORM ~ FINAL ([GB]Thaumiel) [~ FINAL - ETA ~ ( Marathon )].osu"
        )
        self.assertEqual(result.cut_source, "breaks")
        self.assertEqual(result.counts, "3889-3860-3863-3837")

    def test_cyclone_jack_course_uses_three_songs_override(self):
        result = self._split_real(
            "course/Various Artist - Cyclone of Jack Ver.3 ([Crz]Rachel) [Gemini Dan [96% Clear (Marathon)]].osu"
        )
        self.assertEqual(result.cut_source, "breaks")
        self.assertEqual(result.counts, "4067-2728-5127")


if __name__ == "__main__":
    unittest.main()


class TestStrayNoteAndPartialBreaks(unittest.TestCase):
    def test_breaks_around_stray_note_are_not_seams(self):
        times = [0, 100, 200, 5500, 10000, 10100, 20000, 20100, 30000, 30100]
        beatmap = _beatmap(times, breaks=[(500, 5000), (5600, 9500)])
        result = ncs.split_notes(beatmap, songs=3, is_course=True)
        # both breaks dropped -> two widest gaps (10100->20000, 20100->30000)
        self.assertEqual(result.cut_source, "gaps")
        self.assertEqual(result.counts, "6-2-2")

    def test_too_few_breaks_keep_breaks_and_fill_with_gaps(self):
        times = [0, 100, 10000, 10100, 10200, 18000, 18100, 25000, 25100]
        beatmap = _beatmap(times, breaks=[(2000, 9000)])
        result = ncs.split_notes(beatmap, songs=3, is_course=True)
        self.assertEqual(result.counts, "2-3-4")
