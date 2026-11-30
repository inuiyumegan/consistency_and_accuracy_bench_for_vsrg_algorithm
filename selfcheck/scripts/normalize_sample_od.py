#!/usr/bin/env python3
"""Normalize OverallDifficulty of benchmark maps by nd tier (uuzs_bench.csv).

Rationale: benchmark inputs must not carry stray OD values that mislead
algorithms reading `OverallDifficulty` (e.g. Star-Rating-Rebirth's hit-leniency
term, or the Sunny-family estimators). All referenced maps are normalized to a
tiered OD keyed on the CSV `expected` (nd) value.

Tier rules (分档边界值归入下方档位 — this mirrors the Mixed estimator's
RC-difficulty boundary behaviour, e.g. 10.5 -> "Reform 10 high"):

  non-LN maps:     nd <= 0.5  -> 7.0
                   nd <= 3.5  -> 7.5
                   nd <= 6.5  -> 8.0
                   nd <= 10.5 -> 8.5
                   nd <= 16.5 -> 9.0
                   else       -> 9.2
  LN maps:         nd <= 13.5 -> 8.0
                   else       -> 8.5

Ladder selection is by **LN content, not by folder**: a map counts as LN when it
sits in the `ln/` folder, when its `pattern` is `ln`, or when its `subPattern`
starts with `ln` (e.g. `ln course`). This matters because LN dan courses live in
`course/` but must still follow the LN ladder — a folder-only rule would push
them to the rice ladder (OD 9.0/9.2) and misrepresent the pack's intent.

Only the `OverallDifficulty:` value inside [Difficulty] is touched (byte-level
replacement); every other byte of each .osu file is preserved. A manifest of
original values is written on --apply, enabling full rollback.

Usage:
  python3 scripts/normalize_sample_od.py                    # dry run (report only)
  python3 scripts/normalize_sample_od.py --apply            # write files + manifest
  python3 scripts/normalize_sample_od.py --revert MANIFEST  # restore original ODs
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
SAMPLES = ROOT / "samples/4k"
DATA = ROOT / "selfcheck" / "data"
CSVF = SAMPLES / "uuzs_bench.csv"
DEFAULT_MANIFEST = DATA / "od_manifest_before_normalization.csv"

OD_RE = re.compile(rb"(?m)^OverallDifficulty:\s*([0-9.]+)")

NON_LN_BOUNDS = [0.5, 3.5, 6.5, 10.5, 16.5]
LN_BOUNDS = [13.5]


def is_ln_row(folder: str, pattern: str, sub_pattern: str) -> bool:
    """Decide which OD ladder applies, by LN content rather than folder."""
    if folder == "ln":
        return True
    if (pattern or "").strip().lower() == "ln":
        return True
    return (sub_pattern or "").strip().lower().startswith("ln")


def target_od(nd: float, is_ln: bool) -> float:
    if is_ln:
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


def load_targets():
    """Return (path -> (folder, is_ln, nd, target_od), conflicts)."""
    rows = list(csv.DictReader(CSVF.open("r", encoding="utf-8-sig", newline="")))
    tgt: dict = {}
    conflicts = []
    for r in rows:
        p = (r.get("path") or "").strip()
        if not p:
            continue
        nd = float((r.get("expected") or "").strip())
        folder = p.split("/")[0]
        ln_flag = is_ln_row(folder, r.get("pattern") or "", r.get("subPattern") or "")
        t = target_od(nd, ln_flag)
        if p in tgt:
            if tgt[p][3] != t:
                conflicts.append((p, tgt[p][3], t))
        else:
            tgt[p] = (folder, ln_flag, nd, t)
    return tgt, conflicts


def read_od(path: Path):
    data = path.read_bytes()
    m = OD_RE.search(data)
    return data, m, (m.group(1).decode() if m else None)


def strip_od(data: bytes) -> bytes:
    """Blank out the OD value so two versions can be compared modulo it."""
    return OD_RE.sub(b"OverallDifficulty:#", data, count=1)


def do_dry(tgt) -> None:
    from collections import Counter

    dist = Counter()
    boundary = []
    will_change = already = 0
    for rel, (folder, ln_flag, nd, t) in sorted(tgt.items()):
        dist[t] += 1
        bounds = LN_BOUNDS if ln_flag else NON_LN_BOUNDS
        for b in bounds:
            if abs(nd - b) < 1e-9:
                boundary.append((rel, nd, t))
                break
        data, m, old = read_od(SAMPLES / rel)
        if old is None:
            will_change += 1
            continue
        if old == fmt(t):
            already += 1
        else:
            will_change += 1
    print("== dry run ==")
    print("目标 OD 分布:", {k: dist[k] for k in sorted(dist)})
    print(f"文件总数 {len(tgt)} | 需改写 {will_change} | 已是目标值 {already}")
    print(f"边界值文件（归下方档位）: {len(boundary)}")
    for rel, nd, t in boundary:
        print(f"    nd={nd:<5} -> OD {fmt(t):<4} | {rel}")


def do_apply(tgt) -> None:
    manifest = []
    changed = same = 0
    problems = []
    for rel, (folder, ln_flag, nd, t) in sorted(tgt.items()):
        f = SAMPLES / rel
        if not f.exists():
            problems.append(f"missing: {rel}")
            continue
        data, m, old = read_od(f)
        if m is None:
            problems.append(f"no OD line: {rel}")
            continue
        new_s = fmt(t)
        if old == new_s:
            same += 1
            continue
        new_data = data[: m.start(1)] + new_s.encode() + data[m.end(1):]
        f.write_bytes(new_data)
        re_read = f.read_bytes()
        if strip_od(re_read) != strip_od(data):
            problems.append(f"integrity check failed: {rel}")
            continue
        changed += 1
        manifest.append((rel, folder, nd, old, new_s))
    print(f"== apply: 改写 {changed} | 已是目标值 {same} | 问题 {len(problems)} ==")
    for p in problems:
        print("  !", p)

    # Merge with the existing manifest instead of overwriting it.  A second
    # `--apply` finds every file already at its target OD, so `manifest` stays
    # empty; the old unconditional "w" write then replaced the rollback list
    # with a header-only file and `--revert` silently became a no-op
    # (CODE REVIEW P0-11).
    merged = {}
    if DEFAULT_MANIFEST.exists():
        try:
            with open(DEFAULT_MANIFEST, encoding="utf-8", newline="") as fp:
                for row in csv.DictReader(fp):
                    if row.get("path"):
                        merged[(row["path"], row.get("folder", ""), row.get("nd", ""))] = row
        except OSError as exc:
            print(f"  ! could not read existing manifest ({exc}); refusing to overwrite it")
            return
    for rel, folder, nd, old, new_s in manifest:
        merged[(rel, folder, str(nd))] = {
            "path": rel,
            "folder": folder,
            "nd": str(nd),
            "old_od": old,
            "new_od": new_s,
        }

    if not merged:
        print("manifest unchanged (nothing to record)")
        return

    tmp = DEFAULT_MANIFEST.with_suffix(DEFAULT_MANIFEST.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="") as fp:
        w = csv.DictWriter(fp, fieldnames=["path", "folder", "nd", "old_od", "new_od"], lineterminator="\n")
        w.writeheader()
        for key in sorted(merged):
            w.writerow(merged[key])
    tmp.replace(DEFAULT_MANIFEST)
    print(f"manifest -> {DEFAULT_MANIFEST.relative_to(ROOT)} ({len(merged)} rows, merged)")


def do_revert(manifest_path: str) -> None:
    n = 0
    with open(manifest_path, encoding="utf-8", newline="") as fp:
        for row in csv.DictReader(fp):
            f = SAMPLES / row["path"]
            data, m, cur = read_od(f)
            if m is None:
                print("  ! no OD line:", row["path"])
                continue
            if cur == row["old_od"]:
                continue
            new_data = data[: m.start(1)] + row["old_od"].encode() + data[m.end(1):]
            f.write_bytes(new_data)
            n += 1
    print(f"== revert: 还原 {n} 个文件 ==")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="write files + manifest")
    ap.add_argument("--revert", metavar="MANIFEST", help="restore original ODs from manifest")
    args = ap.parse_args()

    if args.revert:
        do_revert(args.revert)
        return

    tgt, conflicts = load_targets()
    if conflicts:
        print("!! 同一文件出现不同目标 OD（需人工处理）:", conflicts)
        sys.exit(1)
    if args.apply:
        do_apply(tgt)
    else:
        do_dry(tgt)


if __name__ == "__main__":
    main()
