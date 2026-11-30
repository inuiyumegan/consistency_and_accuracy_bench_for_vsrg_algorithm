#!/usr/bin/env python3
"""Audit the benchmark manifest CSVs for metadata drift and structural defects.

The manifest ('samples/4k/uuzs_bench.csv') is hand-edited -- frequently in a
spreadsheet, sometimes by a different agent -- so its derived columns can drift
away from the files they describe without anything failing. This tool
re-derives every measurable column from the '.osu' files themselves and
reports the differences instead of trusting the CSV.

Checks
------
hard   key_count sum != actual hit-object count
soft   key_count segment list != the list recomputed by fill_uuzs_metadata.py
       (the split only regroups the same total; no score depends on it)

The key_count / bpm / length columns were dropped from the manifests on
2026-11-30: they are display-only metadata that no metric reads, and keeping
three CSVs in sync kept drifting.  Every check below therefore fires only when
the column is actually present, so the tool works on both layouts.
hard   length != rounded playable duration
hard   bpm != value recomputed by scripts/fill_uuzs_metadata.py
hard   path does not resolve to a file on disk
hard   pattern does not match the folder the file lives in
soft   name != the file stem (expected for pack charts, see compact_song_names.py)
soft   course segment list splits into fragments (< --min-segment objects),
       which means the 3000 ms gap heuristic cut inside a song
soft   subPattern outside the known vocabulary (typos such as 'staricase'
       create a phantom sub-pattern that steals weight from the real one
       during family-internal normalisation)
soft   expected <= 0 (negative dan values are conventional but worth seeing)
soft   same song family has an original-speed row and a slower 'x0.N' row
       whose expected is *higher* than the original -- a monotonicity break
       in the rate ladder
soft   a row present in both tables disagrees on a shared derived column

Exit codes: 0 clean, 1 when any *hard* finding remains (--check, for CI).
Soft findings never change the exit code.

Usage
-----
    PYTHONPATH=. python3 selfcheck/tools/audit_bench_csv.py
    PYTHONPATH=. python3 selfcheck/tools/audit_bench_csv.py --check
    PYTHONPATH=. python3 selfcheck/tools/audit_bench_csv.py --json /tmp/audit.json
    PYTHONPATH=. python3 selfcheck/tools/audit_bench_csv.py --only hard
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from cab.parser.osu_parser import Beatmap  # noqa: E402

SAMPLES = ROOT / "samples" / "4k"
#: Maintenance-only manifests live inside the (private) selfcheck submodule so
#: the public repository ships nothing but the benchmark itself.
DATA = ROOT / "selfcheck" / "data"
CSV_UUZS = SAMPLES / "uuzs_bench.csv"
CSV_TODO = DATA / "todo_bench.csv"

# Reuse the canonical derivation instead of re-implementing it -- any future
# change to the BPM heuristic must show up here as drift, not as a stale copy.
_METADATA_MODULE = ROOT / "selfcheck" / "scripts" / "fill_uuzs_metadata.py"

# Sub-pattern vocabulary, per family. Kept in sync with the README taxonomy
# and cab/metrics/accuracy.py::PATTERN_WEIGHTS.
KNOWN_SUBPATTERNS: Dict[str, set] = {
    "jack": {
        "low chordjack", "mid chordjack", "dense chordjack",
        "high chordjack", "anchor chordjack", "Unsigned",
    },
    "speed": {
        "low stream", "mid stream", "high stream", "staircase", "Unsigned",
    },
    "stamina": {
        "light jumpstream", "dense jumpstream",
        "light handstream", "dense handstream", "Unsigned",
    },
    "tech": {"stream tech", "jack tech", "mix tech", "Unsigned"},
    "ln": {"density", "hybrid", "inverse", "release", "speed", "tech", "Unsigned"},
    "course": {"rc course", "ln course", "jack course", "speed course", "tech course", "stamina course"},
    "unsigned": {"Unsigned"},
}

# Sub-patterns that are one keystroke away from a real entry. A typo here is
# silent: the row still scores, but it forms its own bucket inside the family,
# so the family-internal 3:1 normalisation double-counts it.
SUBPATTERN_TYPOS: Dict[str, str] = {
    "staricase": "staircase",
    "staircas": "staircase",
    "chordjack high": "high chordjack",
    "jumpstream dense": "dense jumpstream",
}


@dataclass
class Finding:
    severity: str          # "hard" | "soft"
    check: str
    path: str
    detail: str


@dataclass
class Audit:
    rows: int = 0
    findings: List[Finding] = field(default_factory=list)

    def add(self, severity: str, check: str, path: str, detail: str) -> None:
        self.findings.append(Finding(severity, check, path, detail))

    def hard(self) -> List[Finding]:
        return [f for f in self.findings if f.severity == "hard"]

    def soft(self) -> List[Finding]:
        return [f for f in self.findings if f.severity == "soft"]


def load_metadata_module():
    spec = importlib.util.spec_from_file_location("fill_uuzs_metadata", _METADATA_MODULE)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def read_csv(path: Path) -> List[dict]:
    with path.open(encoding="utf-8-sig", newline="") as fp:
        return list(csv.DictReader(fp))


def _segments(key_count: str) -> List[int]:
    if "-" not in key_count:
        return []
    out = []
    for token in key_count.split("-"):
        token = token.strip()
        if token:
            try:
                out.append(int(token))
            except ValueError:
                return []
    return out


RATE_SUFFIX = re.compile(r"x(\d+(?:\.\d+)?)$")


def check_rows(rows: List[dict], meta, min_segment: int) -> Audit:
    audit = Audit(rows=len(rows))

    for row in rows:
        rel = (row.get("path") or "").strip()
        if not rel:
            continue
        file_path = SAMPLES / rel

        # --- hard: the row must resolve -----------------------------------
        if not file_path.is_file():
            audit.add("hard", "path_missing", rel, "file not found on disk")
            continue

        beatmap = Beatmap.parse(file_path)
        notes = len(beatmap.hit_objects)
        is_course = (row.get("pattern") or "").strip().lower() == "course"

        # --- hard: key_count ----------------------------------------------
        declared_kc = (row.get("key_count") or "").strip()
        if declared_kc:
            segs = _segments(declared_kc)
            total = sum(segs) if segs else None
            if total is None:
                try:
                    total = int(declared_kc)
                except ValueError:
                    total = None
            if total is not None and total != notes:
                audit.add(
                    "hard", "key_count_total", rel,
                    "declared sum %d != %d hit objects" % (total, notes),
                )
            # The *sum* is hard (it is a real object count); the *split* is
            # soft, because a different gap threshold only regroups the same
            # totals and never changes a score.
            recomputed = meta.compute_key_count(
                beatmap, is_course=is_course, chart_path=rel
            )
            if declared_kc != recomputed:
                audit.add(
                    "soft", "key_count_segments", rel,
                    "declared %r != recomputed %r" % (declared_kc, recomputed),
                )
            if is_course:
                fragments = [s for s in (segs or []) if s < min_segment]
                if fragments:
                    audit.add(
                        "soft", "course_fragment", rel,
                        "segments below %d objects: %r (gap heuristic cut "
                        "inside a song)" % (min_segment, fragments),
                    )
            elif len(segs) > 1:
                audit.add(
                    "soft", "non_course_segments", rel,
                    "non-course row carries %d segments: %r"
                    % (len(segs), declared_kc),
                )

        # --- hard: length --------------------------------------------------
        declared_len = (row.get("length") or "").strip()
        if declared_len:
            actual_len = str(int(round(beatmap.duration_seconds)))
            if declared_len != actual_len:
                audit.add(
                    "hard", "length", rel,
                    "declared %s != %s s" % (declared_len, actual_len),
                )

        # --- hard: bpm -----------------------------------------------------
        declared_bpm = (row.get("bpm") or "").strip()
        if declared_bpm:
            recomputed_bpm = meta.compute_dominant_bpm(
                beatmap,
                is_course=is_course,
                pattern=(row.get("pattern") or ""),
                sub_pattern=(row.get("subPattern") or ""),
                chart_path=rel,
            )
            if declared_bpm != recomputed_bpm:
                audit.add(
                    "hard", "bpm", rel,
                    "declared %r != recomputed %r"
                    % (declared_bpm, recomputed_bpm),
                )

        # --- soft: display name vs file stem -------------------------------
        # scripts/compact_song_names.py deliberately rewrites \`name\` into a
        # short label ('v3 Pack 1 SAMPLE[INTRO-1st (Marathon)]' for a 90-char
        # file stem), so a mismatch is expected for pack charts. It is still
        # worth listing because anything that joins on the stem rather than on
        # \`path\` will silently miss those rows.
        declared_name = (row.get("name") or "").strip()
        if declared_name and declared_name != file_path.stem:
            audit.add(
                "soft", "name_compacted", rel,
                "name %r is a compact label for stem %r"
                % (declared_name, file_path.stem),
            )

        # --- hard: pattern must match the folder ---------------------------
        folder = rel.split("/")[0]
        declared_pattern = (row.get("pattern") or "").strip().lower()
        if declared_pattern and folder.lower() != declared_pattern:
            audit.add(
                "hard", "pattern_folder", rel,
                "folder %r != pattern %r" % (folder, declared_pattern),
            )

        # --- soft: sub-pattern vocabulary ----------------------------------
        family = declared_pattern or folder.lower()
        sub = (row.get("subPattern") or "").strip()
        if sub:
            suggestion = SUBPATTERN_TYPOS.get(sub.lower())
            if suggestion:
                audit.add(
                    "soft", "subpattern_typo", rel,
                    "subPattern %r looks like a typo of %r"
                    % (sub, suggestion),
                )
            elif family in KNOWN_SUBPATTERNS and sub not in KNOWN_SUBPATTERNS[family]:
                audit.add(
                    "soft", "subpattern_unknown", rel,
                    "subPattern %r is not in the %r vocabulary" % (sub, family),
                )

        # --- soft: non-positive expectations --------------------------------
        try:
            expected = float((row.get("expected") or "").strip())
        except ValueError:
            expected = None
        if expected is not None and expected <= 0:
            audit.add(
                "soft", "expected_nonpositive", rel,
                "expected = %g" % expected,
            )

    return audit


def bpm_provenance(rows: List[dict]) -> Dict[str, int]:
    """Classify each single-value bpm cell by how it was derived.

    'direct' means the recorded value is an uninherited timing-point BPM copied
    verbatim. 'snapped' means fill_uuzs_metadata.py's snap calibration rebuilt
    an effective BPM from note density, which can land on half or quarter beats
    ('43.75' for a 175 BPM chart) and -- for 'speed' only -- gets halved again.
    Neither is wrong, but the two are not comparable across families, so the
    counts are reported instead of silently mixed in one column.
    """
    counts = {"direct": 0, "snapped": 0, "segmented": 0, "empty": 0}
    for row in rows:
        rel = (row.get("path") or "").strip()
        declared = (row.get("bpm") or "").strip()
        if not declared:
            counts["empty"] += 1
            continue
        if "-" in declared:
            counts["segmented"] += 1
            continue
        try:
            value = float(declared)
        except ValueError:
            counts["empty"] += 1
            continue
        file_path = SAMPLES / rel
        if not file_path.is_file():
            continue
        beatmap = Beatmap.parse(file_path)
        points = [
            round(60000.0 / tp.beat_length, 2)
            for tp in beatmap.timing_points
            if tp.uninherited == 1 and tp.beat_length > 0
        ]
        if any(abs(value - point) < 0.02 for point in points):
            counts["direct"] += 1
        else:
            counts["snapped"] += 1
    return counts


def check_rate_monotonicity(rows: List[dict]) -> List[Finding]:
    """Original speed must never be rated *below* its own slower variants.

    Slowing a chart down can only make it easier, so 'x0.9' ranking above the
    original is physically impossible -- it means either the rate tag or the
    expectation is wrong.
    """
    out: List[Finding] = []
    families: Dict[str, Dict[str, dict]] = defaultdict(dict)
    for row in rows:
        stem = Path((row.get("path") or "").strip()).stem
        match = RATE_SUFFIX.search(stem)
        if match:
            families[stem[: match.start()].strip()]["x" + match.group(1)] = row
        else:
            families[stem]["plain"] = row

    for base, variants in families.items():
        plain = variants.get("plain")
        if plain is None:
            continue
        try:
            plain_expected = float((plain.get("expected") or "").strip())
        except ValueError:
            continue
        for tag, row in variants.items():
            if not tag.startswith("x0."):
                continue
            try:
                variant_expected = float((row.get("expected") or "").strip())
            except ValueError:
                continue
            if variant_expected > plain_expected:
                out.append(Finding(
                    "soft", "rate_monotonicity", (row.get("path") or "").strip(),
                    "%s expected %g > original %g (slowing down cannot add "
                    "difficulty)" % (tag, variant_expected, plain_expected),
                ))
    return out


def check_table_agreement(uuzs: List[dict], todo: List[dict]) -> List[Finding]:
    """Rows present in both tables must agree on the shared derived columns."""
    out: List[Finding] = []
    by_name = {}
    for row in uuzs:
        by_name.setdefault((row.get("name") or "").strip(), row)

    for row in todo:
        name = (row.get("name") or "").strip()
        peer = by_name.get(name)
        if peer is None:
            continue
        # 'length' is deliberately excluded: todo_bench stores a per-song
        # 'mm:ss-mm:ss' breakdown while uuzs_bench stores the rounded total
        # seconds, so the two are never string-equal even when both are right.
        for column in ("key_count", "bpm", "pattern", "subPattern", "expected"):
            mine = (row.get(column) or "").strip()
            theirs = (peer.get(column) or "").strip()
            if mine and theirs and mine != theirs:
                out.append(Finding(
                    "soft", "table_mismatch", (row.get("path") or "").strip(),
                    "%s: todo=%r uuzs=%r" % (column, mine, theirs),
                ))
    return out


def summarise(audit: Audit) -> str:
    hard, soft = audit.hard(), audit.soft()
    lines = [
        "rows audited : %d" % audit.rows,
        "hard findings: %d" % len(hard),
        "soft findings: %d" % len(soft),
    ]
    for label, findings in (("HARD", hard), ("SOFT", soft)):
        if not findings:
            continue
        lines.append("")
        lines.append("--- %s ---" % label)
        grouped: Dict[str, List[Finding]] = defaultdict(list)
        for f in findings:
            grouped[f.check].append(f)
        for check in sorted(grouped):
            items = grouped[check]
            lines.append("  %s (%d)" % (check, len(items)))
            for f in items[:50]:
                lines.append("    %s" % f.path)
                lines.append("      %s" % f.detail)
            if len(items) > 50:
                lines.append("    ... and %d more" % (len(items) - 50))
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Audit benchmark manifest metadata.")
    ap.add_argument("--csv", type=Path, default=CSV_UUZS, help="manifest to audit")
    ap.add_argument("--check", action="store_true",
                    help="exit 1 when hard findings remain")
    ap.add_argument("--json", type=Path, default=None, help="write findings as JSON")
    ap.add_argument("--only", choices=("hard", "soft", "all"), default="all")
    ap.add_argument("--min-segment", type=int, default=50,
                    help="course segments under this many objects are flagged")
    ap.add_argument("--no-cross", action="store_true",
                    help="skip the uuzs/todo cross-table comparison")
    args = ap.parse_args(argv)

    rows = read_csv(args.csv)
    meta = load_metadata_module()
    audit = check_rows(rows, meta, args.min_segment)

    if not args.no_cross and CSV_TODO.exists():
        audit.findings.extend(check_table_agreement(rows, read_csv(CSV_TODO)))
    audit.findings.extend(check_rate_monotonicity(rows))

    if args.only != "all":
        audit.findings = [f for f in audit.findings if f.severity == args.only]

    print(summarise(audit))

    provenance = bpm_provenance(rows)
    print("")
    print("bpm provenance: %d direct (a real timing-point BPM), "
          "%d snap-calibrated, %d per-segment, %d empty"
          % (provenance["direct"], provenance["snapped"],
             provenance["segmented"], provenance["empty"]))
    print("  note: snap-calibrated values are density equivalents; 'speed' rows "
          "also get halved when the snap is >= 1.5, so bpm is not comparable "
          "across families.")

    if args.json:
        args.json.write_text(json.dumps(
            [{"severity": f.severity, "check": f.check,
              "path": f.path, "detail": f.detail} for f in audit.findings],
            ensure_ascii=False, indent=1,
        ), encoding="utf-8")
        print("\njson -> %s" % args.json)

    if args.check and audit.hard():
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
