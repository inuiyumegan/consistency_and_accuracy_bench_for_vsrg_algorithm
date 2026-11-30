#!/usr/bin/env python3
"""Compare the local dataset against an external benchmark repository.

Third-party benchmarks publish their samples as a single archive plus a label
CSV (LeoBlackMT/VSRG-DanEstimation-Benchmark ships 'samples/samples.7z' and
'samples/data.csv'). Filenames differ between repositories for the same chart
-- a '(signicial dan)' suffix here, a 'x1.35' rate tag there -- so matching on
the file name alone produces false "missing" rows in both directions.

This tool therefore matches on **note content**, not on names: the fingerprint
is the sha1 of the '[HitObjects]' block (first six fields per object) salted
with 'Mode' and 'CircleSize'. Metadata, filename and OD are all excluded, so
the same chart copied at a different rate still differs (timestamps scale) but
the same chart renamed, re-OD'd or re-zipped matches exactly.

Every external chart lands in exactly one bucket:

    A  already in the local manifest (samples/4k/uuzs_bench.csv)
    B  present on disk but not listed in the manifest
    C  not present locally at all

Bucket C is then split again by normalised base name, so 'Karma x1.2' and
'Karma x1.45' count as one candidate song rather than two.

Usage
-----
    PYTHONPATH=. python3 selfcheck/tools/compare_external_bench.py \
        --external /tmp/vsrg-bench-probe/out \
        --labels   /tmp/vsrg-bench-probe/data.csv

    # only the batch inside an expected band, excluding one pack family
    PYTHONPATH=. python3 selfcheck/tools/compare_external_bench.py \
        --external /tmp/vsrg-bench-probe/out \
        --labels   /tmp/vsrg-bench-probe/data.csv \
        --expected-band 13.5 14.5 --exclude-name 'follow speed'

    # write the candidate list for review
    PYTHONPATH=. python3 selfcheck/tools/compare_external_bench.py ... \
        --csv /tmp/candidates.csv
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

SAMPLES = ROOT / "samples" / "4k"
CSV_UUZS = SAMPLES / "uuzs_bench.csv"

#: Strip a trailing rate tag ('Karma x1.2'), an optional trailing '(mapper)',
#: and any bracket group, then reduce to lowercase alphanumerics. Two spellings
#: of the same song collapse to one key; two genuinely different songs do not.
_RATE_TAIL = re.compile(r"\s*[xX]?\s*(\d+\.\d+)\s*(?:\[[^\]]*\])?\s*$")
_BRACKETS = re.compile(r"[\[（(][^\]）)]*[\]）)]")
_NON_ALNUM = re.compile(r"[^0-9a-zA-Z\u4e00-\u9fff]+")


def fingerprint(path: Path) -> Optional[str]:
    """Content hash of the playable note stream, independent of metadata."""
    objects: List[str] = []
    mode = ""
    circle_size = ""
    section = ""
    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return None

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped[1:-1]
            continue
        if section == "HitObjects":
            fields = stripped.split(",")
            if len(fields) >= 5:
                objects.append(",".join(fields[:6]))
        elif section == "General":
            if stripped.startswith("Mode:"):
                mode = stripped.split(":", 1)[1].strip()
        elif section == "Difficulty":
            if stripped.startswith("CircleSize:"):
                circle_size = stripped.split(":", 1)[1].strip()

    if not objects:
        return None
    digest = hashlib.sha1()
    digest.update(("%s|%s|" % (mode, circle_size)).encode())
    digest.update("\n".join(objects).encode())
    return digest.hexdigest()


def base_name(stem: str) -> str:
    """Normalised song identity: rate tag, brackets and punctuation removed."""
    text = stem.strip()
    previous = None
    while previous != text:
        previous = text
        text = _RATE_TAIL.sub("", text).strip()
    text = _BRACKETS.sub(" ", text)
    return _NON_ALNUM.sub("", text).lower()


@dataclass
class ExternalChart:
    rel: str
    name: str
    pattern: str
    sub_pattern: str
    expected: Optional[float]
    bid: str


def load_labels(path: Optional[Path]) -> Dict[str, ExternalChart]:
    """Map 'name' -> label row. The upstream CSV keys on the file stem."""
    if path is None or not path.is_file():
        return {}
    out: Dict[str, ExternalChart] = {}
    with path.open(encoding="utf-8-sig", newline="") as fp:
        for row in csv.DictReader(fp):
            name = (row.get("name") or "").strip()
            if not name:
                continue
            try:
                expected = float((row.get("expected") or "").strip())
            except ValueError:
                expected = None
            out[name] = ExternalChart(
                rel="",
                name=name,
                pattern=(row.get("pattern") or "").strip(),
                sub_pattern=(row.get("subPattern") or row.get("subpattern") or "").strip(),
                expected=expected,
                bid=(row.get("bid") or "").strip(),
            )
    return out


def read_manifest() -> List[dict]:
    with CSV_UUZS.open(encoding="utf-8-sig", newline="") as fp:
        return list(csv.DictReader(fp))


def compare(external_dir: Path, labels: Dict[str, ExternalChart]) -> Dict[str, List[Tuple[str, ExternalChart]]]:
    manifest = read_manifest()
    listed = {(row.get("path") or "").strip() for row in manifest}

    local: Dict[str, List[str]] = defaultdict(list)
    for path in SAMPLES.rglob("*.osu"):
        rel = path.relative_to(SAMPLES).as_posix()
        digest = fingerprint(path)
        if digest:
            local[digest].append(rel)

    buckets: Dict[str, List[Tuple[str, ExternalChart]]] = {"A": [], "B": [], "C": []}
    for path in sorted(external_dir.rglob("*.osu")):
        digest = fingerprint(path)
        if digest is None:
            continue
        rel = path.relative_to(external_dir).as_posix()
        label = labels.get(path.stem) or ExternalChart(
            rel=rel, name=path.stem, pattern="", sub_pattern="",
            expected=None, bid="",
        )

        peers = local.get(digest)
        if peers is None:
            buckets["C"].append((rel, label))
        elif all(peer in listed for peer in peers):
            buckets["A"].append((rel, label))
        else:
            buckets["B"].append((rel, label))
    return buckets


def report(buckets, external_dir: Path, labels: Dict[str, ExternalChart]) -> None:
    total = sum(len(v) for v in buckets.values())
    print("external charts : %d  (%s)" % (total, external_dir))
    print("labels loaded   : %d" % len(labels))
    print()
    print("A  already in manifest        : %d" % len(buckets["A"]))
    print("B  on disk, not in manifest   : %d" % len(buckets["B"]))
    print("C  absent from local dataset  : %d" % len(buckets["C"]))
    print()

    if buckets["B"]:
        print("--- B: listed on disk but missing from the manifest ---")
        for rel, label in buckets["B"][:30]:
            print("    %s" % rel)
        if len(buckets["B"]) > 30:
            print("    ... and %d more" % (len(buckets["B"]) - 30))
        print()

    if not buckets["C"]:
        return

    grouped: Dict[str, List] = defaultdict(list)
    for rel, label in buckets["C"]:
        grouped[base_name(Path(rel).stem)].append((rel, label))

    multi = {k: v for k, v in grouped.items() if len(v) > 1}
    print("--- C: candidates not present locally ---")
    print("    files %d -> %d distinct songs (%d of them carry several rates)"
          % (len(buckets["C"]), len(grouped), len(multi)))
    print()
    by_family = Counter(label.pattern or "?" for _, label in buckets["C"])
    print("    by pattern : %s" % dict(sorted(by_family.items(), key=lambda kv: -kv[1])))
    by_sub = Counter((label.pattern or "?", label.sub_pattern or "?")
                     for _, label in buckets["C"])
    print("    by subPattern (top 15):")
    for (family, sub), count in by_sub.most_common(15):
        print("        %-8s %-22s %d" % (family, sub, count))

    banded = [label.expected for _, label in buckets["C"] if label.expected is not None]
    if banded:
        banded.sort()
        print("    expected   : n=%d min=%g median=%g max=%g"
              % (len(banded), banded[0], banded[len(banded) // 2], banded[-1]))
    with_bid = sum(1 for _, label in buckets["C"] if label.bid)
    print("    with a beatmap id (directly fetchable): %d / %d"
          % (with_bid, len(buckets["C"])))


def write_csv(path: Path, rows: List[Tuple[str, ExternalChart]]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as fp:
        writer = csv.DictWriter(
            fp,
            fieldnames=["file", "name", "pattern", "subPattern", "expected", "bid"],
            lineterminator="\n",
        )
        writer.writeheader()
        for rel, label in rows:
            writer.writerow({
                "file": rel,
                "name": label.name,
                "pattern": label.pattern,
                "subPattern": label.sub_pattern,
                "expected": "" if label.expected is None else "%g" % label.expected,
                "bid": label.bid,
            })
    print("\ncsv -> %s (%d rows)" % (path, len(rows)))


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Compare local dataset with an external benchmark.")
    ap.add_argument("--external", type=Path, required=True,
                    help="directory holding the external .osu files")
    ap.add_argument("--labels", type=Path, default=None,
                    help="external label CSV (name/pattern/subPattern/expected/bid)")
    ap.add_argument("--expected-band", nargs=2, type=float, metavar=("LO", "HI"),
                    default=None, help="keep only bucket-C rows inside this expected range")
    ap.add_argument("--exclude-name", action="append", default=[],
                    help="drop bucket-C rows whose name contains this text (repeatable)")
    ap.add_argument("--csv", type=Path, default=None,
                    help="write the surviving bucket-C rows as a CSV")
    ap.add_argument("--bucket", choices=("A", "B", "C", "all"), default="all",
                    help="which bucket to report and export (default all)")
    args = ap.parse_args(argv)

    if not args.external.is_dir():
        print("error: --external is not a directory: %s" % args.external, file=sys.stderr)
        return 2

    labels = load_labels(args.labels)
    buckets = compare(args.external, labels)
    report(buckets, args.external, labels)

    candidates = list(buckets["C"])
    if args.expected_band:
        lo, hi = args.expected_band
        candidates = [
            (rel, label) for rel, label in candidates
            if label.expected is not None and lo <= label.expected <= hi
        ]
    for needle in args.exclude_name:
        lowered = needle.lower()
        candidates = [
            (rel, label) for rel, label in candidates
            if lowered not in label.name.lower() and lowered not in rel.lower()
        ]

    if args.expected_band or args.exclude_name:
        print("\n--- filtered bucket C: %d rows ---" % len(candidates))
        by_family = Counter(label.pattern or "?" for _, label in candidates)
        print("    by pattern : %s" % dict(sorted(by_family.items(), key=lambda kv: -kv[1])))
        grouped: Dict[str, List] = defaultdict(list)
        for rel, label in candidates:
            grouped[base_name(Path(rel).stem)].append((rel, label))
        print("    distinct songs: %d" % len(grouped))

    if args.csv:
        write_csv(args.csv, candidates)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
