"""Guard: the recompute tool must share the metric module's weight table.

The per-pattern weights behind the balanced stratified RMSE are a single
source of truth in ``cab.metrics.accuracy``.  ``tools/recompute_scores.py``
recomputes scores offline after an ACC-metric change, and it is only correct
as long as it *imports* that table rather than restating it.  The main repo
cannot host this check any more (the tool moved here), so it lives here,
next to the tool it guards.

Requires the main repo's ``cab`` package one directory up -- i.e. run these
tests from ``<repo>/selfcheck/``, not from a standalone clone.
"""

import sys
import unittest
from pathlib import Path

SELFCHECK = Path(__file__).resolve().parent.parent
REPO_ROOT = SELFCHECK.parent
sys.path.insert(0, str(REPO_ROOT / "tools"))
sys.path.insert(0, str(REPO_ROOT))


class TestRecomputeToolSharesWeightTable(unittest.TestCase):
    def test_tool_imports_the_same_table(self):
        """The recompute tool must *import* the weights, not restate them."""
        import recompute_scores as rc
        from cab.metrics.accuracy import (
            PATTERN_WEIGHTS,
            DEFAULT_PATTERN_WEIGHT,
            balanced_stratified_rmse,
        )

        self.assertIs(rc.PATTERN_WEIGHTS, PATTERN_WEIGHTS)
        self.assertEqual(rc.DEFAULT_PATTERN_WEIGHT, DEFAULT_PATTERN_WEIGHT)
        self.assertIs(
            rc.recompute_weighted_stratified_rmse, balanced_stratified_rmse
        )


if __name__ == "__main__":
    unittest.main()
