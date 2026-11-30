"""Guards for selfcheck/tools/audit_bench_csv.py and compare_external_bench.py.

Both tools exist because a hand-edited manifest drifts silently. These tests
pin the two properties that make them trustworthy:

* the audit re-derives from the files rather than trusting the CSV, so a
  deliberately corrupted row must be reported;
* the external comparison matches on note content, so a renamed copy of the
  same chart must NOT be reported as missing.

Requires the main repo one directory up -- run from '<repo>/selfcheck/'.
"""

import csv
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

SELFCHECK = Path(__file__).resolve().parent.parent
REPO_ROOT = SELFCHECK.parent
TOOLS = SELFCHECK / "tools"
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(REPO_ROOT))

SAMPLES = REPO_ROOT / "samples/4k"
CSVF = SAMPLES / "uuzs_bench.csv"

_HAS_DATASET = CSVF.exists() and any(SAMPLES.rglob("*.osu"))
_needs_dataset = unittest.skipUnless(_HAS_DATASET, "requires samples/4k dataset")


class TestAuditRecomputesFromFiles(unittest.TestCase):
    @_needs_dataset
    def test_clean_row_reports_nothing_hard(self):
        import audit_bench_csv as audit

        rows = audit.read_csv(CSVF)
        meta = audit.load_metadata_module()
        # A single row, audited in isolation, must be clean. The whole-table
        # run may still have pre-existing findings; this pins the mechanism.
        clean = next(r for r in rows if r.get("pattern") == "tech"
                     and "-" not in (r.get("key_count") or ""))
        result = audit.check_rows([clean], meta, min_segment=50)
        self.assertEqual(result.hard(), [], "unexpected hard findings on a clean row")

    @_needs_dataset
    def test_corrupted_key_count_is_hard(self):
        import audit_bench_csv as audit

        rows = audit.read_csv(CSVF)
        meta = audit.load_metadata_module()
        row = dict(rows[0])
        row["key_count"] = "1"
        result = audit.check_rows([row], meta, min_segment=50)
        checks = {f.check for f in result.hard()}
        self.assertIn("key_count_total", checks)

    @_needs_dataset
    def test_corrupted_length_is_hard(self):
        import audit_bench_csv as audit

        rows = audit.read_csv(CSVF)
        meta = audit.load_metadata_module()
        row = dict(rows[0])
        row["length"] = "999999"
        result = audit.check_rows([row], meta, min_segment=50)
        checks = {f.check for f in result.hard()}
        self.assertIn("length", checks)

    def test_subpattern_typo_is_flagged_soft(self):
        import audit_bench_csv as audit

        self.assertEqual(audit.SUBPATTERN_TYPOS.get("staricase"), "staircase")
        # 'staricase' is not in the speed vocabulary either, so both the typo
        # table and the vocabulary check would catch it.
        self.assertNotIn("staricase", audit.KNOWN_SUBPATTERNS["speed"])

    def test_rate_suffix_parser(self):
        import audit_bench_csv as audit

        match = audit.RATE_SUFFIX.search("Karma x1.35")
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), "1.35")
        self.assertIsNone(audit.RATE_SUFFIX.search("Karma"))


class TestExternalComparisonMatchesOnContent(unittest.TestCase):
    def test_renamed_copy_has_the_same_fingerprint(self):
        import compare_external_bench as compare

        if not _HAS_DATASET:
            self.skipTest("requires samples/4k dataset")
        source = next(SAMPLES.rglob("*.osu"))
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "totally different name (someone else).osu"
            shutil.copy2(source, copy)
            self.assertEqual(
                compare.fingerprint(source), compare.fingerprint(copy),
                "a rename must not change the content fingerprint",
            )

    def test_metadata_edit_keeps_the_same_fingerprint(self):
        import compare_external_bench as compare

        if not _HAS_DATASET:
            self.skipTest("requires samples/4k dataset")
        source = next(SAMPLES.rglob("*.osu"))
        before = compare.fingerprint(source)
        with tempfile.TemporaryDirectory() as tmp:
            edited = Path(tmp) / "edited.osu"
            text = source.read_text(encoding="utf-8-sig", errors="replace")
            lines = [
                "OverallDifficulty:1" if line.startswith("OverallDifficulty:") else line
                for line in text.splitlines()
            ]
            edited.write_text("\n".join(lines), encoding="utf-8")
            self.assertEqual(
                compare.fingerprint(edited), before,
                "an OD edit must not change the content fingerprint",
            )

    def test_rate_change_alters_the_fingerprint(self):
        import compare_external_bench as compare

        if not _HAS_DATASET:
            self.skipTest("requires samples/4k dataset")
        source = next(SAMPLES.rglob("*.osu"))
        with tempfile.TemporaryDirectory() as tmp:
            scaled = Path(tmp) / "scaled.osu"
            text = source.read_text(encoding="utf-8-sig", errors="replace")
            out = []
            section = ""
            for line in text.splitlines():
                stripped = line.strip()
                if stripped.startswith("[") and stripped.endswith("]"):
                    section = stripped[1:-1]
                elif section == "HitObjects" and stripped:
                    fields = stripped.split(",")
                    if len(fields) >= 3:
                        try:
                            fields[2] = str(int(fields[2]) + 7)
                        except ValueError:
                            pass
                        line = ",".join(fields)
                out.append(line)
            scaled.write_text("\n".join(out), encoding="utf-8")
            self.assertNotEqual(
                compare.fingerprint(scaled), compare.fingerprint(source),
                "a timestamp shift must change the content fingerprint",
            )

    def test_base_name_collapses_rate_variants(self):
        import compare_external_bench as compare

        self.assertEqual(compare.base_name("Karma x1.2"), compare.base_name("Karma x1.45"))
        self.assertEqual(
            compare.base_name("Sulfide(signicial dan)"),
            compare.base_name("Sulfide"),
        )
        self.assertNotEqual(compare.base_name("Karma"), compare.base_name("Endymion"))


if __name__ == "__main__":
    unittest.main()
