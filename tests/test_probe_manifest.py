"""Tests for pinned probe manifests (AIN, CT, AJ, ASLN dataset stability)."""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import pytest

from cab.adapter.cli import CliAdapter
from cab.parser.bench_loader import (
    BenchmarkDataset,
    discover_probe_manifest,
    resolve_sample_relpath,
)
from cab.report.json_export import export_to_json
from cab.runner.config import BenchConfig
from cab.runner.suite import BenchmarkSuite

SAMPLES_DIR = Path("samples/4k")
CSV_PATH = SAMPLES_DIR / "uuzs_bench.csv"
MANIFEST_PATH = SAMPLES_DIR / "probe_manifest.json"


def _make_osu(title: str, *, ln: bool = False, notes: int = 12, gap_ms: int = 220) -> str:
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
        x = xs[idx % 4]
        if ln:
            lines.append(f"{x},192,{t},128,0,{t + 140}:0:0:0:0:")
        else:
            lines.append(f"{x},192,{t},1,0,0:0:0:0:")
    return "\n".join(lines) + "\n"


def _write_calc_script(path: Path) -> None:
    path.write_text(
        """import sys
p = sys.argv[1]
times = []
holds = 0
in_ho = False
for line in open(p, encoding="utf-8", errors="replace"):
    s = line.strip()
    if s == "[HitObjects]":
        in_ho = True
        continue
    if in_ho and s:
        if s.startswith("["):
            break
        parts = s.split(",")
        times.append(int(float(parts[2])))
        if int(parts[3]) & 128:
            holds += 1
span_s = max(0.5, (max(times) - min(times)) / 1000.0) if len(times) >= 2 else 1.0
print(f"{(len(times) + 0.3 * holds) / span_s:.6f}")
""",
        encoding="utf-8",
    )


@pytest.mark.skipif(not CSV_PATH.exists(), reason="requires samples/4k benchmark dataset")
def test_repo_probe_manifest_matches_uuzs_bench_only():
    import math
    from collections import Counter

    manifest = discover_probe_manifest(CSV_PATH)
    assert manifest is not None
    assert manifest.path == MANIFEST_PATH.resolve()
    assert len(manifest.perturbation_paths) == 204
    assert len(manifest.ho_probe_paths) == 9
    assert len(manifest.duration_probe_paths) == 9

    # Sibling CSV in samples/4k/ must not pick up uuzs_bench.csv's manifest.
    assert discover_probe_manifest(SAMPLES_DIR / "signicials_bench.csv") is None

    ds = BenchmarkDataset.load_from_csv(CSV_PATH)
    root = SAMPLES_DIR.resolve()
    by_rel = {resolve_sample_relpath(s, root): s for s in ds.samples}

    for p in manifest.perturbation_paths:
        assert p in by_rel, p
        s = by_rel[p]
        assert not s.is_course and not s.is_ln

    pert_set = set(manifest.perturbation_paths)
    # Every Rice chart below ND 0 must be preserved inside the pinned pool.
    neg_rice = {
        resolve_sample_relpath(s, root)
        for s in ds.samples
        if not s.is_course and not s.is_ln and s.expected < 0
    }
    assert neg_rice <= pert_set

    # Positive 1-ND bins remain capped uniformly (no [13, 15.5] clustering spike).
    # Note: one chart in the frozen manifest was recalibrated from 10.x to 9.x
    # (bin 10: 12 -> 11, bin 9: 12 -> 13), so allow 13 without regenerating the
    # frozen probe pool.
    pos_bins = Counter(
        int(math.floor(by_rel[p].expected))
        for p in manifest.perturbation_paths
        if by_rel[p].expected >= 0
    )
    assert max(pos_bins.values()) <= 13

    for p in manifest.duration_probe_paths:
        assert p in by_rel, p
        assert p in pert_set, p
        s = by_rel[p]
        assert not s.is_course and not s.is_ln
    assert any(by_rel[p].expected < 10.5 for p in manifest.duration_probe_paths)
    assert any(10.5 <= by_rel[p].expected <= 15.5 for p in manifest.duration_probe_paths)

    for p in manifest.ho_probe_paths:
        assert p in by_rel, p
        assert by_rel[p].is_ln
    assert any(by_rel[p].expected < 10.5 for p in manifest.ho_probe_paths)
    assert any(10.5 <= by_rel[p].expected <= 15.5 for p in manifest.ho_probe_paths)
    assert any(by_rel[p].expected > 15.5 for p in manifest.ho_probe_paths)

    # All three sub-tiers are represented inside the pinned pool.
    assert any(by_rel[p].expected < 10.5 for p in manifest.perturbation_paths)
    assert any(10.5 <= by_rel[p].expected <= 15.5 for p in manifest.perturbation_paths)
    assert any(by_rel[p].expected > 15.5 for p in manifest.perturbation_paths)


def test_standard_mode_pins_probes_when_bench_csv_grows(tmp_path: Path):
    samples = tmp_path / "samples"
    for folder in ("jack", "speed", "ln"):
        (samples / folder).mkdir(parents=True)

    initial_rows = [
        ("jack/r0.osu", "r0", "jack", "chordjack", "5.0", False),
        ("jack/r1.osu", "r1", "jack", "chordjack", "8.0", False),
        ("speed/r2.osu", "r2", "speed", "stream", "11.0", False),
        ("speed/r3.osu", "r3", "speed", "stream", "14.0", False),
        ("ln/ln0.osu", "ln0", "ln", "release", "6.0", True),
        ("ln/ln1.osu", "ln1", "ln", "release", "10.0", True),
    ]
    for rel, name, _, _, _, is_ln in initial_rows:
        (samples / rel).write_text(_make_osu(name, ln=is_ln), encoding="utf-8")

    csv_path = samples / "bench.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as fp:
        w = csv.writer(fp)
        w.writerow(["path", "name", "pattern", "subPattern", "expected"])
        for rel, name, pat, sub, exp, _ in initial_rows:
            w.writerow([rel, name, pat, sub, exp])

    manifest_path = samples / "probe_manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "version": 1,
                "source_csv": "bench.csv",
                "perturbation_paths": ["jack/r1.osu", "speed/r2.osu"],
                "ho_probe_paths": ["ln/ln1.osu"],
                "duration_probe_paths": ["speed/r2.osu"],
            }
        ),
        encoding="utf-8",
    )

    calc_script = tmp_path / "calc.py"
    _write_calc_script(calc_script)
    adapter = CliAdapter(
        name="Synthetic",
        cmd_template=f"{sys.executable} {calc_script} {{input}}",
        scale_type="non-nd",
    )

    cfg = BenchConfig.create(
        "standard",
        csv_path=str(csv_path),
        workers=1,
        tier_mode="all",
        speed_probe=False,
        adaptive_rate=False,
        rate_step=0.25,
    )
    res1 = BenchmarkSuite(adapter=adapter, config=cfg).run_all(verbose=False)
    assert len(res1.samples) == 6
    assert set(res1.rate_curves.keys()) == {"r1", "r2"}
    assert set(res1.jitter_ledger.keys()) == {"r1", "r2"}
    assert set(res1.sln_ledger.keys()) == {"r1", "r2"}
    assert res1.short_ln.duration_evaluated_maps == 1
    assert res1.probe_manifest_path == str(manifest_path.resolve())

    # Append new Rice and low-ND LN charts to bench.csv; pinned probes stay fixed.
    extra_rows = [
        ("jack/r_new0.osu", "r_new0", "jack", "chordjack", "4.0", False),
        ("speed/r_new1.osu", "r_new1", "speed", "stream", "12.0", False),
        ("ln/ln_new0.osu", "ln_new0", "ln", "release", "1.0", True),
    ]
    with csv_path.open("a", encoding="utf-8", newline="") as fp:
        w = csv.writer(fp)
        for rel, name, pat, sub, exp, is_ln in extra_rows:
            (samples / rel).write_text(_make_osu(name, ln=is_ln), encoding="utf-8")
            w.writerow([rel, name, pat, sub, exp])

    res2 = BenchmarkSuite(adapter=adapter, config=cfg).run_all(verbose=False)
    assert len(res2.samples) == 9  # ACC sees the newly added songs
    assert list(res2.rate_curves.keys()) == ["r1", "r2"]
    assert set(res2.jitter_ledger.keys()) == {"r1", "r2"}
    assert set(res2.sln_ledger.keys()) == {"r1", "r2"}
    assert res2.short_ln.duration_evaluated_maps == 1
    assert res2.short_ln.ho_delta_pct == pytest.approx(res1.short_ln.ho_delta_pct, abs=1e-6)
    assert res2.jitter.score == pytest.approx(res1.jitter.score, abs=1e-6)
    assert res2.short_ln.score == pytest.approx(res1.short_ln.score, abs=1e-6)

    out_json = tmp_path / "out.json"
    export_to_json(res2, out_json)
    payload = json.loads(out_json.read_text(encoding="utf-8"))
    assert payload["dataset_filters"]["probe_manifest"] == str(manifest_path.resolve())

    # Opting out via use_probe_manifest=False dynamically includes all 6 Rice maps.
    cfg_unpinned = BenchConfig.create(
        "standard",
        csv_path=str(csv_path),
        workers=1,
        tier_mode="all",
        speed_probe=False,
        adaptive_rate=False,
        rate_step=0.25,
        use_probe_manifest=False,
    )
    res_unpinned = BenchmarkSuite(adapter=adapter, config=cfg_unpinned).run_all(verbose=False)
    assert len(res_unpinned.rate_curves) == 6
    assert res_unpinned.probe_manifest_path is None

    # Filtered runs bypass the full-dataset pin cleanly.
    cfg_filtered = BenchConfig.create(
        "standard",
        csv_path=str(csv_path),
        patterns=["jack"],
        workers=1,
        tier_mode="all",
        speed_probe=False,
        adaptive_rate=False,
        rate_step=0.25,
    )
    res_filtered = BenchmarkSuite(adapter=adapter, config=cfg_filtered).run_all(verbose=False)
    assert set(res_filtered.rate_curves.keys()) == {"r0", "r1", "r_new0"}
    assert res_filtered.probe_manifest_path is None


def test_missing_manifest_chart_fails_fast(tmp_path: Path):
    samples = tmp_path / "samples"
    (samples / "jack").mkdir(parents=True)
    (samples / "jack/r0.osu").write_text(_make_osu("r0"), encoding="utf-8")
    csv_path = samples / "bench.csv"
    csv_path.write_text(
        "path,name,pattern,subPattern,expected\njack/r0.osu,r0,jack,chordjack,5.0\n",
        encoding="utf-8",
    )
    (samples / "probe_manifest.json").write_text(
        json.dumps(
            {
                "version": 1,
                "source_csv": "bench.csv",
                "perturbation_paths": ["jack/r0.osu", "jack/missing.osu"],
                "ho_probe_paths": [],
                "duration_probe_paths": [],
            }
        ),
        encoding="utf-8",
    )
    cfg = BenchConfig.create("standard", csv_path=str(csv_path), workers=1)
    suite = BenchmarkSuite(
        adapter=CliAdapter(name="Stub", cmd_template="echo 1.0", scale_type="non-nd"),
        config=cfg,
    )
    with pytest.raises(RuntimeError, match="absent from dataset"):
        suite._resolve_active_probe_manifest()
