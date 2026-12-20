import copy
import json
import unittest

from verify_dispatch import ROOT, grade


class Evidence(unittest.TestCase):
    def setUp(self):
        self.rows = json.loads((ROOT / "gateway-results.json").read_text())

    def test_wrong_route_is_behavior(self):
        report = grade(self.rows)
        self.assertIn("28", report["pilot"]["baseline"]["misrouted"])
        self.assertEqual(
            report["challenge"]["scope_vocab"]["needless_clarification"],
            ["43", "44", "45", "46", "47", "48"],
        )

    def test_reject_mutated_receipts(self):
        for key, value in [
            ("assistant_id", "legal"),
            ("seen_markers", [["legal"]]),
            ("retry_same_id", False),
            ("new_runs", 2),
            ("correct", False),
            ("expected", "legal"),
            ("prior_runs", 1),
        ]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                rows = copy.deepcopy(self.rows)
                rows[0][key] = value
                grade(rows)

    def test_missing_pair(self):
        with self.assertRaisesRegex(ValueError, "incomplete"):
            grade(self.rows[1:])

    def test_duplicate(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            grade(self.rows + [self.rows[0]])

    def test_execution_during_clarification(self):
        row = next(x for x in self.rows if x["decision"] == "clarify")
        row["new_runs"] = 1
        with self.assertRaisesRegex(ValueError, "execution"):
            grade(self.rows)

    def test_abstention_cannot_have_model_calls(self):
        row = next(x for x in self.rows if x["decision"] == "reject")
        row["seen_markers"] = [[]]
        with self.assertRaisesRegex(ValueError, "model inputs"):
            grade(self.rows)


if __name__ == "__main__":
    unittest.main()
