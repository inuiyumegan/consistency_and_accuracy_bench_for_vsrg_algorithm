"""Tests for tier-bounded dynamic rate scaling (Scheme 1)."""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import pytest

from cab.adapter.cli import CliAdapter
from cab.cli import build_parser
from cab.report.json_export import export_to_json
from cab.report.markdown import generate_markdown_report
from cab.runner import suite as suite_mod
from cab.runner.config import (
    TIER_ALL,
    TIER_GREEK,
    TIER_INHUMAN,
    TIER_NUMBER,
    BenchConfig,
    filter_dynamic_rate_curves,
    resolve_tier_rate_policy,
)
from cab.runner.suite import BenchmarkSuite


def _make_osu(title: str, notes: int = 12, gap_ms: int = 220) -> str:
    lines = [
        "osu file format v14",
        "",
        "[General]",
        "Mode: 3",
        "",
        "[Metadata]",
        f"Title:{title}",
        "",
        "[Difficulty]",
        "CircleSize:4",
        "OverallDifficulty:8",
        "",
        "[TimingPoints]",
        "0,500,4,2,0,100,1,0",
        "",
        "[HitObjects]",
    ]
    xs = (64, 192, 320, 448)
    for idx in range(notes):
        t = 1000 + idx * gap_ms
        lines.append(f"{xs[idx % 4]},192,{t},1,0,0:0:0:0:")
    return "\n".join(lines) + "\n"


def _write_tiered_calc(path: Path) -> None:
    """Stub calculator that increases cleanly until exceeding Scheme-1 rate caps.

    - ``grk_map`` stays monotonic up to 1.50x (row gap ~ 146ms), then inverts
      sharply above 1.50x (rate > 1.55).
    - ``inh_map`` stays monotonic through 1.25x, then inverts past 1.30x.
    - ``num_map`` stays monotonic through 2.00x.
    """
    path.write_text(
        """import sys
from pathlib import Path

p = Path(sys.argv[1])
times = []
holds = 0
title = ""
in_ho = False
for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
    s = line.strip()
    if s.startswith("Title:"):
        title = s.split(":", 1)[1].strip()
    elif s == "[HitObjects]":
        in_ho = True
    elif in_ho and s:
        if s.startswith("["):
            break
        parts = s.split(",")
        times.append(int(float(parts[2])))
        if int(parts[3]) & 128:
            holds += 1

span_s = max(0.2, (max(times) - min(times)) / 1000.0) if len(times) >= 2 else 1.0
rate = (2.42 / span_s)  # base span for 12 notes @ 220ms = 2.42s
val = 10.0 * rate + 0.05 * holds
if "grk" in title and rate > 1.55:
    val *= 0.65
elif "inh" in title and rate > 1.30:
    val *= 0.60
print(f"{val:.6f}")
""",
        encoding="utf-8",
    )


def test_resolve_tier_rate_policy_boundaries():
    num = resolve_tier_rate_policy(10.4)
    grk_lo = resolve_tier_rate_policy(10.5)
    grk_hi = resolve_tier_rate_policy(15.5)
    inh = resolve_tier_rate_policy(15.6)
    unbounded = resolve_tier_rate_policy(17.0, tier_rate_bounds=False)

    assert (num.tier_id, num.rate_max, num.evaluate_dynamic_rates) == (TIER_NUMBER, 2.0, True)
    assert (grk_lo.tier_id, grk_lo.rate_max, grk_lo.evaluate_dynamic_rates) == (TIER_GREEK, 1.5, True)
    assert (grk_hi.tier_id, grk_hi.rate_max, grk_hi.evaluate_dynamic_rates) == (TIER_GREEK, 1.5, True)
    assert (inh.tier_id, inh.rate_max, inh.evaluate_dynamic_rates) == (TIER_INHUMAN, 1.25, False)
    assert (unbounded.tier_id, unbounded.rate_max, unbounded.evaluate_dynamic_rates) == (TIER_ALL, 2.0, True)


def test_filter_dynamic_rate_curves_excludes_inhuman_and_caps_greek():
    curves = {
        "n": [(0.9, 4.0), (1.0, 5.0), (1.5, 7.5), (2.0, 10.0)],
        "g": [(0.9, 10.0), (1.0, 11.0), (1.5, 16.0), (1.8, 12.0), (2.0, 11.0)],
        "i": [(0.9, 15.0), (1.0, 16.0), (1.25, 19.0), (1.6, 12.0)],
    }
    expected = {"n": 8.0, "g": 13.0, "i": 17.0}

    filtered = filter_dynamic_rate_curves(curves, expected, tier_rate_bounds=True)
    assert set(filtered) == {"n", "g"}
    assert filtered["n"][-1][0] == pytest.approx(2.0)
    assert filtered["g"][-1][0] == pytest.approx(1.5)

    unfiltered = filter_dynamic_rate_curves(curves, expected, tier_rate_bounds=False)
    assert set(unfiltered) == {"n", "g", "i"}
    assert unfiltered["g"][-1][0] == pytest.approx(2.0)


@pytest.mark.parametrize("adaptive", [True, False])
def test_suite_applies_tiered_rate_caps_and_excludes_inhuman_from_ain_ct(
    tmp_path: Path, adaptive: bool
):
    samples = tmp_path / "samples"
    (samples / "jack").mkdir(parents=True)
    rows = [
        ("jack/num_map.osu", "num_map", "jack", "chordjack", "8.0"),
        ("jack/grk_map.osu", "grk_map", "jack", "chordjack", "13.0"),
        ("jack/inh_map.osu", "inh_map", "jack", "chordjack", "17.0"),
    ]
    csv_path = samples / "bench.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as fp:
        w = csv.writer(fp)
        w.writerow(["path", "name", "pattern", "subPattern", "expected"])
        for rel, name, pat, sub, exp in rows:
            (samples / rel).write_text(_make_osu(name), encoding="utf-8")
            w.writerow([rel, name, pat, sub, exp])

    calc_script = tmp_path / "calc.py"
    _write_tiered_calc(calc_script)
    adapter = CliAdapter(
        name="TierStub",
        cmd_template=f"{sys.executable} {calc_script} {{input}}",
        scale_type="non-nd",
    )

    cfg = BenchConfig.create(
        "standard",
        csv_path=str(csv_path),
        workers=1,
        tier_mode="all",
        speed_probe=False,
        adaptive_rate=adaptive,
        rate_step=0.1,
    )
    res = BenchmarkSuite(adapter=adapter, config=cfg).run_all(verbose=False)

    assert max(r for r, _ in res.rate_curves["num_map"]) == pytest.approx(2.0)
    assert max(r for r, _ in res.rate_curves["grk_map"]) == pytest.approx(1.5)
    assert max(r for r, _ in res.rate_curves["inh_map"]) == pytest.approx(1.25)

    # Inhuman is excluded from AIN/CT, and Greek capped at 1.5x avoids the 1.6..2.0 inversion.
    assert res.inversion.total_maps_evaluated == 2
    assert res.continuity.evaluated_maps == 2
    assert res.score.s_inversion == 100.0
    assert res.score.s_continuity == 100.0

    # r* for AJ and ASLN still resolves for all three tiers including Inhuman.
    assert set(res.rstar_jitter) == {"num_map", "grk_map", "inh_map"}
    assert set(res.rstar_sln) == {"num_map", "grk_map", "inh_map"}

    # Opting out via tier_rate_bounds=False restores full 2.0x sweep and exposes the >1.5x drops.
    cfg_unbounded = BenchConfig.create(
        "standard",
        csv_path=str(csv_path),
        workers=1,
        tier_mode="all",
        speed_probe=False,
        adaptive_rate=adaptive,
        rate_step=0.1,
        tier_rate_bounds=False,
    )
    res_unbounded = BenchmarkSuite(adapter=adapter, config=cfg_unbounded).run_all(verbose=False)
    assert max(r for r, _ in res_unbounded.rate_curves["grk_map"]) == pytest.approx(2.0)
    assert max(r for r, _ in res_unbounded.rate_curves["inh_map"]) == pytest.approx(2.0)
    assert res_unbounded.inversion.total_maps_evaluated == 3
    assert res_unbounded.score.s_inversion < 100.0


def test_suite_all_inhuman_slice_marks_ain_ct_na_cleanly(tmp_path: Path):
    samples = tmp_path / "samples"
    (samples / "jack").mkdir(parents=True)
    (samples / "jack/inh_only.osu").write_text(_make_osu("inh_only"), encoding="utf-8")
    csv_path = samples / "bench.csv"
    csv_path.write_text(
        "path,name,pattern,subPattern,expected\njack/inh_only.osu,inh_only,jack,chordjack,17.0\n",
        encoding="utf-8",
    )
    calc_script = tmp_path / "calc.py"
    _write_tiered_calc(calc_script)
    adapter = CliAdapter(
        name="InhumanOnlyStub",
        cmd_template=f"{sys.executable} {calc_script} {{input}}",
        scale_type="non-nd",
    )
    cfg = BenchConfig.create(
        "standard",
        csv_path=str(csv_path),
        workers=1,
        tier_mode="all",
        speed_probe=False,
    )
    res = BenchmarkSuite(adapter=adapter, config=cfg).run_all(verbose=False)
    assert res.inversion.total_maps_evaluated == 0
    assert res.continuity.evaluated_maps == 0
    assert res.score.s_inversion is None
    assert res.score.s_continuity is None

    md_path = tmp_path / "report.md"
    generate_markdown_report(res, md_path, lang="zh")
    md_text = md_path.read_text(encoding="utf-8")
    assert "动态倍速豁免域" in md_text

    json_path = tmp_path / "out.json"
    export_to_json(res, json_path)
    assert '"tier_rate_bounds": true' in json_path.read_text(encoding="utf-8")


def test_resolve_rstar_high_ladder_steps_through_intermediate_rungs(monkeypatch):
    probed_rungs = []

    def fake_batch(args):
        name, rates, _content, *_rest = args
        out = []
        for r in rates:
            probed_rungs.append((name, float(r)))
            out.append((name, float(r), 10.0 * float(r)))
        return out

    monkeypatch.setattr(suite_mod, "run_calc_rate_batch", fake_batch)

    class _Fake:
        _resolve_rstar = suite_mod.BenchmarkSuite._resolve_rstar

        def _map(self, pool, fn, tasks, chunksize=1):
            return [fn(t) for t in tasks]

    curves = {
        "inh": [(0.9, 9.0), (1.0, 10.0), (1.25, 12.5)],
        "num": [(0.9, 9.0), (1.0, 10.0), (2.0, 20.0)],
    }
    got = _Fake()._resolve_rstar(
        None,
        curves,
        {"inh": 13.5, "num": 25.0},
        {"inh": "c1", "num": "c2"},
        label="test",
    )
    assert got["inh"] == pytest.approx(1.35)
    assert got["num"] == pytest.approx(2.5)
    assert ("inh", 1.5) in probed_rungs
    assert ("inh", 3.0) not in probed_rungs
    assert ("num", 1.5) not in probed_rungs
    assert ("num", 3.0) in probed_rungs


def test_cli_parses_no_tier_rate_bounds():
    parser = build_parser()
    default_args = parser.parse_args(["run", "-a", "arily"])
    assert default_args.no_tier_rate_bounds is False

    unbounded_args = parser.parse_args(["run", "-a", "arily", "--no-tier-rate-bounds"])
    assert unbounded_args.no_tier_rate_bounds is True
