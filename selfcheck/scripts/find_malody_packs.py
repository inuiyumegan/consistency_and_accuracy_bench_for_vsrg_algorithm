#!/usr/bin/env python3
"""Enumerate Malody 4K Dan beatmapsets on osu! by probing sid ranges.

osu.ppy.sh's search page is JavaScript-rendered and the v2 API needs a token,
but each /beatmapsets/<sid> page embeds its metadata as JSON in
`<script id="json-beatmapset">`. Packs from one release batch get consecutive
sids, so walking a plausible range finds the whole series -- including packs
that were never downloaded locally.

Usage
-----
    python3 selfcheck/scripts/find_malody_packs.py
    python3 selfcheck/scripts/find_malody_packs.py --ranges 1701650-1701695
    python3 selfcheck/scripts/find_malody_packs.py --filter ""      # all sets
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")

#: sid ranges worth probing, around every pack id we already know.
DEFAULT_RANGES = (
    "1508400-1508460",
    "1687020-1687090",
    "1701640-1701700",
    "1829690-1829730",
    "1871380-1871430",
    "2408040-2408090",
)

JSON_RE = re.compile(r'<script id="json-beatmapset"[^>]*>(.*?)</script>', re.S)


def fetch_set(sid: int, retries: int = 2) -> dict | None:
    for attempt in range(retries + 1):
        proc = subprocess.run(
            ["curl", "-sL", "--max-time", "25", "-A", UA,
             f"https://osu.ppy.sh/beatmapsets/{sid}"],
            capture_output=True, text=True, timeout=45,
        )
        match = JSON_RE.search(proc.stdout or "")
        if match:
            try:
                return json.loads(match.group(1))
            except json.JSONDecodeError:
                pass
        if attempt < retries:
            time.sleep(1.5)
    return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Find Malody 4K Dan packs on osu!.")
    ap.add_argument("--ranges", nargs="+", default=list(DEFAULT_RANGES),
                    help="sid ranges as START-END")
    ap.add_argument("--filter", default="malody",
                    help="only report titles containing this (case-insensitive); '' = all")
    ap.add_argument("--out", default="/tmp/malody_packs.json")
    args = ap.parse_args(argv)

    found = []
    total = 0
    for spec in args.ranges:
        start, _, end = spec.partition("-")
        lo, hi = int(start), int(end or start)
        for sid in range(lo, hi + 1):
            total += 1
            data = fetch_set(sid)
            if not data:
                continue
            title = data.get("title", "")
            if args.filter and args.filter.lower() not in title.lower():
                continue
            diffs = data.get("beatmaps") or []
            found.append({
                "sid": sid, "title": title,
                "creator": data.get("creator", ""),
                "diffs": len(diffs),
                "bids": [b.get("id") for b in diffs],
                "versions": [b.get("version") for b in diffs],
            })
            print(f"  [{len(found)}] {sid} {title} ({data.get('creator','')}) "
                  f"{len(diffs)} diffs", file=sys.stderr, flush=True)

    with open(args.out, "w", encoding="utf-8") as fp:
        json.dump(found, fp, ensure_ascii=False, indent=2)

    print(f"probed {total} sids, found {len(found)} matching sets")
    print()
    print(f"{'sid':>10s}  {'diffs':>5s}  {'creator':16s} title")
    for item in sorted(found, key=lambda x: x["sid"]):
        print(f"{item['sid']:10d}  {item['diffs']:5d}  "
              f"{item['creator'][:16]:16s} {item['title']}")
    print()
    print(f"details -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
