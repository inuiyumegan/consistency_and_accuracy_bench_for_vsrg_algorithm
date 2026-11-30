#!/usr/bin/env python3
"""Ingest newly added benchmark charts: normalize OD and sync hardcoded counts.

When new charts are appended to `samples/4k/uuzs_bench.csv`, two follow-up
steps must happen, and both are easy to forget:

  1. **OD normalization** — every referenced chart's `OverallDifficulty` must be
     rewritten to the tier value keyed on its `expected` (nd) column. Charts
     extracted straight from `.osz` archives carry whatever OD the original
     author used, which would mislead algorithms that read the OD field
     (Star-Rating-Rebirth's hit-leniency term, the Sunny-family estimators, …).

  2. **Hardcoded count sync** — documentation and comments embed the dataset
     size and per-tier sample counts. When the dataset grows, those numbers go
     stale silently (they are prose, not code, so nothing fails loudly).

This script does both in one pass. The dataset is the single source of truth:
every number it writes is recomputed from `uuzs_bench.csv` at run time.

Scope of the count sync (deliberately narrow — see CHANGELOG-ish notes below):

  - `CAB_VA_USAGE_GUIDE.md`      tier table  (total + 3 tier counts)
  - `CAB_VA_USAGE_GUIDE_EN.md`   tier table  (total + 3 tier counts)
  - `cab/runner/config.py`       `# Full N maps` comment
  - `selfcheck/scripts/run_all_standard_benchmarks.sh`   `全量 N 张` comment

NOT touched, on purpose:

  - README.md / README_EN.md scoreboard — its "787 beatmaps" is a *historical
    evaluation scope* (the scores were produced over 787 charts), not a
    statement about the current dataset. Rewriting it would misrepresent the
    published scores. It carries its own note explaining the scope instead.

Usage:
  python3 scripts/ingest_new_charts.py            # dry run (report only)
  python3 scripts/ingest_new_charts.py --apply    # write files
  python3 scripts/ingest_new_charts.py --check    # exit 1 if anything is stale (for CI)

The OD step reuses `normalize_sample_od.py`'s logic but fixes its manifest
handling: that script rewrites the manifest in-place, which drops rollback
records for charts normalized in earlier batches. Here the manifest is merged
(old rows preserved, new rows appended).
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter
from pathlib import Path

SELFCHECK = Path(__file__).resolve().parent.parent
ROOT = SELFCHECK.parent
SAMPLES = ROOT / "samples/4k"
DATA = ROOT / "selfcheck" / "data"
CSVF = SAMPLES / "uuzs_bench.csv"
MANIFEST = DATA / "od_manifest_before_normalization.csv"

OD_RE = re.compile(rb"(?m)^OverallDifficulty:\s*([0-9.]+)")

# Tier definitions must mirror cab/runner/config.py's tier table.
TIERS = [
    ("number", -2.5, 10.5, True, False),
    ("greek", 10.5, 15.5, True, True),
    ("inhuman", 15.5, None, False, None),
]


# ---------------------------------------------------------------------------
# Dataset-derived truth
# ---------------------------------------------------------------------------
def load_rows():
    """Return the CSV rows as dicts (the dataset's own manifest)."""
    return list(csv.DictReader(CSVF.open("r", encoding="utf-8-sig", newline="")))


def target_od(is_ln_chart: bool, nd: float) -> float:
    """Tiered target OD for a chart. Mirrors normalize_sample_od.py.

    The LN ladder is chosen by LN *content* (folder, pattern or sub-pattern),
    not by folder alone: the LN dan courses live under course/ but must still
    follow the 8.0 / 8.5 ladder.
    """
    if is_ln_chart:
        return 8.0 if nd <= 13.5 else 8.5
    if nd <= 0.5:
        return 7.0
    if nd <= 3.5:
        return 7.5
    if nd <= 6.5:
        return 8.0
    if nd <= 10.5:
        return 8.5
    if nd <= 16.5:
        return 9.0
    return 9.2


def fmt(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else str(v)


def tier_counts(rows) -> dict:
    counts = {}
    for name, lo, hi, lo_incl, hi_incl in TIERS:
        n = 0
        for r in rows:
            nd = float(r["expected"])
            if lo is not None:
                if lo_incl and nd < lo:
                    continue
                if not lo_incl and nd <= lo:
                    continue
            if hi is not None:
                if hi_incl and nd > hi:
                    continue
                if not hi_incl and nd >= hi:
                    continue
            n += 1
        counts[name] = n
    return counts


# ---------------------------------------------------------------------------
# Step 1 — OD normalization
# ---------------------------------------------------------------------------
def read_od(path: Path):
    data = path.read_bytes()
    m = OD_RE.search(data)
    return data, m, (m.group(1).decode() if m else None)


def plan_od(rows):
    """Return (changes, problems); changes = [(rel, folder, nd, old, new)]."""
    changes, problems = [], []
    for r in rows:
        rel = (r.get("path") or "").strip()
        if not rel:
            continue
        f = SAMPLES / rel
        if not f.exists():
            problems.append(f"missing file: {rel}")
            continue
        nd = float(r["expected"])
        folder = rel.split("/")[0]
        is_ln_chart = (
            folder == "ln"
            or (r.get("pattern") or "").strip().lower() == "ln"
            or (r.get("subPattern") or "").strip().lower().startswith("ln")
        )
        want = fmt(target_od(is_ln_chart, nd))
        _, m, old = read_od(f)
        if m is None:
            problems.append(f"no OD line: {rel}")
            continue
        if old != want:
            changes.append((rel, folder, nd, old, want))
    return changes, problems


def apply_od(changes) -> int:
    written = 0
    for rel, _folder, _nd, old, want in changes:
        f = SAMPLES / rel
        data, m, _ = read_od(f)
        new_data = data[: m.start(1)] + want.encode() + data[m.end(1):]
        f.write_bytes(new_data)
        # Integrity: everything except the OD token must be byte-identical.
        if OD_RE.sub(b"OD:#", new_data) != OD_RE.sub(b"OD:#", data):
            raise RuntimeError(f"integrity check failed: {rel}")
        written += 1
    return written


def merge_manifest(changes) -> tuple[int, int]:
    """Merge new rollback rows into the manifest, preserving earlier records.

    Returns (previous_row_count, final_row_count).
    """
    existing = {}
    if MANIFEST.exists():
        for row in csv.DictReader(MANIFEST.open("r", encoding="utf-8", newline="")):
            existing[row["path"]] = row
    prev = len(existing)
    for rel, folder, nd, old, want in changes:
        existing[rel] = {
            "path": rel,
            "folder": folder,
            "nd": fmt(float(nd)) if float(nd).is_integer() else str(nd),
            "old_od": old,
            "new_od": want,
        }
    rows = sorted(existing.values(), key=lambda r: (r["folder"], r["path"]))
    with MANIFEST.open("w", encoding="utf-8", newline="") as fp:
        w = csv.DictWriter(
            fp, fieldnames=["path", "folder", "nd", "old_od", "new_od"], lineterminator="\n"
        )
        w.writeheader()
        w.writerows(rows)
    return prev, len(rows)


# ---------------------------------------------------------------------------
# Step 2 — hardcoded count sync
# ---------------------------------------------------------------------------
def _sub_table_row(text: str, tier: str, old: str, new: str, path: str, issues):
    """Replace the sample-size cell of a tier table row.

    Rows look like:  | **`all`** | **全域段 (All Range)** | $\\ge -2.5$ | 776 首 | ...
    We anchor on the tier token and rewrite the first bare integer that follows
    the difficulty-range column, keeping the trailing unit (首 / maps).
    """
    pat = re.compile(
        r"(?P<pre>\|\s*\*\*`" + re.escape(tier) + r"`\*\*[^|]*\|[^|]*\|[^|]*\|\s*)"
        r"(?P<num>\d+)(?P<post>\s*(?:首|maps))"
    )
    m = pat.search(text)
    if not m:
        issues.append(f"{path}: could not locate sample-size cell for tier '{tier}'")
        return text, False
    if m.group("num") == new:
        return text, False
    fixed = text[: m.start("num")] + new + text[m.end("num"):]
    return fixed, True


def plan_count_sync(rows) -> tuple[list, list]:
    """Return (edits, issues); edits = [(path, new_text, note)]."""
    total = str(len(rows))
    tcounts = tier_counts(rows)
    edits, issues = [], []

    for rel in ("CAB_VA_USAGE_GUIDE.md", "CAB_VA_USAGE_GUIDE_EN.md"):
        p = ROOT / rel
        if not p.exists():
            issues.append(f"{rel}: file not found")
            continue
        text = orig = p.read_text(encoding="utf-8")
        unit_note = "首" if rel.endswith("_GUIDE.md") else "maps"

        # Rows to sync: (tier token, new value). Use a sentinel-free mapping by
        # rewriting the whole table block row by row.
        wanted = {
            "multi": total,
            "all": total,
            "number": str(tcounts["number"]),
            "greek": str(tcounts["greek"]),
            "inhuman": str(tcounts["inhuman"]),
        }
        for tier, new in wanted.items():
            text, changed = _sub_table_row(text, tier, None, new, rel, issues)
            del changed  # per-row change tracked by whole-file comparison
        if text != orig:
            edits.append((rel, text, f"total={total} {unit_note}, tiers={tcounts}"))

    # config.py comment:  `# Full 776 maps (100% complete dataset)`
    p = ROOT / "cab/runner/config.py"
    if p.exists():
        text = orig = p.read_text(encoding="utf-8")
        text = re.sub(
            r"(#\s*Full\s+)\d+(\s+maps?\b)",
            lambda m: m.group(1) + total + m.group(2),
            text,
        )
        if text != orig:
            edits.append(("cab/runner/config.py", text, f"comment -> Full {total} maps"))
    else:
        issues.append("cab/runner/config.py: file not found")

    # selfcheck batch script comment:  `仍按全量 787 张谱面评测`
    p = SELFCHECK / "scripts/run_all_standard_benchmarks.sh"
    if p.exists():
        text = orig = p.read_text(encoding="utf-8")
        text = re.sub(r"(全量\s*)\d+(\s*张)", lambda m: m.group(1) + total + m.group(2), text)
        if text != orig:
            edits.append(
                ("selfcheck/scripts/run_all_standard_benchmarks.sh", text, f"comment -> 全量 {total} 张")
            )
    else:
        issues.append("selfcheck/scripts/run_all_standard_benchmarks.sh: file not found")

    return edits, issues


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--apply", action="store_true", help="write OD changes, manifest and count edits")
    g.add_argument("--check", action="store_true", help="exit 1 if any stale OD or count remains (CI)")
    args = ap.parse_args()

    rows = load_rows()
    total = len(rows)
    tcounts = tier_counts(rows)

    od_changes, od_problems = plan_od(rows)
    count_edits, count_issues = plan_count_sync(rows)

    print("== ingest_new_charts ==")
    print(f"dataset rows : {total}")
    print(f"tier counts  : {tcounts}")
    print(f"OD changes   : {len(od_changes)} file(s) need rewriting")
    print(f"count edits  : {len(count_edits)} file(s) need syncing")
    for rel, _txt, note in count_edits:
        print(f"    - {rel}  ({note})")
    for prob in od_problems + count_issues:
        print("  !", prob)

    stale = bool(od_changes or count_edits or od_problems or count_issues)

    if args.check:
        if stale:
            print("== check: STALE — run without --check to see details, --apply to fix ==")
            return 1
        print("== check: OK (OD normalized, counts in sync) ==")
        return 0

    if not args.apply:
        if not stale:
            print("== dry run: nothing to do ==")
        else:
            print("== dry run: pass --apply to write ==")
        return 0

    if od_problems or count_issues:
        print("== aborting: unresolved problems above ==")
        return 1

    if od_changes:
        n = apply_od(od_changes)
        prev, final = merge_manifest(od_changes)
        print(f"== OD: rewrote {n} file(s); manifest {prev} -> {final} rows ==")
    else:
        print("== OD: nothing to rewrite ==")

    for rel, text, _note in count_edits:
        (ROOT / rel if not rel.startswith("selfcheck/") else SELFCHECK.parent / rel).write_text(
            text, encoding="utf-8"
        )
    print(f"== counts: updated {len(count_edits)} file(s) ==")
    return 0


if __name__ == "__main__":
    sys.exit(main())
