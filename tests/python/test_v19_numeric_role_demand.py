import unittest

from scripts.v18_numeric_dispatch import verify_role_demand


class NumericRoleDemand(unittest.TestCase):
    def test_zero_witness_and_missing(self):
        rows = {
            "zero": dict(before=0, after=0, state=dict(slots={"r": 0, "prior": 0})),
            "live": dict(before=0, after=0, state=dict(slots={"r": 1, "prior": 0})),
            "missing": dict(before=0, after=0, state=dict(slots={})),
        }
        answers = {k: dict(zero="positive", live="counterexample", missing="unresolved")
                   for k in ((0, ("r",)), (4, ("", "r")), (5, ("", "r")))}
        language = {"r": {}, "prior": {}}
        summary = verify_role_demand(rows, language, answers)
        self.assertEqual(summary["role_zero_only_witnesses"], 3)
        self.assertEqual(summary["role_program_obligations"], 3)
        for k in answers:
            with self.assertRaises(ValueError):
                verify_role_demand(rows, language, {kk: v for kk, v in answers.items() if k != kk})
            for corrupt in (dict(live="outside"), dict(missing="positive")):
                with self.assertRaises(ValueError):
                    verify_role_demand(rows, language, {**answers, k: dict(answers[k], **corrupt)})

    def test_target_specific_seed(self):
        rows = {
            "witness": dict(before=7, after=9, state=dict(slots={"r": 2})),
            "missing": dict(before=7, after=None, state=dict(slots={"r": 3})),
        }
        plus = {(4, ("", "r")): dict(witness="positive", missing="unresolved")}
        summary = verify_role_demand(rows, {"r": {}}, plus)
        self.assertEqual(summary["role_program_obligations"], 1)
        self.assertEqual(summary["role_zero_only_witnesses"], 0)
        self.assertEqual(verify_role_demand(rows, {}, {})["role_program_obligations"], 0)
