"""Physical measurements and actual service must remain separate."""
import unittest

from tests.bench.v22_conditional_trials import permit, observed, point_of_use


class ConditionalTrial(unittest.TestCase):
    def test_only_the_actual_branch_can_match_the_historical_next_wire(self):
        past = [dict(action=(1, -1, -1), response={"n": 1}),
                dict(action=(2, -1, -1), response={"n": 2})]
        self.assertTrue(observed(past, 0, [1, -1, -1], {"n": 1}))
        self.assertIsNone(observed(past, 0, [2, -1, -1], {"n": 1}))
        self.assertFalse(observed(past, 1, [2, -1, -1], {"n": 4}))
        self.assertIsNone(observed(past, 1, [2, -1, -1], {"n": 2}, parent=None))
        self.assertIsNone(observed(past, 2, [2, -1, -1], {"n": 2}))

    def test_the_binding_is_not_inherited_across_arms_or_recovered_deadlines(self):
        call = dict(reason="eligible", applicability=dict(new=dict(status="natural")))
        first = dict(goal=True, throughout=0, endpoint=0)
        self.assertTrue(permit(call, first))
        self.assertFalse(permit(call, dict(first, endpoint=1)))
        self.assertFalse(permit(call, dict(first, throughout=1)))
        self.assertFalse(permit(dict(call, reason="budget"), first))
        self.assertFalse(permit(dict(call, applicability=dict(new=dict(status="rejected"))), first))

    def test_proposal_must_reach_original_consumer_and_make_a_new_difference(self):
        measurement = dict(complete=True, newly_complete=True)
        self.assertTrue(point_of_use(True, measurement))
        self.assertFalse(point_of_use(True, dict(measurement, newly_complete=False)))
        self.assertFalse(point_of_use(False, measurement))
        self.assertIsNone(point_of_use(True, None))


if __name__ == "__main__":
    unittest.main()
