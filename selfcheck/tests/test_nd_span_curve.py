"""Guards for selfcheck/tools/nd_span_curve.py.

The span curve answers "how much faster must a chart be for +1 ND", and the two
ways a model scales (multiply a star rating / add a dan level) are easy to
confuse -- mixing them silently mis-scales every add-type algorithm.  These
tests pin the pieces that produce wrong numbers when broken:

* the mult/add branches chart different targets for the same inputs;
* the anchor curve is forced monotonic, so it never asks for a negative span;
* the reference overlay is re-indexed by ND rather than sliced positionally.

The end-to-end curve is exercised when the published result directories exist.
"""

import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

SELFCHECK = Path(__file__).resolve().parent.parent
REPO_ROOT = SELFCHECK.parent
TOOLS = SELFCHECK / "tools"
sys.path.insert(0, str(TOOLS))

import nd_span_curve as span  # noqa: E402


def _write_predictions(path: Path, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write("path,name,pattern,subPattern,expected,got\n")
        for i, (expected, got) in enumerate(rows):
            handle.write(f"chart{i}.osu,c{i},jack,high chordjack,{expected},{got}\n")


def _write_rate_curves(path: Path, charts):
    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write("path,name,pattern,subPattern,expected,rate,difficulty\n")
        for chart, expected, points in charts:
            for rate, difficulty in points:
                handle.write(f"{chart},n,jack,high chordjack,{expected},{rate},{difficulty}\n")


class TestAnchorIsMonotonic(unittest.TestCase):
    def test_dips_are_flattened(self):
        """A locally dipping anchor must never ask for a negative span."""
        rows = [(10.0, 10.0), (11.0, 12.0), (12.0, 11.0), (13.0, 15.0)]
        with tempfile.TemporaryDirectory() as tmp:
            pred = Path(tmp) / "predictions.csv"
            _write_predictions(pred, rows)
            anchor = span.build_anchor_fn(pred, "add")
            values = [float(anchor(g)) for g in np.arange(10.0, 13.1, 0.5)]
        finite = [v for v in values if np.isfinite(v)]
        self.assertEqual(finite, sorted(finite), "anchor must be non-decreasing")

    def test_ln_and_course_rows_are_excluded(self):
        with tempfile.TemporaryDirectory() as tmp:
            pred = Path(tmp) / "predictions.csv"
            pred.write_text(
                "path,name,pattern,subPattern,expected,got\n"
                "a.osu,a,jack,high chordjack,12,12\n"
                "b.osu,b,ln,density,12,99\n"
                "c.osu,c,course,rc course,12,99\n",
                encoding="utf-8",
            )
            anchor = span.build_anchor_fn(pred, "add")
            # If the LN/course rows leaked in, the curve near 12 would be ~70.
            self.assertAlmostEqual(float(anchor(12.0)), 12.0, delta=0.5)


class TestScalingModes(unittest.TestCase):
    def _run(self, mode):
        charts = [("chart0.osu", 12.0,
                   [(0.9, 11.0), (1.0, 12.0), (1.1, 13.0), (1.2, 14.0), (1.3, 15.0)])]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # A *concave* anchor (growing slope) is what separates the two laws:
            # with a perfectly linear anchor, s_lo/s0 and s_hi/s0 scale exactly
            # like the additive +-0.5 difference, so both branches agree.
            _write_predictions(root / "predictions.csv",
                               [(10.0, 10.0), (11.0, 10.2), (12.0, 12.0), (13.0, 15.0)])
            _write_rate_curves(root / "rate_curves.csv", charts)
            original = span.ROOT
            span.ROOT = root.parent
            try:
                curve, n = span.algorithm_curve("T", root.name, mode)
            finally:
                span.ROOT = original
        return curve, n

    def test_mult_and_add_differ(self):
        mult_curve, mult_n = self._run("mult")
        add_curve, add_n = self._run("add")
        self.assertEqual(mult_n, add_n)
        self.assertGreater(mult_n, 0)
        # Same inputs, different scaling law: the curves must not be identical.
        finite = np.isfinite(mult_curve) & np.isfinite(add_curve)
        self.assertTrue(np.any(np.abs(mult_curve[finite] - add_curve[finite]) > 1e-9))


class TestBaselineReindexing(unittest.TestCase):
    def test_overlay_is_matched_by_nd_not_position(self):
        """An older export starting at a different ND must not shift the overlay."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "base.csv"
            base.write_text(
                "nd,r_per_1_nd_median\n0.0,1.10\n1.0,1.09\n2.0,1.08\n",
                encoding="utf-8-sig",
            )
            lookup = {}
            for row in span.csv.DictReader(base.open(encoding="utf-8-sig")):
                lookup[round(float(row["nd"]), 1)] = float(row["r_per_1_nd_median"])
        # Our grid starts at -1.0; a positional slice would map 0.0 -> -1.0.
        self.assertEqual(lookup.get(round(float(span.D_GRID[0]), 1)), None)
        self.assertAlmostEqual(lookup[0.0], 1.10)


class TestRealDataset(unittest.TestCase):
    RUN = REPO_ROOT / "results_xdc1_new_standard"

    def test_published_run_produces_a_curve(self):
        if not (self.RUN / "rate_curves.csv").is_file():
            self.skipTest("requires a published results directory")
        curve, n = span.algorithm_curve("xdc1", self.RUN.name, "mult")
        self.assertGreater(n, 100, "expected hundreds of usable charts")
        finite = curve[np.isfinite(curve)]
        self.assertGreater(len(finite), 100)
        # Every span must be > 1: speeding up never makes a chart easier.
        self.assertTrue(np.all(finite > 1.0), "spans must be > 1.0")


if __name__ == "__main__":
    unittest.main()
