#!/usr/bin/env python3
"""Download Malody 4K Dan v2/v3/v2(Sample) beatmapsets from Sayobot and deduplicate.

Extracts 4K mania `.osu` charts into a staging directory under `samples/4k/`
and deduplicates against existing charts in `samples/4k/` using both full-file
SHA256 and normalized `[HitObjects]` SHA256.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import re
import urllib.request
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_SAMPLES_DIR = REPO_ROOT / "samples" / "4k"
DEFAULT_STAGING_DIR = DEFAULT_SAMPLES_DIR / "_staging_malody_dan"

#: Every Malody 4K Dan pack on osu!, verified 2026-11-26 by probing /beatmapsets
#: pages (see `find_malody_packs.py`). Grouped by release series; the comment
#: marks whether the pack is already fetched locally.
DEFAULT_SIDS: dict[int, str] = {
    # --- Malody 4K Regular Dans (antip0is0n, 2021-07-02, the earliest) ------
    1508428: "v1_reg_regular",
    1508440: "v1_reg_extra",
    # --- Malody 4K Regular Dans v3 (Muses, 2022-02-18) ---------------------
    1701656: "v3_reg_part1",
    1701659: "v3_reg_part2",
    1701660: "v3_reg_jack",
    1701662: "v3_reg_tech",
    1701664: "v3_reg_speed",
    1701667: "v3_reg_stream",
    1701668: "v3_reg_starter",
    # --- Malody 4K Extra Dan v3 ([GS]hina, 2022-02-18) ---------------------
    1701653: "v3_extra_pack1",
    1701658: "v3_extra_pack2",
    1701677: "v3_extra_jack",
    1701680: "v3_extra_tech",
    1701675: "v3_extra_speed",
    1701684: "v3_extra_stream",
    # --- Malody 4K Extra Dan v2 (zhangjunyan, 2022-08-18) ------------------
    1685336: "v2_extra_tech",
    1687055: "v2_extra_jack",
    1687038: "v2_extra_speed",
    1829708: "v2_extra_stream",
    # --- Malody 4K Extra Dan v2 (Sample) (nbhby2003) -----------------------
    1871395: "v2_sample_extra",
    1871405: "v2_sample_jack",
    1871413: "v2_sample_stream",
    1871417: "v2_sample_speed_tech",
    # --- Malody 4K Dan v2 (Regular) (Leo_Black, 2025-07-23) ----------------
    2408052: "v2_reg_1",
    2408061: "v2_reg_2",
    2408063: "v2_reg_3",
    2408071: "v2_reg_boss",
}


def hitobjects_hash(data: bytes) -> str:
    """Return SHA256 of normalized non-empty lines from `[HitObjects]` onward."""
    text = data.decode("utf-8", errors="ignore")
    idx = text.find("[HitObjects]")
    body = text[idx:] if idx != -1 else text
    lines = [ln.strip() for ln in body.splitlines() if ln.strip()]
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def is_4k_mania(data: bytes) -> bool:
    """Return True if `.osu` content is osu!mania 4K (`Mode: 3`, `CircleSize: 4`)."""
    text = data.decode("utf-8", errors="ignore")
    mode_ok = bool(re.search(r"(?m)^Mode:\s*3\b", text))
    cs_ok = bool(re.search(r"(?m)^CircleSize:\s*4(?:\.0+)?\b", text))
    return mode_ok and cs_ok


def index_existing_charts(
    samples_dir: Path, staging_dir: Path
) -> tuple[dict[str, str], dict[str, str]]:
    """Index existing `.osu` files under `samples_dir`, excluding `staging_dir`."""
    existing_sha: dict[str, str] = {}
    existing_ho: dict[str, str] = {}
    staging_resolved = staging_dir.resolve()
    for p in samples_dir.rglob("*.osu"):
        if staging_resolved in p.resolve().parents:
            continue
        b = p.read_bytes()
        existing_sha[hashlib.sha256(b).hexdigest()] = str(p)
        existing_ho[hitobjects_hash(b)] = str(p)
    return existing_sha, existing_ho


def fetch_and_deduplicate(
    samples_dir: Path = DEFAULT_SAMPLES_DIR,
    staging_dir: Path = DEFAULT_STAGING_DIR,
    sids: dict[int, str] | None = None,
) -> dict[str, int]:
    """Download beatmapsets from Sayobot, extract 4K `.osu` files, and deduplicate."""
    target_sids = sids or DEFAULT_SIDS
    staging_dir.mkdir(parents=True, exist_ok=True)
    existing_sha, existing_ho = index_existing_charts(samples_dir, staging_dir)
    print(f"Indexed {len(existing_sha)} existing .osu files.")

    stats = {
        "sets_ok": 0,
        "sets_total": len(target_sids),
        "kept": 0,
        "dup_sha": 0,
        "dup_ho": 0,
        "dup_internal": 0,
        "non4k": 0,
    }
    seen_ho: set[str] = set()

    for sid, label in target_sids.items():
        url = f"https://dl.sayobot.cn/beatmaps/download/novideo/{sid}"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                zbytes = r.read()
            stats["sets_ok"] += 1
            out_dir = staging_dir / f"{sid}_{label}"
            with zipfile.ZipFile(io.BytesIO(zbytes)) as zf:
                for name in zf.namelist():
                    if not name.lower().endswith(".osu"):
                        continue
                    b = zf.read(name)
                    if not is_4k_mania(b):
                        stats["non4k"] += 1
                        continue
                    sha = hashlib.sha256(b).hexdigest()
                    ho = hitobjects_hash(b)
                    if sha in existing_sha:
                        stats["dup_sha"] += 1
                        continue
                    if ho in existing_ho:
                        stats["dup_ho"] += 1
                        continue
                    if ho in seen_ho:
                        stats["dup_internal"] += 1
                        continue
                    seen_ho.add(ho)
                    out_dir.mkdir(parents=True, exist_ok=True)
                    (out_dir / Path(name).name).write_bytes(b)
                    stats["kept"] += 1
            print(f"  OK {sid} ({label})")
        except Exception as exc:
            print(f"  FAIL {sid} ({label}): {exc}")

    print(
        "Summary: sets={sets_ok}/{sets_total}, kept={kept}, "
        "dup_sha={dup_sha}, dup_ho={dup_ho}, dup_internal={dup_internal}, "
        "non4k={non4k}".format(**stats)
    )
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Download Malody Dan v2/v3 beatmaps from Sayobot and deduplicate."
    )
    parser.add_argument(
        "--samples-dir",
        type=Path,
        default=DEFAULT_SAMPLES_DIR,
        help="Root directory of existing 4K samples.",
    )
    parser.add_argument(
        "--staging-dir",
        type=Path,
        default=DEFAULT_STAGING_DIR,
        help="Temporary staging directory for deduplicated new charts.",
    )
    parser.add_argument(
        "--only",
        nargs="+",
        type=int,
        metavar="SID",
        help="download only these beatmapset ids (default: every pack in DEFAULT_SIDS)",
    )
    args = parser.parse_args()

    sids = DEFAULT_SIDS
    if args.only:
        unknown = [sid for sid in args.only if sid not in DEFAULT_SIDS]
        if unknown:
            parser.error(f"unknown sid(s) {unknown}; known: {sorted(DEFAULT_SIDS)}")
        sids = {sid: DEFAULT_SIDS[sid] for sid in args.only}

    fetch_and_deduplicate(
        samples_dir=args.samples_dir,
        staging_dir=args.staging_dir,
        sids=sids,
    )


if __name__ == "__main__":
    main()
