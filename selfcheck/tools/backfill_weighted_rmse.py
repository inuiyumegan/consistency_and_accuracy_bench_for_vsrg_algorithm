#!/usr/bin/env python3
"""Backfill the sub-pattern balanced RMSE into ``cab_multi_tier_summary.json``.

The per-tier ``accuracy`` block of the multi-tier summary used to omit
``weighted_stratified_rmse`` and ``weighted_family_rmse`` -- the two numbers the
README's raw-metric table quotes -- even though every per-tier run already
exported them in ``<tier_dir>/cab_benchmark_result.json`` under
``dimension_1_accuracy``.

Why not recompute from ``predictions.csv``?  Because it cannot be bit-exact: the
stored ``got`` column is rounded to 4 decimals, so re-deriving the RMSE drifts
by ~2e-4 (all range) to ~1e-3 (inhuman) -- measured on the 856-chart batch.
This tool therefore *copies* the authoritative values from the per-tier JSONs
instead of re-deriving them, keeping the JSON and the Markdown report in lockstep.

Idempotent: re-running produces the same bytes.  ``--apply`` writes; without it
the tool only reports what would change.

Usage:
    python3 selfcheck/tools/backfill_weighted_rmse.py            # dry run
    python3 selfcheck/tools/backfill_weighted_rmse.py --apply
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict

ROOT = Path(__file__).resolve().parents[2]

# tier id in cab_multi_tier_summary.json -> per-tier output directory name
TIER_DIRS: Dict[str, str] = {
    "all": "all",
    "number": "number_dan",
    "greek": "greek_dan",
    "inhuman": "inhuman_dan",
}

SCALAR_FIELDS = ("weighted_stratified_rmse", "weighted_family_rmse")


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _dump(path: Path, payload: Any) -> None:
    # Match the writer in cab/report/json_export.py: indent=2, no trailing newline.
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def backfill_one(result_dir: Path, apply: bool) -> list[str]:
    """Return a list of human-readable change descriptions for one run."""
    summary_path = result_dir / "cab_multi_tier_summary.json"
    if not summary_path.is_file():
        return []

    summary = _load(summary_path)
    tiers = summary.get("tiers") or {}
    notes: list[str] = []
    changed = False

    for tier_id, tier_dir_name in TIER_DIRS.items():
        tier = tiers.get(tier_id)
        if not isinstance(tier, dict):
            continue
        accuracy = tier.get("accuracy")
        if not isinstance(accuracy, dict):
            continue

        tier_json = result_dir / tier_dir_name / "cab_benchmark_result.json"
        if not tier_json.is_file():
            notes.append(f"{result_dir.name}/{tier_id}: no {tier_dir_name}/cab_benchmark_result.json, skipped")
            continue

        source = _load(tier_json).get("dimension_1_accuracy") or {}
        for field in SCALAR_FIELDS:
            if field not in source:
                notes.append(f"{result_dir.name}/{tier_id}: source lacks {field}, skipped")
                continue
            expected = source[field]
            current = accuracy.get(field)
            if current is None:
                accuracy[field] = expected
                notes.append(f"{result_dir.name}/{tier_id}: + {field} = {expected}")
                changed = True
            elif abs(float(current) - float(expected)) > 1e-9:
                notes.append(
                    f"{result_dir.name}/{tier_id}: ~ {field} {current} -> {expected}"
                )
                accuracy[field] = expected
                changed = True

    if changed and apply:
        _dump(summary_path, summary)
    return notes


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="write changes (default: dry run)")
    parser.add_argument(
        "--results",
        nargs="*",
        default=None,
        help="result directories to process (default: every results_*/ under the repo root)",
    )
    args = parser.parse_args()

    if args.results:
        dirs = [Path(p) for p in args.results]
    else:
        dirs = sorted(p for p in ROOT.glob("results_*") if p.is_dir())

    total = 0
    touched = 0
    for result_dir in dirs:
        notes = backfill_one(result_dir, apply=args.apply)
        if notes:
            touched += 1
            total += len(notes)
            print(f"== {result_dir.name}")
            for note in notes:
                print(f"   {note}")

    verb = "applied" if args.apply else "would apply"
    print(f"\n{total} change(s) across {touched} run(s) {verb}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
