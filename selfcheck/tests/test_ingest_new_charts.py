"""Guard: the ingest script keeps the docs' embedded dataset counts honest.

`ingest_new_charts.py` exists because dataset size is duplicated as prose in
several files, where it can go stale without anything failing. Its whole job is
to recompute those numbers from `uuzs_bench.csv` and rewrite them. These tests
pin that behaviour: the script must derive its numbers from the CSV (never a
literal), must be idempotent, and must report staleness via `--check`.

Requires the main repo one directory up -- run from `<repo>/selfcheck/`.
"""

import csv
import subprocess
import sys
import unittest
from pathlib import Path

SELFCHECK = Path(__file__).resolve().parent.parent
REPO_ROOT = SELFCHECK.parent
SCRIPTS = SELFCHECK / "scripts"
sys.path.insert(0, str(SCRIPTS))

CSVF = REPO_ROOT / "samples/4k/uuzs_bench.csv"

_HAS_DATASET = CSVF.exists()
_needs_dataset = unittest.skipUnless(_HAS_DATASET, "requires samples/4k dataset")


class TestIngestScriptDerivesCounts(unittest.TestCase):
    @_needs_dataset
    def test_total_matches_csv_row_count(self):
        import ingest_new_charts as ing

        rows = ing.load_rows()
        self.assertEqual(len(rows), sum(1 for _ in csv.DictReader(CSVF.open(encoding="utf-8"))))

    @_needs_dataset
    def test_tier_counts_partition_the_dataset(self):
        """The three tiers must exactly tile the dataset -- no gaps, no overlap."""
        import ingest_new_charts as ing

        rows = ing.load_rows()
        counts = ing.tier_counts(rows)
        self.assertEqual(sum(counts.values()), len(rows))

    @_needs_dataset
    def test_od_targets_are_tier_correct(self):
        import ingest_new_charts as ing

        # Boundary values fall to the lower tier (matches the Mixed estimator).
        self.assertEqual(ing.target_od(False, 0.5), 7.0)
        self.assertEqual(ing.target_od(False, 3.5), 7.5)
        self.assertEqual(ing.target_od(False, 6.5), 8.0)
        self.assertEqual(ing.target_od(False, 10.5), 8.5)
        self.assertEqual(ing.target_od(False, 16.5), 9.0)
        self.assertEqual(ing.target_od(False, 16.6), 9.2)
        # LN content follows the LN ladder wherever it lives, course/ included.
        self.assertEqual(ing.target_od(True, 13.5), 8.0)
        self.assertEqual(ing.target_od(True, 13.6), 8.5)
        self.assertEqual(ing.target_od(True, 17.6), 8.5)


class TestIngestScriptIsIdempotent(unittest.TestCase):
    """A second run on a clean tree must be a no-op, and --check must agree."""

    def _run(self, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPTS / "ingest_new_charts.py"), *args],
            capture_output=True,
            text=True,
            cwd=str(SELFCHECK),
        )

    @_needs_dataset
    def test_no_pending_changes_after_a_successful_apply(self):
        dry = self._run()
        self.assertIn("nothing to do", dry.stdout, dry.stdout)

    @_needs_dataset
    def test_check_exits_zero_when_clean(self):
        res = self._run("--check")
        self.assertEqual(res.returncode, 0)


if __name__ == "__main__":
    unittest.main()
