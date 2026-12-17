from itertools import combinations
import unittest

from tddesc_tools.obligation_learning import incompatible, learned_guards, obligation_conflict, propose


class ConflictLearning(unittest.TestCase):
    def test_minimal_witness_and_rejection(self):
        good = ("1", ("pending", "owns_seed"), False)
        bad = ("2", ("isolated", "pending", "trial"), True)
        program = propose([good, bad, bad])
        self.assertEqual(program["guards"], [["isolated","pending"], ["isolated","trial"]])
        for guard in program["guards"]:
            self.assertTrue(incompatible(set(guard)))
            for sub in combinations(guard,len(guard)-1):
                self.assertFalse(incompatible(set(sub)))
        for other in [("2", ("pending",), True), ("2", ("isolated","pending"),False),
                      ("1",bad[1],True)]:
            with self.assertRaises(ValueError):
                propose([good,other])
        with self.assertRaises(ValueError):
            propose([bad])

    def test_held_obligations_do_not_change_the_contract(self):
        guards, _ = learned_guards()
        self.assertTrue(all(incompatible(g) for g in guards))
        check = dict(action_category=dict(status="isolated"),event_ref="paid",
                     effect_comparison=dict(status="isolated_observation"))
        self.assertIsNone(obligation_conflict({},check))
        self.assertEqual(obligation_conflict({"controlled_response":True}, check)["route"],
                         "new_counterexample")
        check["effect_comparison"] = dict(status="pending", seed="paid")
        self.assertEqual(obligation_conflict({},check)["route"],"learned")
        check["action_category"]["status"] = "new_input"
        self.assertIsNone(obligation_conflict({},check))
