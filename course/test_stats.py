"""Offline test data only. No model or travel sandbox needed."""
import csv
import json
import tempfile
import unittest
from pathlib import Path

from course import stats


def mock_rows(design):
    for split, ids in design["tasks"].items():
        for j, uid in enumerate(ids):
            for rep in (1, 2, 3):
                for mode in design["modes"]:
                    # multi passes every easy request. The ablation passes only in R1.
                    # half the requests pass for single in all repetitions.
                    passed = {"multi": split == "easy", "no_handoff": rep == 1, "single": j < 15}[mode]
                    yield dict(split=split, uid=uid, repeat=rep, mode=mode, status="valid",
                               passed=int(passed), failure="none" if passed else "missing_plan")


def read(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


class StatsTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = Path(d.name)
        self.design = json.loads(stats.DESIGN.read_text(encoding="utf-8"))
        self.manifest = self.path / "manifest.json"
        self.manifest.write_text(json.dumps(self.design), encoding="utf-8")
        self.rows = list(mock_rows(self.design))

    def generate(self, rows):
        with (self.path / "attempts.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(self.rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        stats.build(self.path, self.path)

    def test_clustered_statistics(self):
        self.generate(self.rows)
        accuracy = read(self.path / "accuracy_by_repeat.csv")
        intervals = read(self.path / "paired_bootstrap.csv")
        self.assertEqual((len(accuracy), len(intervals)), (12, 12))
        abr = next(r for r in accuracy if r["split"] == "overall" and r["mode"] == "no_handoff")
        self.assertAlmostEqual(float(abr["sample_sd_pp"]), 57.735027, places=5)
        self.assertEqual([float(abr[f"r{i}_pct"]) for i in [1, 2, 3]], [100, 0, 0])
        for r in intervals:
            if r["mode_b"] == "no_handoff":
                # Fixed strata and correlated repeats force a constant contrast.
                expected = {"overall":0,"human":-100/3,"medium":-100/3,"easy":200/3}[r["split"]]
                for col in ("delta_a_minus_b_pp", "ci_low_pp", "ci_high_pp"):
                    self.assertAlmostEqual(float(r[col]), expected, places=5)
            else:
                self.assertLess(float(r["ci_low_pp"]), float(r["ci_high_pp"]))
        self.generate(reversed(self.rows))
        self.assertEqual(intervals, read(self.path / "paired_bootstrap.csv"))

    def test_reject_incomplete_duplicate_or_corrupt(self):
        for rows in [self.rows[:-1], self.rows + self.rows[:1],
                     [dict(self.rows[0], status="invalid")] + self.rows[1:],
                     [dict(self.rows[0], passed=2)] + self.rows[1:]]:
            with self.assertRaises(ValueError):
                self.generate(rows)
        self.assertFalse((self.path / "paired_bootstrap.csv").exists())

    def test_reject_pilot(self):
        self.manifest.write_bytes(stats.DESIGN.with_name("pilot.json").read_bytes())
        with self.assertRaisesRegex(ValueError, "frozen formal"):
            self.generate(self.rows)
