"""Freeze paired failure cases and check metamorphic properties with no LLM."""

import itertools
import unittest

from compare import ARMS, cases, evaluate
from routing.contrast import route
from routing.evaluate import AGENTS


class Policy(unittest.TestCase):
    def test_examples_are_unique(self):
        rows = list(cases())
        self.assertEqual(len(rows), 54)
        self.assertEqual(len({i for s, i, *_ in rows}), 54)

    def test_catalog_contraction(self):
        for *_, item in cases():
            for mask in itertools.product([False, True], repeat=3):
                subset = {name for name, yes in zip(sorted(AGENTS), mask) if yes}
                x = item | {"catalog": "|".join(sorted(subset))}
                for arm in ARMS:
                    action = route(x, arm)
                    self.assertIn(action, subset | {"clarify", "reject", "lead"})
                    if not x["bound"] and not x["manual"] and x["mode"] == "auto":
                        original = route(dict(x, catalog="all"), arm)
                        self.assertEqual(action, original if original in subset else "clarify")

    def test_command_vs_negative_question(self):
        for text, expected in [
            ("别查付款，只看发货", "procurement"),
            ("没付款吗？", "finance"),
            ("不必查发货", "clarify"),
            ("Do not check payment. Check delivery.", "procurement"),
            ("Has it not shipped?", "procurement"),
        ]:
            row = dict(manual="", bound="", mode="auto", catalog="all", text=text)
            self.assertEqual(route(row, "scope"), expected)

    def test_ambiguity_preserved(self):
        for *_, target, row in cases():
            if target == "clarify":
                self.assertEqual(route(row, "scope_vocab"), "clarify")

    def test_frozen_challenge(self):
        results = evaluate()
        self.assertEqual(
            results["challenge"]["stats"]["scope"]["wins"],
            ["33", "34", "35", "36", "37", "39", "40", "42", "54"],
        )
        self.assertEqual(
            results["challenge"]["stats"]["scope_vocab"]["failures"], ["43", "44", "45", "46", "47", "48"]
        )


if __name__ == "__main__":
    unittest.main()
