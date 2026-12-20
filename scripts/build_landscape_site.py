#!/usr/bin/env python3
"""Build static dataset JSON for the CAB-VA RC Landscape & Algorithm Explorer.

Includes all RC charts in ``samples/4k/uuzs_bench.csv`` whose primary pattern is
one of ``tech``, ``speed``, ``jack``, ``stamina`` (explicitly excluding ``ln``,
``course``, and ``Unsigned``), alongside archived ``results_*_standard``
calibration & robustness metrics so the same physical feature planes can show
both dataset structure and per-algorithm error/inversion landscapes.
"""

from __future__ import annotations

import csv
import glob
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cab.parser.bench_loader import (  # noqa: E402
    BenchmarkDataset,
    discover_probe_manifest,
    resolve_sample_relpath,
)
from cab.parser.osu_parser import Beatmap  # noqa: E402
from scipy.interpolate import PchipInterpolator  # noqa: E402

RC_PATTERNS = ("jack", "tech", "speed", "stamina")
ND_SPAN_GRID = np.round(np.arange(-1.0, 17.01, 0.1), 1)
ND_SPAN_TAU = 0.55

ND_SPAN_ENSEMBLE: List[Tuple[str, str, str]] = [
    ("xdc1", "results_xdc1_standard", "add"),
    ("SRR", "results_sunny-rs_standard", "mult"),
    ("Arily", "results_arily_standard", "mult"),
    ("Enissay-Exp", "results_enissay_experimental_standard", "mult"),
    ("Enissay-Test", "results_enissay_test_standard", "mult"),
    ("Interlude", "results_interlude_standard", "mult"),
    ("Treestar-v4", "results_treestar_v4_standard", "mult"),
    ("Dan-Overlay", "results_dan-overlay_4.0_standard", "add"),
    ("Daniel", "results_daniel_standard", "add"),
    ("Mixed", "results_mixed_standard", "add"),
    ("Koishi", "results_koishi_standard", "mult"),
]

ALGO_DISPLAY_MAP: Dict[str, str] = {
    "results_xdc1_standard": "Daniel 2.1 XDC1",
    "results_arily_standard": "Arily 4.0.1",
    "results_sunny-rs_standard": "Sunny Rework 20250415",
    "results_enissay_experimental_standard": "Enissay Experimental 20261114",
    "results_enissay_test_standard": "Enissay Test 20260805",
    "results_koishi_standard": "Koishi 5.1",
    "results_mixed_standard": "MMA 3.0.3 Mixed",
    "results_mixed_v2.0.0_standard": "MMA 2.0.0 Mixed",
    "results_mixed_v1.7.3_standard": "MMA 1.6.1 Mixed",
    "results_dan-overlay_standard": "Dan-Overlay 3.3.1 ISOR",
    "results_dan-overlay_4.0_standard": "Dan-Overlay 4.0 ISOR Rewrite",
    "results_dan-overlay_3.2_standard": "Dan-Overlay 3.2 ISOR",
    "results_dan-overlay_2.3.5_standard": "Dan-Overlay 2.3.5 Legacy",
    "results_treestar_v4_standard": "Treestar 4 Beta",
    "results_treestar_v3_standard": "Treestar 3",
    "results_treestar_v2_standard": "Treestar 2 CNN36",
    "results_treestar_standard": "Treestar 1 P1h",
    "results_lunacy_standard": "Lunacy 0.10.14",
    "results_daniel_standard": "Daniel 1.1",
    "results_minacalc_0.70_standard": "MinaCalc 0.70.0",
    "results_minacalc_0.68_standard": "MinaCalc 0.68.0",
    "results_osu-hold-fix_standard": "osu!mania Holds-Fix",
    "results_interlude_standard": "Interlude 20261014",
    "results_minacalc_standard": "MinaCalc 0.72.3",
    "results_osu-official_standard": "osu!mania 20241028",
    "results_companella_standard": "Companella 7.4.1",
    "results_companella_v7.3.3_standard": "Companella 7.3.3",
    "results_minacalc_0.74_standard": "MinaCalc 0.74.0",
    "results_osu-mania-former_standard": "osu!mania 20230815",
    "results_quaver_standard": "Quaver Keys 0.0.5",
    "results_minacalc_0.75_standard": "MinaCalc 0.75.0",
    "results_azusa_standard": "MMA 3.0.3 Azusa",
    "results_azusa_v2.0.0_standard": "MMA 1.6.0 Azusa",
    "results_azusa_v1.4.0_standard": "MMA 1.4.0 Azusa",
    "results_roxy_standard": "MMA 3.0.3 Roxy",
    "results_roxy_v2.0.0_standard": "MMA 2.0.0 Roxy",
    "results_roxy_v1.7.3_standard": "MMA 1.6.1 Roxy",
    "results_spmrating_compact_standard": "SPMRating 1.3.0 compact",
    "results_spmrating_standard": "SPMRating 1.3.0 detail-4k",
    "results_spmrating_v1.2.0_compact_standard": "SPMRating 1.2.0 compact",
    "results_spmrating_v1.2.0_detail_standard": "SPMRating 1.2.0 detail",
    "results_spmrating_v1.1.1_standard": "SPMRating 1.1.1",
    "results_spmrating_v1.0.0_standard": "SPMRating 1.0.0",
    "results_spmrating_v0.4.0_standard": "SPMRating 0.4.0",
}

SCOPE_FALLBACK: Dict[str, Tuple[Optional[float], str]] = {
    "results_mixed_standard": (95.81, "排除 LN；11 ≤ ND < 17"),
    "results_mixed_v2.0.0_standard": (68.95, "排除 LN；11 ≤ ND < 17"),
    "results_mixed_v1.7.3_standard": (94.32, "排除 LN；11 ≤ ND < 17"),
    "results_roxy_standard": (78.34, "排除 LN；11 ≤ ND ≤ 17"),
    "results_roxy_v2.0.0_standard": (78.31, "排除 LN；11 ≤ ND ≤ 17"),
    "results_roxy_v1.7.3_standard": (89.54, "排除 LN；11 ≤ ND ≤ 17"),
    "results_azusa_standard": (73.81, "排除 LN；ND ≤ 11"),
    "results_azusa_v2.0.0_standard": (81.21, "排除 LN"),
    "results_azusa_v1.4.0_standard": (73.06, "排除 LN"),
    "results_daniel_standard": (91.54, "排除 LN；ND ≥ 10.5"),
    "results_xdc1_standard": (94.82, "排除 LN；ND ≥ 10.5"),
    "results_companella_standard": (88.10, "排除 LN；2 < ND < 15"),
    "results_companella_v7.3.3_standard": (86.10, "排除 LN；2 < ND < 15"),
    "results_minacalc_0.68_standard": (84.74, "排除 LN、jack"),
    "results_minacalc_0.70_standard": (80.09, "排除 LN、jack"),
    "results_minacalc_standard": (81.56, "排除 LN、jack"),
    "results_minacalc_0.74_standard": (81.61, "排除 LN、jack"),
    "results_minacalc_0.75_standard": (82.02, "排除 LN、jack"),
    "results_dan-overlay_3.2_standard": (96.84, "排除 LN；10.5 ≤ ND ≤ 16.5"),
    "results_dan-overlay_2.3.5_standard": (88.15, "排除 LN；10.5 ≤ ND ≤ 16.5"),
    "results_dan-overlay_standard": (95.74, "排除 LN；10.5 ≤ ND ≤ 16.5"),
    "results_dan-overlay_4.0_standard": (98.87, "排除 LN；10.5 ≤ ND ≤ 16.5"),
    "results_koishi_standard": (98.58, "排除 LN；11 ≤ ND < 17"),
    "results_lunacy_standard": (87.13, "排除 LN"),
}

REPO_META: Dict[str, Tuple[str, str, str]] = {
    "results_xdc1_standard": ("TheBagelOfMan", "TheBagelOfMan/xdc1", "https://github.com/TheBagelOfMan/xdc1"),
    "results_arily_standard": ("arily（阿日）", "ppy-sb/rosu-pp", "https://github.com/ppy-sb/rosu-pp"),
    "results_sunny-rs_standard": ("[Crz]sunnyxxy（Rust：兔肉）", "sunnyxxy/Star-Rating-Rebirth", "https://github.com/sunnyxxy/Star-Rating-Rebirth"),
    "results_enissay_experimental_standard": ("Enissay（experimental）", "EnissayDev/osu", "https://github.com/EnissayDev/osu/tree/mania-rework-experimental"),
    "results_enissay_test_standard": ("Enissay（test）", "EnissayDev/osu", "https://github.com/EnissayDev/osu/tree/enissay-mania-sr-rework-test"),
    "results_koishi_standard": ("AquaStoneLZS", "AquaStoneLZS/Koishi", "https://github.com/AquaStoneLZS/Koishi"),
    "results_mixed_standard": ("Leo_Black (LeoBlackMT)", "LeoBlackMT/osumania_map_analyser", "https://github.com/LeoBlackMT/osumania_map_analyser"),
    "results_mixed_v2.0.0_standard": ("Leo_Black (LeoBlackMT)", "LeoBlackMT/osumania_map_analyser", "https://github.com/LeoBlackMT/osumania_map_analyser"),
    "results_mixed_v1.7.3_standard": ("Leo_Black (LeoBlackMT)", "LeoBlackMT/osumania_map_analyser", "https://github.com/LeoBlackMT/osumania_map_analyser"),
    "results_azusa_standard": ("Leo_Black (LeoBlackMT)", "LeoBlackMT/osumania_map_analyser", "https://github.com/LeoBlackMT/osumania_map_analyser"),
    "results_azusa_v2.0.0_standard": ("Leo_Black (LeoBlackMT)", "LeoBlackMT/osumania_map_analyser", "https://github.com/LeoBlackMT/osumania_map_analyser"),
    "results_azusa_v1.4.0_standard": ("Leo_Black (LeoBlackMT)", "LeoBlackMT/osumania_map_analyser", "https://github.com/LeoBlackMT/osumania_map_analyser"),
    "results_roxy_standard": ("Leo_Black (LeoBlackMT)", "LeoBlackMT/osumania_map_analyser", "https://github.com/LeoBlackMT/osumania_map_analyser"),
    "results_roxy_v2.0.0_standard": ("Leo_Black (LeoBlackMT)", "LeoBlackMT/osumania_map_analyser", "https://github.com/LeoBlackMT/osumania_map_analyser"),
    "results_roxy_v1.7.3_standard": ("Leo_Black (LeoBlackMT)", "LeoBlackMT/osumania_map_analyser", "https://github.com/LeoBlackMT/osumania_map_analyser"),
    "results_spmrating_standard": ("Ist1na07", "Ist1na07/SPMRating", "https://github.com/Ist1na07/SPMRating"),
    "results_spmrating_compact_standard": ("Ist1na07", "Ist1na07/SPMRating", "https://github.com/Ist1na07/SPMRating"),
    "results_spmrating_v1.2.0_compact_standard": ("Ist1na07", "Ist1na07/SPMRating", "https://github.com/Ist1na07/SPMRating"),
    "results_spmrating_v1.2.0_detail_standard": ("Ist1na07", "Ist1na07/SPMRating", "https://github.com/Ist1na07/SPMRating"),
    "results_spmrating_v1.1.1_standard": ("Ist1na07", "Ist1na07/SPMRating", "https://github.com/Ist1na07/SPMRating"),
    "results_spmrating_v1.0.0_standard": ("Ist1na07", "Ist1na07/SPMRating", "https://github.com/Ist1na07/SPMRating"),
    "results_spmrating_v0.4.0_standard": ("Ist1na07", "Ist1na07/SPMRating", "https://github.com/Ist1na07/SPMRating"),
    "results_dan-overlay_standard": ("acarranzao1a-png", "acarranzao1a-png/Dan-Overlay", "https://github.com/acarranzao1a-png/Dan-Overlay"),
    "results_dan-overlay_4.0_standard": ("acarranzao1a-png", "acarranzao1a-png/Dan-Overlay", "https://github.com/acarranzao1a-png/Dan-Overlay"),
    "results_dan-overlay_3.2_standard": ("acarranzao1a-png", "acarranzao1a-png/Dan-Overlay", "https://github.com/acarranzao1a-png/Dan-Overlay"),
    "results_dan-overlay_2.3.5_standard": ("acarranzao1a-png", "acarranzao1a-png/Dan-Overlay", "https://github.com/acarranzao1a-png/Dan-Overlay"),
    "results_treestar_v4_standard": ("sky2002", "sky2002/osu-star-web", "https://github.com/sky2002/osu-star-web"),
    "results_treestar_v3_standard": ("sky2002", "sky2002/osu-star-web", "https://github.com/sky2002/osu-star-web"),
    "results_treestar_v2_standard": ("sky2002", "sky2002/osu-star-web", "https://github.com/sky2002/osu-star-web"),
    "results_treestar_standard": ("sky2002", "sky2002/osu-star-web", "https://github.com/sky2002/osu-star-web"),
    "results_lunacy_standard": ("kibuk12311", "kibuk12311/lunacy-mania-instrument", "https://github.com/kibuk12311/lunacy-mania-instrument"),
    "results_daniel_standard": ("TheBagelOfMan", "TheBagelOfMan/Daniel", "https://github.com/TheBagelOfMan/Daniel"),
    "results_minacalc_0.70_standard": ("etternagame", "etternagame/etterna", "https://github.com/etternagame/etterna"),
    "results_minacalc_0.68_standard": ("etternagame", "etternagame/etterna", "https://github.com/etternagame/etterna"),
    "results_minacalc_standard": ("etternagame", "etternagame/etterna", "https://github.com/etternagame/etterna"),
    "results_minacalc_0.74_standard": ("etternagame", "etternagame/etterna", "https://github.com/etternagame/etterna"),
    "results_minacalc_0.75_standard": ("etternagame", "etternagame/etterna", "https://github.com/etternagame/etterna"),
    "results_osu-hold-fix_standard": ("molneya（LN 修正分支）", "molneya/osu", "https://github.com/molneya/osu/tree/holds-fix"),
    "results_interlude_standard": ("YAVSRG / kbackend", "YAVSRG/Interlude", "https://github.com/YAVSRG/Interlude"),
    "results_osu-official_standard": ("ppy / osu! 团队", "ppy/osu", "https://github.com/ppy/osu"),
    "results_companella_standard": ("Leyna (leyna64)", "leyna64/companella", "https://github.com/leyna64/companella"),
    "results_companella_v7.3.3_standard": ("Leyna (leyna64)", "leyna64/companella", "https://github.com/leyna64/companella"),
    "results_osu-mania-former_standard": ("ppy / osu!（20230815）", "ppy/osu", "https://github.com/ppy/osu"),
    "results_quaver_standard": ("Quaver 开发组", "Quaver/Quaver.API", "https://github.com/Quaver/Quaver.API"),
}

# Verified version/tag/branch/commit annotations keyed by result folder:
# (compact_qualifier_badge, detailed_version_provenance)
VERSION_META: Dict[str, Tuple[str, str]] = {
    "results_xdc1_standard": ("@bc27ad7", "Daniel 2.1 (XDC1) · branch main @bc27ad7 (20261104)"),
    "results_daniel_standard": ("@0e35d67", "Daniel tag 1.1 · commit 0e35d67 (20260413)"),
    "results_azusa_standard": ("4K RC", "MMA 3.0.3 Azusa · osumania_map_analyser tag 3.0.3 @67ac6a8 (20261128)"),
    "results_azusa_v2.0.0_standard": ("v1.6.0", "MMA 1.6.0 Azusa (至 v2.0.0 未改动，早于 Roxy 独立全段位版) · tag v1.6.0 @df56cf3 (20260611)"),
    "results_azusa_v1.4.0_standard": ("v1.4.0", "MMA 1.4.0 Azusa (初版 Azusa · 全 ND 设计范围) · tag v1.4.0 @240f713 (20260424)"),
    "results_roxy_standard": ("unclamped", "MMA 3.0.3 Roxy (unclamped build) · osumania_map_analyser tag 3.0.3 @67ac6a8 (20261128)"),
    "results_roxy_v2.0.0_standard": ("v2.0.0", "MMA 2.0.0 Roxy (unclamped build) · osumania_map_analyser tag v2.0.0 @017a915 (20260817)"),
    "results_roxy_v1.7.3_standard": ("v1.6.1", "MMA 1.6.1 Roxy (初版 Roxy · 至 v1.7.3 未改算子) · tag v1.6.1 @0b27cc8 (20260621)"),
    "results_mixed_standard": ("Route", "MMA 3.0.3 Mixed · osumania_map_analyser tag 3.0.3 @67ac6a8 (20261128)"),
    "results_mixed_v2.0.0_standard": ("v2.0.0", "MMA 2.0.0 Mixed · osumania_map_analyser tag v2.0.0 @017a915 (20260817)"),
    "results_mixed_v1.7.3_standard": ("v1.6.1", "MMA 1.6.1 Mixed (至 v1.7.3 未改路由与算子) · tag v1.6.1 @0b27cc8 (20260621)"),
    "results_arily_standard": ("@bc9ac3e", "rosu-pp 4.0.1 (Arily) · commit bc9ac3e (20260911)"),
    "results_spmrating_compact_standard": ("compact", "SPMRating 1.3.0 compact · commit 4cbccb5 (20261124)"),
    "results_spmrating_standard": ("detail-4k", "SPMRating 1.3.0-rev2 (detail-4k) · commit 4cbccb5 (20261124)"),
    "results_spmrating_v1.2.0_compact_standard": ("v1.2.0", "SPMRating 1.2.0 compact · tag v1.2.0 @a914a40 (20261027)"),
    "results_spmrating_v1.2.0_detail_standard": ("v1.2.0", "SPMRating 1.2.0 detail · tag v1.2.0 @a914a40 (20261027)"),
    "results_spmrating_v1.1.1_standard": ("v1.1.1", "SPMRating 1.1.1 · tag v1.1.1 @11064c7 (20260916)"),
    "results_spmrating_v1.0.0_standard": ("v1.0.0", "SPMRating 1.0.0 · tag v1.0.0 @a218d7d (20260907)"),
    "results_spmrating_v0.4.0_standard": ("v0.4.0", "SPMRating 0.4.0 · tag v0.4.0 @2ff2989"),
    "results_koishi_standard": ("unclamped", "Koishi 5.1 (unclamped build) · commit 6828d61 (20261107)"),
    "results_dan-overlay_standard": ("Dan-Overlay", "Dan-Overlay tag 3.3.1 (ISOR) · commit 9c2b916 (20261129)"),
    "results_dan-overlay_4.0_standard": ("4.0-beta.1", "Dan-Overlay tag 4.0-beta.1 (ISOR Rewrite) · commit 916a258 (20261219)"),
    "results_dan-overlay_3.2_standard": ("3.2", "Dan-Overlay tag 3.2 (ISOR) · commit 371e88f (20261118)"),
    "results_dan-overlay_2.3.5_standard": ("2.3.5", "Dan-Overlay 2.3.5 (Legacy) · commit 13925af (20260803)"),
    "results_treestar_v4_standard": ("v4", "osu-star-web v4 测试版 (2026-11-23) · @4562691"),
    "results_treestar_v3_standard": ("v3", "osu-star-web v3 · @4562691"),
    "results_treestar_v2_standard": ("CNN36", "osu-star-web v2 测试版 (P1h+CNN36 · 2026-10-25) · @4562691"),
    "results_treestar_standard": ("P1h", "osu-star-web v1 (P1h) · scoreBytes 默认模型 (@4562691)"),
    "results_lunacy_standard": ("v0.10.14", "Lunacy 0.10.14 · lunacy-mania-instrument @0e9f286 (20261129)"),
    "results_companella_standard": ("v7.4.1", "Companella tag v7.4.1 (ONNX v2 · 至 v8.3.1 未再改动) · commit 1da1919 (20260113)"),
    "results_companella_v7.3.3_standard": ("v7.3.3", "Companella tag v7.3.3 (ONNX v1 · the holy model) · commit 5efd6f1 (20260112)"),
    "results_enissay_experimental_standard": ("20261114", "branch mania-rework-experimental · commit decaf8a (20261114)"),
    "results_enissay_test_standard": ("20260805", "branch enissay-mania-sr-rework-test · commit b05729c (20260805)"),
    "results_sunny-rs_standard": ("Rust", "Sunny Rework (Star-Rating-Rebirth) tag 20250415 · rosu-pp-old port f0663cf"),
    "results_osu-hold-fix_standard": ("20251231", "molneya/osu branch holds-fix · commit e6a7c27 (20251231)"),
    "results_osu-official_standard": ("Official", "osu!mania 2024-10-28 PP/SR Deploy · ppy/osu master @676f3b01f2"),
    "results_osu-mania-former_standard": ("pre-#24109", "ppy/osu tag 2023.815.0 (20230815, pre-#24109) · commit 4e96853"),
    "results_minacalc_0.68_standard": ("", "Etterna MinaCalc 0.68.0"),
    "results_minacalc_0.70_standard": ("", "Etterna MinaCalc 0.70.0"),
    "results_minacalc_standard": ("SP Anchor", "Etterna MinaCalc 0.72.3 (CAB SP 计算速度基准)"),
    "results_minacalc_0.74_standard": ("", "Etterna MinaCalc 0.74.0"),
    "results_minacalc_0.75_standard": ("", "Etterna MinaCalc 0.75.0"),
    "results_interlude_standard": ("@f83a3a3", "YAVSRG Interlude last update 20261014 · commit f83a3a3"),
    "results_quaver_standard": ("", "Quaver.API Keys difficulty processor 0.0.5"),
}

# Relative icon path under site/ (project/game icon where available, otherwise GitHub author avatar)
ICON_META: Dict[str, str] = {
    "results_xdc1_standard": "icons/daniel.png",
    "results_daniel_standard": "icons/daniel.png",
    "results_arily_standard": "icons/arily.png",
    "results_sunny-rs_standard": "icons/osu.png",
    "results_enissay_experimental_standard": "icons/enissay.png",
    "results_enissay_test_standard": "icons/enissay.png",
    "results_koishi_standard": "icons/koishi.svg",
    "results_mixed_standard": "icons/mma.png",
    "results_mixed_v2.0.0_standard": "icons/mma.png",
    "results_mixed_v1.7.3_standard": "icons/mma.png",
    "results_azusa_standard": "icons/mma.png",
    "results_azusa_v2.0.0_standard": "icons/mma.png",
    "results_azusa_v1.4.0_standard": "icons/mma.png",
    "results_roxy_standard": "icons/mma.png",
    "results_roxy_v2.0.0_standard": "icons/mma.png",
    "results_roxy_v1.7.3_standard": "icons/mma.png",
    "results_dan-overlay_standard": "icons/dan-overlay.svg",
    "results_dan-overlay_4.0_standard": "icons/dan-overlay.svg",
    "results_dan-overlay_3.2_standard": "icons/dan-overlay.svg",
    "results_dan-overlay_2.3.5_standard": "icons/dan-overlay.svg",
    "results_treestar_v4_standard": "icons/treestar.svg",
    "results_treestar_v3_standard": "icons/treestar.svg",
    "results_treestar_v2_standard": "icons/treestar.svg",
    "results_treestar_standard": "icons/treestar.svg",
    "results_lunacy_standard": "icons/lunacy.png",
    "results_minacalc_0.68_standard": "icons/etterna.png",
    "results_minacalc_0.70_standard": "icons/etterna.png",
    "results_minacalc_standard": "icons/etterna.png",
    "results_minacalc_0.74_standard": "icons/etterna.png",
    "results_minacalc_0.75_standard": "icons/etterna.png",
    "results_osu-official_standard": "icons/osu.png",
    "results_osu-mania-former_standard": "icons/osu.png",
    "results_osu-hold-fix_standard": "icons/osu.png",
    "results_interlude_standard": "icons/interlude.png",
    "results_companella_standard": "icons/companella.png",
    "results_companella_v7.3.3_standard": "icons/companella.png",
    "results_quaver_standard": "icons/quaver.png",
    "results_spmrating_compact_standard": "icons/spmrating.png",
    "results_spmrating_standard": "icons/spmrating.png",
    "results_spmrating_v1.2.0_compact_standard": "icons/spmrating.png",
    "results_spmrating_v1.2.0_detail_standard": "icons/spmrating.png",
    "results_spmrating_v1.1.1_standard": "icons/spmrating.png",
    "results_spmrating_v1.0.0_standard": "icons/spmrating.png",
    "results_spmrating_v0.4.0_standard": "icons/spmrating.png",
}


def resolve_run_dir(folder: str) -> Path:
    """Resolve an archived benchmark run directory across root and selfcheck/."""
    for cand in (
        ROOT / "selfcheck" / "results_1686" / folder / "all",
        ROOT / "selfcheck" / "results_1686" / folder,
        ROOT / folder / "all",
        ROOT / folder,
        ROOT / "selfcheck" / folder / "all",
        ROOT / "selfcheck" / folder,
    ):
        if (cand / "cab_benchmark_result.json").is_file() and (cand / "metric_scalars.csv").is_file():
            return cand
    return ROOT / folder


def _nd_span_mode(folder: str) -> str:
    """Return 'add' for ND/Dan-scale models and 'mult' for star/MSD-scale models."""
    add_tokens = ("xdc1", "daniel", "dan-overlay", "mixed", "roxy", "azusa", "spmrating", "companella")
    return "add" if any(tok in folder for tok in add_tokens) else "mult"


def _compute_nd_span_curve_for_dir(res_dir: Path, mode: str) -> Optional[np.ndarray]:
    """Compute per-0.1 ND rate multiplier for +1.0 ND physical difficulty gain."""
    pred_csv = res_dir / "predictions.csv"
    rc_csv = res_dir / "rate_curves.csv"
    if not pred_csv.is_file() or not rc_csv.is_file():
        return None

    xs, ys = [], []
    with pred_csv.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if (row.get("pattern") or "").strip().lower() in ("ln", "course"):
                continue
            try:
                x_val, y_val = float(row["expected"]), float(row["got"])
            except (KeyError, TypeError, ValueError):
                continue
            if math.isfinite(x_val) and math.isfinite(y_val) and (mode == "add" or y_val > 0):
                xs.append(x_val)
                ys.append(y_val)
    if len(xs) < 10:
        return None

    xs_arr = np.array(xs, dtype=float)
    ys_arr = np.array(ys, dtype=float)
    anchor_grid = np.arange(-2.5, 19.51, 0.1)
    sigma = 0.75
    anchor_vals = np.array(
        [
            float(
                np.sum(np.exp(-0.5 * ((xs_arr - g) / sigma) ** 2) * ys_arr)
                / np.sum(np.exp(-0.5 * ((xs_arr - g) / sigma) ** 2))
            )
            for g in anchor_grid
        ]
    )
    anchor_vals = np.maximum.accumulate(anchor_vals)
    anchor_fn = PchipInterpolator(anchor_grid, anchor_vals, extrapolate=False)

    curves: Dict[str, List[Tuple[float, float]]] = defaultdict(list)
    meta: Dict[str, float] = {}
    with rc_csv.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if (row.get("pattern") or "").strip().lower() in ("ln", "course"):
                continue
            key = row.get("path", "")
            try:
                meta[key] = float(row["expected"])
                curves[key].append((float(row["rate"]), float(row["difficulty"])))
            except (KeyError, TypeError, ValueError):
                continue

    sample_pts: List[Tuple[float, float]] = []
    for key, pts in curves.items():
        pts.sort(key=lambda pair: pair[0])
        d_m = meta[key]
        if d_m < -1.5 or d_m > 17.8:
            continue
        s0, s_lo, s_hi = anchor_fn(d_m), anchor_fn(d_m - 0.5), anchor_fn(d_m + 0.5)
        if not (np.isfinite(s0) and np.isfinite(s_lo) and np.isfinite(s_hi) and s_hi > s_lo):
            continue
        if mode == "mult" and not (s_lo > 0 and s0 > 0):
            continue
        rates = np.array([p[0] for p in pts], dtype=float)
        diffs = np.array([p[1] for p in pts], dtype=float)
        idx1 = int(np.argmin(np.abs(rates - 1.0)))
        if abs(rates[idx1] - 1.0) > 1e-3:
            continue
        y1 = float(diffs[idx1])
        if mode == "mult":
            if y1 <= 0:
                continue
            y_lo = y1 * (float(s_lo) / float(s0))
            y_hi = y1 * (float(s_hi) / float(s0))
        else:
            y_lo = y1 + (float(s_lo) - float(s0))
            y_hi = y1 + (float(s_hi) - float(s0))
        y_mono = np.maximum.accumulate(diffs)
        if y_lo < y_mono[0] or y_hi > y_mono[-1]:
            continue
        r_lo = float(np.interp(y_lo, y_mono, rates))
        r_hi = float(np.interp(y_hi, y_mono, rates))
        if r_lo > 0 and r_hi > r_lo:
            sample_pts.append((d_m, r_hi / r_lo))

    if not sample_pts:
        return None
    sd = np.array([p[0] for p in sample_pts], dtype=float)
    sr = np.array([p[1] for p in sample_pts], dtype=float)
    out_vals = []
    for g in ND_SPAN_GRID:
        w = np.exp(-0.5 * ((sd - g) / ND_SPAN_TAU) ** 2)
        w_sum = float(np.sum(w))
        out_vals.append(
            np.nan if w_sum < 0.5 else float(np.exp(np.sum(w * np.log(sr)) / w_sum))
        )
    return np.array(out_vals, dtype=float)


def _cum_rate_from_6(curve: Optional[np.ndarray]) -> List[Optional[float]]:
    """Integrate r(ND) from ND=6.0 in log domain outward across contiguous finite segments."""
    n = len(ND_SPAN_GRID)
    if curve is None or len(curve) != n:
        return [None] * n
    idx6 = int(np.argmin(np.abs(ND_SPAN_GRID - 6.0)))
    if not np.isfinite(curve[idx6]):
        return [None] * n
    cum_log = np.full(n, np.nan, dtype=float)
    cum_log[idx6] = 0.0
    for i in range(idx6 + 1, n):
        if np.isfinite(curve[i - 1]) and np.isfinite(curve[i]) and curve[i - 1] > 0 and curve[i] > 0:
            cum_log[i] = cum_log[i - 1] + 0.1 * 0.5 * (math.log(curve[i - 1]) + math.log(curve[i]))
        else:
            break
    for i in range(idx6 - 1, -1, -1):
        if np.isfinite(curve[i]) and np.isfinite(curve[i + 1]) and curve[i] > 0 and curve[i + 1] > 0:
            cum_log[i] = cum_log[i + 1] - 0.1 * 0.5 * (math.log(curve[i]) + math.log(curve[i + 1]))
        else:
            break
    return [round(math.exp(float(v)), 4) if np.isfinite(v) else None for v in cum_log]


def _arr_to_json(arr: Optional[np.ndarray], digits: int = 5) -> List[Optional[float]]:
    if arr is None:
        return []
    return [round(float(v), digits) if np.isfinite(v) else None for v in arr]


def build_nd_span_payload() -> Dict[str, Any]:
    """Build the 11-algorithm reference ND physical-span ensemble for the homepage."""
    members: List[Dict[str, Any]] = []
    mats: List[np.ndarray] = []
    cum_mats: List[List[Optional[float]]] = []
    for short_name, folder, mode in ND_SPAN_ENSEMBLE:
        run_dir = resolve_run_dir(folder)
        if not (run_dir / "predictions.csv").is_file():
            cand = ROOT / folder
            if (cand / "predictions.csv").is_file():
                run_dir = cand
        arr = _compute_nd_span_curve_for_dir(run_dir, mode)
        if arr is None:
            continue
        c6 = _cum_rate_from_6(arr)
        mats.append(arr)
        cum_mats.append(c6)
        members.append(
            {
                "name": short_name,
                "folder": folder,
                "curve": _arr_to_json(arr, 4),
                "cum6": c6,
            }
        )

    if not mats:
        return {"nd_grid": [float(x) for x in ND_SPAN_GRID], "members": []}

    mat = np.vstack(mats)
    cum_arr = np.array(
        [[float("nan") if v is None else float(v) for v in row] for row in cum_mats],
        dtype=float,
    )
    with np.errstate(all="ignore"):
        med = np.nanmedian(mat, axis=0)
        p25 = np.nanpercentile(mat, 25, axis=0)
        p75 = np.nanpercentile(mat, 75, axis=0)
        cum_med = np.nanmedian(cum_arr, axis=0)
        cum_p25 = np.nanpercentile(cum_arr, 25, axis=0)
        cum_p75 = np.nanpercentile(cum_arr, 75, axis=0)

    def _growth_pct(arr: np.ndarray) -> List[Optional[float]]:
        return [
            round((float(v) ** 0.1 - 1.0) * 100.0, 4) if (np.isfinite(v) and v > 0) else None
            for v in arr
        ]

    return {
        "nd_grid": [round(float(x), 1) for x in ND_SPAN_GRID],
        "median": _arr_to_json(med, 4),
        "p25": _arr_to_json(p25, 4),
        "p75": _arr_to_json(p75, 4),
        "growth01_med": _growth_pct(med),
        "growth01_p25": _growth_pct(p25),
        "growth01_p75": _growth_pct(p75),
        "cum6_med": _arr_to_json(cum_med, 4),
        "cum6_p25": _arr_to_json(cum_p25, 4),
        "cum6_p75": _arr_to_json(cum_p75, 4),
        "members": members,
    }


def _cond_entropy_order2(seq: List[int]) -> Optional[float]:
    """2nd-order conditional entropy H(X_t | X_{t-2}, X_{t-1}) in bits."""
    if len(seq) < 4:
        return None
    trigrams = Counter(zip(seq, seq[1:], seq[2:]))
    bigrams = Counter(zip(seq, seq[1:]))
    total = sum(trigrams.values())
    if total <= 0:
        return None
    h = 0.0
    for (a, b, c), cnt in trigrams.items():
        p_abc = cnt / total
        p_c_ab = cnt / bigrams[(a, b)]
        h -= p_abc * math.log2(p_c_ab)
    return h


def extract_rc_features(bm: Beatmap) -> Optional[Dict[str, float]]:
    """Compute span, active NPS, and 8s-window 2nd-order column conditional entropy."""
    objs = sorted(bm.hit_objects, key=lambda o: (o.time, o.column))
    if len(objs) < 8:
        return None

    rows: List[Tuple[int, List[int]]] = []
    cur_t = objs[0].time
    cur_cols: List[int] = []
    for o in objs:
        if o.time == cur_t:
            cur_cols.append(o.column)
        else:
            rows.append((cur_t, cur_cols))
            cur_t = o.time
            cur_cols = [o.column]
    rows.append((cur_t, cur_cols))

    spans = [max(cols) - min(cols) for _, cols in rows]
    span = float(np.mean(spans))
    chord_avg = float(np.mean([len(cols) for _, cols in rows]))

    t0, t1 = objs[0].time, objs[-1].time
    dur = max((t1 - t0) / 1000.0, 1.0)
    raw_nps = len(objs) / dur

    # Active playable NPS removes dead breaks (> 2s gaps keep 1s buffer)
    gaps = [objs[i + 1].time - objs[i].time for i in range(len(objs) - 1)]
    dead_ms = sum(g - 1000 for g in gaps if g > 2000)
    active_dur = max(dur - dead_ms / 1000.0, 1.0)
    active_nps = len(objs) / active_dur

    # 8s window mean 2nd-order column conditional entropy (bits)
    n_win = max(1, int(math.ceil((t1 - t0 + 1) / 8000.0)))
    win_cols: List[List[int]] = [[] for _ in range(n_win)]
    for o in objs:
        w = min(n_win - 1, int((o.time - t0) // 8000))
        win_cols[w].append(o.column)
    h_vals = [v for w in win_cols if (v := _cond_entropy_order2(w)) is not None]
    entropy = float(np.mean(h_vals)) if h_vals else 0.0

    n_ln = sum(1 for o in objs if o.is_ln)
    return {
        "notes": len(objs),
        "rows": len(rows),
        "dur": round(dur, 1),
        "span": span,
        "chord_avg": chord_avg,
        "raw_nps": raw_nps,
        "active_nps": active_nps,
        "entropy": entropy,
        "ln_pct": round(n_ln / len(objs) * 100.0, 1),
    }


def _mvee_2d(pts: np.ndarray, tol: float = 1e-5, max_iter: int = 400) -> Tuple[np.ndarray, np.ndarray]:
    """Khachiyan's minimum-volume enclosing ellipse (x - c)^T A (x - c) <= 1 for (N, 2) pts."""
    n = pts.shape[0]
    if n < 3:
        c = pts.mean(axis=0)
        return c, np.eye(2) * 100.0

    P = pts.T  # (2, n)
    Q = np.vstack([P, np.ones((1, n))])  # (3, n)
    u = np.full(n, 1.0 / n)

    for _ in range(max_iter):
        V = (Q * u) @ Q.T
        V_inv = np.linalg.pinv(V + 1e-12 * np.eye(3))
        M = np.einsum("ij,ik,kj->j", Q, V_inv, Q)
        j = int(np.argmax(M))
        step = (M[j] - 3.0) / (3.0 * max(M[j] - 1.0, 1e-9))
        if step <= 0 or M[j] - 3.0 < tol:
            break
        u = (1.0 - step) * u
        u[j] += step

    c = P @ u
    cov = (P * u) @ P.T - np.outer(c, c)
    A = 0.5 * np.linalg.pinv(cov + 1e-10 * np.eye(2))
    # Guarantee strict enclosure for the chosen core subset
    diff = pts - c
    max_q = float(np.max(np.einsum("ni,ij,nj->n", diff, A, diff)))
    if max_q > 1e-9:
        A = A / (max_q * 1.005)
    return c, A


def fit_80_pct_ellipse(pts: np.ndarray, fraction: float = 0.80) -> Dict[str, Any]:
    """Find a minimum-area ellipse enclosing >= 80% of 2D samples."""
    n = pts.shape[0]
    k = max(3, int(math.ceil(fraction * n)))
    if n <= 3:
        c, A = _mvee_2d(pts)
    else:
        # Fast-MCD C-steps from two robust seeds (mean/cov and median/MAD)
        best_area = float("inf")
        best_pair: Optional[Tuple[np.ndarray, np.ndarray]] = None

        med = np.median(pts, axis=0)
        mad = np.maximum(np.median(np.abs(pts - med), axis=0) * 1.4826, 1e-3)
        seeds = [
            (pts.mean(axis=0), np.cov(pts, rowvar=False) + 1e-6 * np.eye(2)),
            (med, np.diag(mad ** 2) + 1e-6 * np.eye(2)),
        ]
        for mu, cov in seeds:
            cur_mu, cur_cov = mu, cov
            for _ in range(12):
                inv_cov = np.linalg.pinv(cur_cov + 1e-8 * np.eye(2))
                diff = pts - cur_mu
                d2 = np.einsum("ni,ij,nj->n", diff, inv_cov, diff)
                idx = np.argsort(d2)[:k]
                sub = pts[idx]
                cur_mu = sub.mean(axis=0)
                cur_cov = np.cov(sub, rowvar=False) + 1e-8 * np.eye(2)
            # Final core subset from converged Mahalanobis ordering
            inv_cov = np.linalg.pinv(cur_cov + 1e-8 * np.eye(2))
            diff = pts - cur_mu
            d2 = np.einsum("ni,ij,nj->n", diff, inv_cov, diff)
            core = pts[np.argsort(d2)[:k]]
            c_try, A_try = _mvee_2d(core)
            det_a = float(np.linalg.det(A_try))
            area = math.pi / math.sqrt(max(det_a, 1e-18))
            if area < best_area:
                best_area = area
                best_pair = (c_try, A_try)
        assert best_pair is not None
        c, A = best_pair

    vals, vecs = np.linalg.eigh(A)
    # Semi-axes corresponding to eigenvectors
    rx = 1.0 / math.sqrt(max(float(vals[0]), 1e-12))
    ry = 1.0 / math.sqrt(max(float(vals[1]), 1e-12))
    angle_deg = math.degrees(math.atan2(float(vecs[1, 0]), float(vecs[0, 0])))

    diff_all = pts - c
    q_all = np.einsum("ni,ij,nj->n", diff_all, A, diff_all)
    covered = int(np.sum(q_all <= 1.0001))

    return {
        "cx": round(float(c[0]), 5),
        "cy": round(float(c[1]), 5),
        "rx": round(float(rx), 5),
        "ry": round(float(ry), 5),
        "angle_deg": round(float(angle_deg), 3),
        "covered": covered,
        "total": int(n),
    }


def _norm_relpath(raw_path: str) -> str:
    p = raw_path.replace("\\", "/").strip()
    marker = "samples/4k/"
    if marker in p:
        p = p.split(marker, 1)[1]
    return p.lstrip("./")


def load_archived_algorithms(rc_relpaths: set[str]) -> List[Dict[str, Any]]:
    """Collect archived results_*_standard algorithm score summaries and RC errors."""
    algos: List[Dict[str, Any]] = []
    for folder, display_name in ALGO_DISPLAY_MAP.items():
        res_dir = resolve_run_dir(folder)
        res_json = res_dir / "cab_benchmark_result.json"
        if not res_json.is_file():
            continue
        doc = json.loads(res_json.read_text(encoding="utf-8"))
        score_sum = doc.get("score_summary", {})
        dims = score_sum.get("dimensions", {})
        d1 = doc.get("dimension_1_accuracy", {})
        d2 = doc.get("dimension_2_rate_inversion", {})
        d3 = doc.get("dimension_3_continuity", {})
        d4 = doc.get("dimension_4_jitter", {})
        d5 = doc.get("dimension_5_short_ln", {})
        d6 = doc.get("dimension_6_speed", {})

        scalars: Dict[str, str] = {}
        sc_csv = res_dir / "metric_scalars.csv"
        if sc_csv.is_file():
            with sc_csv.open(encoding="utf-8-sig", newline="") as fp:
                for row in csv.DictReader(fp):
                    if row.get("key"):
                        scalars[row["key"]] = row.get("value", "")

        isacc: Optional[float] = None
        scp: Optional[str] = None
        if folder in SCOPE_FALLBACK:
            isacc, scp = SCOPE_FALLBACK[folder]
        else:
            for mt_cand in (res_dir.parent / "cab_multi_tier_summary.json", res_dir / "cab_multi_tier_summary.json"):
                if mt_cand.is_file():
                    mt_doc = json.loads(mt_cand.read_text(encoding="utf-8"))
                    ds_blk = mt_doc.get("declared_scope")
                    if isinstance(ds_blk, dict):
                        isa = (ds_blk.get("in_scope_accuracy") or {}).get("score")
                        if isa is not None:
                            isacc = round(float(isa), 2)
                            if folder in ("results_roxy_standard", "results_roxy_v2.0.0_standard"):
                                scp = "排除 LN；11 ≤ ND ≤ 17"
                            elif folder == "results_azusa_standard":
                                scp = "排除 LN；ND ≤ 11"
                            elif folder == "results_azusa_v1.4.0_standard":
                                scp = "排除 LN"
                            else:
                                scp = str(ds_blk.get("description") or "自定义域")
                    break

        ln_count = (d1.get("stratified_counts") or {}).get("ln")
        ln_refusing = ln_count is None or int(ln_count) == 0
        inv_freq = d2.get("inversion_frequency")
        if inv_freq is None and scalars.get("ain_inversion_frequency"):
            try:
                inv_freq = float(scalars["ain_inversion_frequency"])
            except ValueError:
                inv_freq = None
        author, repo_label, repo_url = REPO_META.get(folder, ("—", "—", ""))

        preds: Dict[str, List[float]] = {}
        pred_csv = res_dir / "predictions.csv"
        if pred_csv.is_file():
            with pred_csv.open(encoding="utf-8-sig", newline="") as fp:
                for row in csv.DictReader(fp):
                    rp = _norm_relpath(row.get("path", ""))
                    if rp not in rc_relpaths:
                        continue
                    try:
                        nd = float(row["numericdifficulty"])
                        delta = float(row["delta"])
                        if math.isfinite(nd) and math.isfinite(delta):
                            preds[rp] = [round(nd, 4), round(delta, 4)]
                    except (KeyError, TypeError, ValueError):
                        continue

        # Also extract per-chart rstar_jitter and rstar_sln from metric_inputs.csv
        rstars: Dict[str, List[Optional[float]]] = {}
        mi_csv = res_dir / "metric_inputs.csv"
        if mi_csv.is_file():
            with mi_csv.open(encoding="utf-8-sig", newline="") as fp:
                for row in csv.DictReader(fp):
                    rp = _norm_relpath(row.get("path", ""))
                    if rp not in rc_relpaths:
                        continue
                    rj = row.get("rstar_jitter", "").strip()
                    rs = row.get("rstar_sln", "").strip()
                    if rj or rs:
                        try:
                            vj = round(float(rj), 4) if rj else None
                        except ValueError:
                            vj = None
                        try:
                            vs = round(float(rs), 4) if rs else None
                        except ValueError:
                            vs = None
                        if vj is not None or vs is not None:
                            rstars[rp] = [vj, vs]

        # Extract per-chart inversion drawdown (%) from rate_curves.csv if present
        inv_drops: Dict[str, float] = {}
        rc_csv = res_dir / "rate_curves.csv"
        if rc_csv.is_file():
            curves: Dict[str, List[Tuple[float, float]]] = defaultdict(list)
            with rc_csv.open(encoding="utf-8-sig", newline="") as fp:
                for row in csv.DictReader(fp):
                    rp = _norm_relpath(row.get("path", ""))
                    if rp not in rc_relpaths:
                        continue
                    try:
                        r_val = float(row["rate"])
                        d_val = float(row["difficulty"])
                        if r_val >= 1.0 - 1e-9 and math.isfinite(d_val):
                            curves[rp].append((r_val, d_val))
                    except (KeyError, TypeError, ValueError):
                        continue
            for rp, pts in curves.items():
                if len(pts) < 2:
                    continue
                pts.sort(key=lambda x: x[0])
                vals = [pt[1] for pt in pts]
                d_min = min(0.0, min(vals))
                peak = vals[0]
                worst_drop = 0.0
                for v in vals[1:]:
                    if v > peak:
                        peak = v
                    else:
                        drop_pct = (peak - v) / max(peak - d_min, 1.0) * 100.0
                        if drop_pct > worst_drop:
                            worst_drop = drop_pct
                inv_drops[rp] = round(worst_drop, 2)

        algos.append(
            {
                "id": folder,
                "name": display_name,
                "total": score_sum.get("total_score"),
                "acc": dims.get("Ground-Truth Accuracy"),
                "ain": dims.get("Anti-Rate-Inversion"),
                "asln": dims.get("Anti-Short LN"),
                "ct": dims.get("Local Continuity"),
                "sp": dims.get("Computation Speed"),
                "aj": dims.get("Anti-Jitter"),
                "isacc": isacc,
                "scp": scp,
                "ln_refusing": ln_refusing,
                "in_readme_21": folder not in (
                    "results_azusa_standard",
                    "results_roxy_standard",
                    "results_spmrating_standard",
                    "results_mixed_v2.0.0_standard",
                    "results_mixed_v1.7.3_standard",
                    "results_roxy_v2.0.0_standard",
                    "results_roxy_v1.7.3_standard",
                    "results_azusa_v2.0.0_standard",
                    "results_azusa_v1.4.0_standard",
                    "results_dan-overlay_3.2_standard",
                    "results_dan-overlay_2.3.5_standard",
                    "results_companella_v7.3.3_standard",
                    "results_spmrating_compact_standard",
                    "results_spmrating_v1.2.0_compact_standard",
                    "results_spmrating_v1.2.0_detail_standard",
                    "results_spmrating_v1.1.1_standard",
                    "results_spmrating_v1.0.0_standard",
                    "results_spmrating_v0.4.0_standard",
                ),
                "rmse": d1.get("weighted_stratified_rmse"),
                "mae": d1.get("global_mae"),
                "rho": d1.get("spearman_rho"),
                "inv_freq": round(float(inv_freq), 5) if inv_freq is not None else None,
                "itr": d5.get("inflation_tendency_ratio"),
                "sln_rmse": d5.get("short_ln_rmse"),
                "roughness": d3.get("mean_roughness"),
                "speed_ms": d6.get("median_speed_ms_per_s") if d6.get("evaluated_count") else None,
                "jitter_rmse": d4.get("jitter_rmse"),
                "realtime": d6.get("realtime_factor"),
                "author": author,
                "repo_label": repo_label,
                "repo_url": repo_url,
                "base_name": display_name,
                "icon": ICON_META.get(folder, ""),
                "version": "",
                "version_detail": VERSION_META.get(folder, ("", ""))[1],
                "domain_profile": d1.get("domain_profile"),
                "preds": preds,
                "rstars": rstars,
                "inv_drops": inv_drops,
                "nd_span": _arr_to_json(span_arr := _compute_nd_span_curve_for_dir(res_dir, _nd_span_mode(folder)), 4),
                "nd_cum6": _cum_rate_from_6(span_arr),
            }
        )

    algos.sort(key=lambda a: (a["total"] or 0.0), reverse=True)
    return algos


def main() -> None:
    samples_root = ROOT / "samples/4k"
    csv_path = samples_root / "uuzs_bench.csv"
    ds = BenchmarkDataset.load_from_csv(csv_path)
    pm = discover_probe_manifest(csv_path)
    probe_pert = set(pm.perturbation_paths) if pm else set()

    rc_samples = [
        s
        for s in ds.samples
        if s.pattern in RC_PATTERNS and not s.is_course and not s.is_ln
    ]

    raw_rows: List[Dict[str, Any]] = []
    for s in rc_samples:
        bm = Beatmap.parse(s.file_path)
        feat = extract_rc_features(bm)
        if not feat:
            continue
        rel = resolve_sample_relpath(s, samples_root)
        raw_rows.append(
            {
                "path": rel,
                "name": s.name,
                "pattern": s.pattern,
                "sub_pattern": s.sub_pattern or s.pattern,
                "expected": round(float(s.expected), 3),
                "in_probe": rel in probe_pert,
                **feat,
            }
        )

    # Compute relative density against Gaussian-smoothed ND peers from the OTHER 3 patterns
    for item in raw_rows:
        p = item["pattern"]
        e = item["expected"]
        w_sum, vw_sum = 0.0, 0.0
        for peer in raw_rows:
            if peer["pattern"] == p:
                continue
            w = math.exp(-0.5 * ((peer["expected"] - e) / 0.65) ** 2)
            w_sum += w
            vw_sum += w * peer["active_nps"]
        base_nps = vw_sum / w_sum if w_sum > 0 else item["active_nps"]
        item["rel_density"] = round(item["active_nps"] / max(base_nps, 1e-6), 4)
        item["span"] = round(item["span"], 4)
        item["entropy"] = round(item["entropy"], 4)
        item["active_nps"] = round(item["active_nps"], 2)
        item["raw_nps"] = round(item["raw_nps"], 2)
        item["chord_avg"] = round(item["chord_avg"], 2)

    ellipses_density: Dict[str, Any] = {}
    ellipses_entropy: Dict[str, Any] = {}
    summary_stats: Dict[str, Any] = {}
    for pat in RC_PATTERNS:
        sub = [r for r in raw_rows if r["pattern"] == pat]
        pts_d = np.array([[r["span"], r["rel_density"]] for r in sub], dtype=float)
        pts_e = np.array([[r["span"], r["entropy"]] for r in sub], dtype=float)
        ellipses_density[pat] = fit_80_pct_ellipse(pts_d, fraction=0.80)
        ellipses_entropy[pat] = fit_80_pct_ellipse(pts_e, fraction=0.80)
        summary_stats[pat] = {
            "count": len(sub),
            "probe_count": sum(1 for r in sub if r["in_probe"]),
            "span_med": round(float(np.median(pts_d[:, 0])), 3),
            "rel_density_med": round(float(np.median(pts_d[:, 1])), 3),
            "entropy_med": round(float(np.median(pts_e[:, 1])), 3),
        }

    rc_paths = {r["path"] for r in raw_rows}
    algos = load_archived_algorithms(rc_paths)
    nd_span_payload = build_nd_span_payload()

    out = {
        "meta": {
            "total_rc": len(raw_rows),
            "total_probe_rc": sum(1 for r in raw_rows if r["in_probe"]),
            "nd_min": round(min(r["expected"] for r in raw_rows), 2),
            "nd_max": round(max(r["expected"] for r in raw_rows), 2),
            "patterns": list(RC_PATTERNS),
            "summary": summary_stats,
        },
        "ellipses": {
            "density": ellipses_density,
            "entropy": ellipses_entropy,
        },
        "nd_span": nd_span_payload,
        "charts": raw_rows,
        "algorithms": algos,
    }

    site_dir = ROOT / "site"
    site_dir.mkdir(parents=True, exist_ok=True)
    out_file = site_dir / "data.json"
    out_file.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {out_file} ({out_file.stat().st_size / 1024:.1f} KB) | RC={len(raw_rows)} | algos={len(algos)}")
    for pat in RC_PATTERNS:
        st = summary_stats[pat]
        ed = ellipses_density[pat]
        ee = ellipses_entropy[pat]
        print(
            f"  {pat:8s}: n={st['count']:3d} (probe={st['probe_count']:2d}) | "
            f"span={st['span_med']:.3f} | rel_dens={st['rel_density_med']:.3f} (cov {ed['covered']}/{ed['total']}) | "
            f"H={st['entropy_med']:.3f} (cov {ee['covered']}/{ee['total']})"
        )


if __name__ == "__main__":
    main()
