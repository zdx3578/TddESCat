"""Freeze the prospective selection without accepting any later payment slots."""
import copy
import unittest

from tests.bench.v22_public_control_protocol import candidates, classify, choose


def fact(step=2, *, kind="experiment", wanted=5, alternate=(9, 9), explicit=2):
    active = [2, -1, -1]
    baseline = [1, -1, -1]
    goals = [[k, 0, 5, wanted, v] for k, v in enumerate(alternate)]
    def table(cmd, answers):
        return dict(command=cmd, effects=[dict(phase=0, members=[[i, 0]], value=v)
                                          for i, v in enumerate(answers)])
    return dict(step=step, prefix=str(step), kind=kind, served=True, mode="changed", generated_arm="selected",
                goals=goals, selected=active, without=baseline, alternative=baseline, proposal_matches=True,
                id=str(step)), [table(active, [wanted]*2), table(baseline, alternate[:explicit])]


class Frozen(unittest.TestCase):
    def test_offer_but_no_payment_cannot_change_the_chosen_scope(self):
        plan, tables = fact()
        for option in (dict(plan, served=False), dict(plan, mode="retained"), dict(plan, companion=True),
                       dict(plan, alternative=plan["selected"]), dict(plan, proposal_matches=False)):
            self.assertIsNone(classify(option, tables))

    def test_prefer_complete_materialized_conflict_before_time_and_response(self):
        offers = [fact(1, alternate=(5, 5)), fact(2, alternate=(5, 9)), fact(3, alternate=(5, 5)),
                  fact(4, alternate=(9, 5)), fact(5), fact(6)]
        proposals = candidates(offers)
        self.assertEqual([x["step"] for x in choose(proposals)], [5])
        changed = copy.deepcopy(offers)
        for i, (plan, _) in enumerate(changed):
            plan.update(levels_completed=9*i, achieved=bool(i), after=[i+1], later=3)
        self.assertEqual(choose(candidates(changed)), choose(proposals))
        self.assertEqual([x["step"] for x in choose(proposals[:4])], [2])

    def test_materialized_and_default_predictions_are_distinguished(self):
        proposal, tables = fact(wanted=9, alternate=(5, 5), explicit=0)
        self.assertEqual(classify(proposal, tables)["tier"], "opposed_with_defaults")
        self.assertEqual(classify(*fact(wanted=9, alternate=(5, 5)))["tier"], "opposed")
        proposal["goals"][0][-1] = 1
        with self.assertRaises(ValueError):
            classify(proposal, tables)

    def test_preserve_role_initial_state_and_no_opportunity(self):
        trials = [fact(), fact(3, kind="prepare", wanted=9), fact(4, kind="continue", wanted=9),
                  fact(5, wanted=9, alternate=(5, 5)), fact(6, alternate=(5, 5))]
        self.assertEqual(len(choose(candidates(trials))), 4)
        self.assertEqual(choose([]), [])
        with self.assertRaises(ValueError):
            candidates([fact(), fact()])


if __name__ == "__main__":
    unittest.main()
