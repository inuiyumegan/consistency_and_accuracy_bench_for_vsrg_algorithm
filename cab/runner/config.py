"""Configuration definitions for CAB-VA Benchmark Runner."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Sequence, Tuple


# ---------------------------------------------------------------------------
# Named domain-filter presets -- **DEBUG / DIAGNOSTIC USE ONLY**.
#
# A preset is a *named bundle* of dataset filter knobs.  Each entry declares the
# filter keys it wants to set; explicit CLI arguments always win over the preset
# (see BenchConfig.create).  Adding a new preset means adding one entry here --
# nothing else in the codebase hard-codes preset names any more.
#
# .. warning::
#    A preset genuinely *shrinks the dataset*, so every headline metric -- the
#    CAB score, all six dimensions -- is computed over a different population
#    than a normal run.  Scores produced under a preset are therefore NOT
#    comparable with the published leaderboard and must never be reported as
#    such.
#
#    The public way for an algorithm to say "I only target this slice" is
#    ``--declare-scope`` (see ``cab.metrics.abstention``): it leaves every
#    headline metric on the full dataset and merely adds a secondary, clearly
#    labelled in-scope Accuracy reading.  Presets exist for maintainer
#    experiments -- e.g. "how does this algorithm behave if I only give it the
#    slice it claims to target?" -- not for scoring.
#
# Supported keys per preset:
#   patterns          : include only these pattern labels
#   exclude_patterns  : drop these pattern labels
#   min_expected      : lower ND bound (inclusive)
#   max_expected      : upper ND bound (inclusive)
#   description       : human-readable one-liner
# ---------------------------------------------------------------------------
FILTER_PRESETS: dict[str, dict] = {
    "daniel": {
        "exclude_patterns": ["ln"],
        "min_expected": 10.5,
        "max_expected": 18.5,
        "description": "DEBUG: Daniel-claimed domain, non-LN ND [10.5, 18.5] (not leaderboard-comparable)",
    },
}

# Keys a preset may carry that map directly onto BenchConfig fields.
_PRESET_FILTER_KEYS: tuple[str, ...] = (
    "patterns",
    "exclude_patterns",
    "min_expected",
    "max_expected",
)


def get_filter_preset(name: str) -> dict:
    """Return the preset definition for *name* (case-insensitive).

    Raises ValueError with the list of known presets when *name* is unknown.
    """
    key = (name or "").lower().strip()
    if key not in FILTER_PRESETS:
        known = ", ".join(sorted(FILTER_PRESETS)) or "<none>"
        raise ValueError(f"Unknown filter preset {name!r}. Known presets: {known}")
    return FILTER_PRESETS[key]


def preset_excludes_pattern(name: str, pattern: str) -> bool:
    """True if preset *name* excludes *pattern* (case-insensitive substring)."""
    preset = get_filter_preset(name)
    target = pattern.lower()
    for pat in preset.get("exclude_patterns") or ():
        if target in str(pat).lower():
            return True
    return False


@dataclass(frozen=True)
class TierDefinition:
    """Specification for a difficulty evaluation tier."""

    tier_id: str
    name: str
    dir_name: str
    min_val: float
    max_val: float
    min_inclusive: bool = True
    max_inclusive: bool = True
    description: str = ""

    def contains(self, value: float) -> bool:
        """Return whether ``value`` (expected ND) falls within this tier."""
        val = float(value)
        if self.min_val != -float("inf"):
            min_ok = (val >= self.min_val) if self.min_inclusive else (val > self.min_val)
        else:
            min_ok = True
        if self.max_val != float("inf"):
            max_ok = (val <= self.max_val) if self.max_inclusive else (val < self.max_val)
        else:
            max_ok = True
        return min_ok and max_ok


TIER_ALL = "all"
TIER_NUMBER = "number"
TIER_GREEK = "greek"
TIER_INHUMAN = "inhuman"

TIER_DEFINITIONS: dict[str, TierDefinition] = {
    TIER_ALL: TierDefinition(
        tier_id="all",
        name="全域段 (All Range)",
        dir_name="all",
        min_val=-2.5,
        max_val=float("inf"),
        min_inclusive=True,
        max_inclusive=True,
        description="全难度区间全量测试 (>= -2.5)，反映算法综合实力与通用性",
    ),
    TIER_NUMBER: TierDefinition(
        tier_id="number",
        name="数字段 (Number Dan)",
        dir_name="number_dan",
        min_val=-2.5,
        max_val=10.5,
        min_inclusive=True,
        max_inclusive=False,  # [-2.5, 10.5)
        description="Intro 1~3 至 10th Dan ([-2.5, 10.5))，考察中低难度的渐进性与密集度感知",
    ),
    TIER_GREEK: TierDefinition(
        tier_id="greek",
        name="字母段 (Greek Dan)",
        dir_name="greek_dan",
        min_val=10.5,
        max_val=15.5,
        min_inclusive=True,
        max_inclusive=True,  # [10.5, 15.5]
        description="Alpha (11.0) 至 Epsilon (15.0) ([10.5, 15.5])，竞技与段位考试的核心高难区间",
    ),
    TIER_INHUMAN: TierDefinition(
        tier_id="inhuman",
        name="非人类段 (Inhuman Dan)",
        dir_name="inhuman_dan",
        min_val=15.5,
        max_val=float("inf"),
        min_inclusive=False,  # > 15.5
        max_inclusive=True,
        description="Zeta (16.0) 至 Theta/Kappa (18+) (> 15.5)，超高速超极限外推稳定性",
    ),
}

DEFAULT_TIERS = (TIER_ALL, TIER_NUMBER, TIER_GREEK, TIER_INHUMAN)
DEFAULT_RATE_MAX_GREEK: float = 1.50
DEFAULT_RATE_MAX_INHUMAN: float = 1.25


@dataclass(frozen=True)
class TierRatePolicy:
    """Rate-sweep ceiling and AIN/CT eligibility for one difficulty tier."""

    tier_id: str
    rate_max: float
    evaluate_dynamic_rates: bool


def resolve_tier_rate_policy(
    expected_nd: float,
    *,
    rate_min: float = 1.0,
    rate_max: float = 2.00,
    rate_max_greek: float = DEFAULT_RATE_MAX_GREEK,
    rate_max_inhuman: float = DEFAULT_RATE_MAX_INHUMAN,
    tier_rate_bounds: bool = True,
) -> TierRatePolicy:
    """Return the clock-rate ceiling and AIN/CT eligibility for a chart's ND tier."""
    full_max = float(rate_max)
    if not tier_rate_bounds:
        return TierRatePolicy(tier_id=TIER_ALL, rate_max=full_max, evaluate_dynamic_rates=True)

    nd = float(expected_nd)
    floor_cap = float(rate_min)
    if TIER_DEFINITIONS[TIER_INHUMAN].contains(nd):
        cap = max(floor_cap, min(full_max, float(rate_max_inhuman)))
        return TierRatePolicy(tier_id=TIER_INHUMAN, rate_max=cap, evaluate_dynamic_rates=False)
    if TIER_DEFINITIONS[TIER_GREEK].contains(nd):
        cap = max(floor_cap, min(full_max, float(rate_max_greek)))
        return TierRatePolicy(tier_id=TIER_GREEK, rate_max=cap, evaluate_dynamic_rates=True)
    return TierRatePolicy(tier_id=TIER_NUMBER, rate_max=full_max, evaluate_dynamic_rates=True)


def filter_dynamic_rate_curves(
    rate_curves: Mapping[str, Sequence[Tuple[float, float]]],
    expected_by_name: Mapping[str, float],
    *,
    rate_min: float = 1.0,
    rate_max: float = 2.00,
    rate_max_greek: float = DEFAULT_RATE_MAX_GREEK,
    rate_max_inhuman: float = DEFAULT_RATE_MAX_INHUMAN,
    tier_rate_bounds: bool = True,
) -> Dict[str, List[Tuple[float, float]]]:
    """Filter ``rate_curves`` to the tier-bounded AIN/CT evaluation domain."""
    if not tier_rate_bounds:
        return {name: list(pts) for name, pts in rate_curves.items()}

    filtered: Dict[str, List[Tuple[float, float]]] = {}
    for name, pts in rate_curves.items():
        exp = expected_by_name.get(name)
        if exp is None:
            filtered[name] = list(pts)
            continue
        policy = resolve_tier_rate_policy(
            exp,
            rate_min=rate_min,
            rate_max=rate_max,
            rate_max_greek=rate_max_greek,
            rate_max_inhuman=rate_max_inhuman,
            tier_rate_bounds=True,
        )
        if not policy.evaluate_dynamic_rates:
            continue
        kept = [(float(r), float(d)) for r, d in pts if float(r) <= policy.rate_max + 1e-6]
        if kept:
            filtered[name] = kept
    return filtered


@dataclass
class BenchConfig:
    """Benchmark execution configuration."""

    mode: str = "standard"  # 'quick', 'standard', 'full'
    csv_path: str = "samples/4k/uuzs_bench.csv"
    samples_root: Optional[str] = None
    scale_type: str = "auto"  # 'nd', 'non-nd', 'auto'
    #: Worker processes.  Deliberately small by default: each worker keeps a
    #: persistent algorithm server alive at 250-300 MB, so the old
    #: ``min(24, cpu_count)`` default was a guaranteed OOM on a 16 GB machine
    #:.  Override with ``--workers`` when you have headroom.
    workers: int = 4
    seed: int = 42
    #: Per-task wall-clock budget.  A worker killed by the OOM killer never
    #: returns its result, and ``Pool.map`` then waits forever; every mapped
    #: call goes through ``BenchmarkSuite._map`` which enforces this budget and
    #: terminates the pool instead of hanging.
    task_timeout_seconds: float = 300.0

    # Tier mode: 'multi' (default, runs all 4 tiers), or specific tier ('all', 'number', 'greek', 'inhuman')
    tier_mode: str = "multi"

    # Rate Scaling Parameters
    #
    # The sweep starts at true 1.0x (the unscaled map): on the 856-chart batch
    # ~63% of the worst-case drawdowns peak at the very first step, so this
    # origin anchor is what makes "drops the moment you speed it up" visible.
    rate_min: float = 1.0
    rate_max: float = 2.00
    rate_max_greek: float = DEFAULT_RATE_MAX_GREEK
    rate_max_inhuman: float = DEFAULT_RATE_MAX_INHUMAN
    tier_rate_bounds: bool = True
    # Sub-unity probe points (rate_floor .. rate_min) are sampled so that a
    # "which rate would reproduce this reading" inversion (r*) can be solved by
    # interpolation instead of linear extrapolation.  AIN/CT themselves never
    # consume points below rate_min -- see min_rate in the metric evaluators.
    rate_floor: float = 0.90
    # Only used by the *uniform* sweep (quick / full).  Standard runs the
    # adaptive two-phase grid instead: a fixed 0.1 coarse ladder refined at
    # min(rate_step, rate_refine_step) = 0.02, which makes 0.05 inert there.
    rate_step: float = 0.05  # Quick: 0.10; Full: 0.01

    # Adaptive two-phase rate sweep: coarse scan (step=0.1) + refinement on suspicious
    # maps/intervals (effective step = min(rate_step, rate_refine_step)).
    adaptive_rate: bool = True
    rate_refine_step: float = 0.02

    # Speed dimension: dedicated serial probe on the community dan courses
    # (33 marathons, 405-727 s).  Keeps SP independent of the worker count and
    # removes short-chart timing noise; see _is_speed_probe in suite.py.
    speed_probe: bool = True

    # Jitter Parameters
    jitter_sigma: float = 8.0
    jitter_max: float = 15.0

    # Short LN Parameters
    short_ln_min_dur: int = 20
    short_ln_max_dur: int = 100

    # Sampling Limits
    # None = process all matching samples in dataset
    sample_limit_accuracy: Optional[int] = None
    sample_limit_perturbation: Optional[int] = None
    probe_manifest: Optional[str] = None
    use_probe_manifest: bool = True

    # Sample Filtering & Domain Slicing (for debugging & targeted scope testing)
    patterns: Optional[Sequence[str]] = None
    exclude_patterns: Optional[Sequence[str]] = None
    min_expected: Optional[float] = None
    max_expected: Optional[float] = None
    name_filter: Optional[str] = None
    filter_preset: Optional[str] = None

    # Output directory
    output_dir: str = "results"

    # Speed-dimension (SP) provenance override.
    # When set to a results directory (e.g. "results_sunny_standard"), the
    # computation-speed dimension is NOT measured from the current run; instead
    # the SpeedResult is loaded from that directory's cab_benchmark_result.json.
    # Used by fast drop-in replacements (sunny-rs) so that the SP score keeps
    # reflecting the ORIGINAL algorithm's real-world speed rather than the
    # accelerated surrogate's. Applies to the "all" tier and is rescaled per
    # sub-tier from the same source when available.
    sp_source: Optional[str] = None

    # Declared difficulty scope ("what this algorithm does not attempt").
    # Parsed from repeatable ``--declare-scope`` CLI arguments. A declaration
    # NEVER changes the headline metrics -- those always span the full dataset.
    # It only adds a secondary, in-scope Accuracy reading (with its own anchors)
    # plus a human-readable scope description to the report.
    scope_declarations: Sequence = field(default_factory=tuple)

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        """Reject configurations that would hang or exhaust the machine.

        These were all silent before: ``--workers 0`` crashed deep inside the
        pool, ``--rate-step 0`` looped forever in the rate-grid builder, and an
        inverted rate window produced an empty grid.
        """
        try:
            workers = int(self.workers)
        except (TypeError, ValueError):
            raise ValueError(f"workers must be an integer, got {self.workers!r}") from None
        if not 1 <= workers <= 64:
            raise ValueError(
                f"workers must be between 1 and 64, got {workers}. Each worker keeps a "
                "300 MB algorithm server alive; 4 is the recommended value."
            )
        self.workers = workers

        if float(self.task_timeout_seconds) <= 0:
            raise ValueError(
                f"task_timeout_seconds must be positive, got {self.task_timeout_seconds}"
            )

        if (self.mode or "").lower() not in ("quick", "standard", "full"):
            raise ValueError(f"mode must be quick/standard/full, got {self.mode!r}")

        if not (0.0 < float(self.rate_step) <= 0.5):
            raise ValueError(
                f"rate_step must be in (0, 0.5], got {self.rate_step} (a zero step hangs the grid loop)"
            )
        if float(self.rate_min) <= 0 or float(self.rate_max) <= 0:
            raise ValueError("rate bounds must be positive")
        if float(self.rate_min) >= float(self.rate_max):
            raise ValueError(
                f"rate_min ({self.rate_min}) must be lower than rate_max ({self.rate_max})"
            )
        if not (0.0 < float(self.rate_floor) <= float(self.rate_min)):
            raise ValueError(
                f"rate_floor ({self.rate_floor}) must be in (0, rate_min={self.rate_min}]"
            )
        if float(self.rate_max_greek) <= 0 or float(self.rate_max_inhuman) <= 0:
            raise ValueError("tier rate caps must be positive")

    def get_tier_list(self) -> list[TierDefinition]:
        """Return the list of TierDefinitions to evaluate."""
        mode = (self.tier_mode or "multi").lower().strip()
        if mode in ("multi", "all-tiers", "4-tiers"):
            return [TIER_DEFINITIONS[t] for t in DEFAULT_TIERS]
        if mode in ("number", "number_dan", "regular"):
            return [TIER_DEFINITIONS[TIER_NUMBER]]
        if mode in ("greek", "greek_dan"):
            return [TIER_DEFINITIONS[TIER_GREEK]]
        if mode in ("inhuman", "inhuman_dan"):
            return [TIER_DEFINITIONS[TIER_INHUMAN]]
        if mode in ("all", "all_range", "full"):
            return [TIER_DEFINITIONS[TIER_ALL]]
        return [TIER_DEFINITIONS[t] for t in DEFAULT_TIERS]

    def has_filters(self) -> bool:
        """Check if any dataset filters are active."""
        return any(
            [
                self.patterns is not None,
                self.exclude_patterns is not None,
                self.min_expected is not None,
                self.max_expected is not None,
                self.name_filter is not None,
                self.filter_preset is not None,
            ]
        )

    def get_filter_summary(self) -> str:
        """Return a human-readable summary of active dataset filters."""
        if not self.has_filters():
            return "None (Full Dataset)"

        parts: list[str] = []
        if self.filter_preset:
            parts.append(f"Preset: {self.filter_preset}")
        if self.patterns:
            parts.append(f"Include: {','.join(self.patterns)}")
        if self.exclude_patterns:
            parts.append(f"Exclude: {','.join(self.exclude_patterns)}")
        if self.min_expected is not None and self.max_expected is not None:
            parts.append(f"Difficulty: [{self.min_expected:.1f}, {self.max_expected:.1f}]")
        elif self.min_expected is not None:
            parts.append(f"Difficulty: >= {self.min_expected:.1f}")
        elif self.max_expected is not None:
            parts.append(f"Difficulty: <= {self.max_expected:.1f}")
        if self.name_filter:
            parts.append(f"Name ~ '{self.name_filter}'")

        return "; ".join(parts)

    @classmethod
    def create(cls, mode: str = "standard", **kwargs) -> BenchConfig:
        """Create configuration preset for quick, standard, or full benchmark."""
        cfg = cls(mode=mode)
        if mode == "quick":
            cfg.rate_step = 0.10
            cfg.sample_limit_accuracy = 120
            cfg.sample_limit_perturbation = 40
            cfg.adaptive_rate = False  # quick stays on the plain uniform grid
        elif mode == "standard":
            cfg.rate_step = 0.05  # refinement resolution for suspicious intervals
            cfg.sample_limit_accuracy = None  # Full manifest, no accuracy cap
            cfg.sample_limit_perturbation = 300  # Stratified perturbation subset (was: full dataset)
            cfg.adaptive_rate = True  # coarse 0.1 sweep + 0.02 refinement on suspicious maps
        elif mode == "full":
            cfg.rate_step = 0.01  # Exact 100 micro-rate steps per Section 3.2
            cfg.sample_limit_accuracy = None
            cfg.sample_limit_perturbation = None  # full keeps every perturbation map
            cfg.adaptive_rate = True

        # Apply domain-filter preset if requested.  Explicit kwargs always win.
        preset_name = kwargs.get("filter_preset")
        if preset_name:
            preset = get_filter_preset(preset_name)  # validates the name
            cfg.filter_preset = preset_name.lower().strip()
            for key in _PRESET_FILTER_KEYS:
                if key in preset and kwargs.get(key) is None:
                    setattr(cfg, key, preset[key])

        for k, v in kwargs.items():
            if hasattr(cfg, k) and v is not None:
                setattr(cfg, k, v)

        # Attributes are assigned *after* construction, so __post_init__ saw the
        # defaults only.  Validate the final object.
        cfg.validate()
        return cfg
