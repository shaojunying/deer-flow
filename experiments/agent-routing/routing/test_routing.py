"""Policy boundaries and preserved counterexamples for an offline pilot."""

import csv
import unittest
from evaluate import AGENTS, ROOT, decide


class Contract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with (ROOT / "cases.csv").open(encoding="utf-8") as f:
            cls.rows = list(csv.DictReader(f))

    def test_coverage(self):
        self.assertEqual(32, len({r["id"] for r in self.rows}))
        self.assertEqual(5, len({r["group"] for r in self.rows}))
        self.assertTrue(all(r["text"] for r in self.rows))

    def test_explicit_and_existing(self):
        for policy in ["noun", "intent"]:
            for r in self.rows:
                if r["bound"] or r["manual"] or r["mode"] == "off":
                    self.assertEqual(decide(r, policy), r["expected"], r["id"])

    def test_removed_choices(self):
        for r in self.rows:
            for policy in ["noun", "intent"]:
                self.assertNotIn(decide(dict(r, catalog="none"), policy), AGENTS)

    def test_minimal_pair(self):
        self.assertEqual(
            [decide(r, "intent") for r in self.rows[:4]], ["finance", "procurement", "legal", "clarify"]
        )

    def test_no_label_dependency(self):
        for r in self.rows:
            for policy in ["noun", "intent"]:
                self.assertEqual(
                    decide(r, policy), decide(dict(r, expected="wrong", group="other", id="x"), policy)
                )


if __name__ == "__main__":
    unittest.main()
