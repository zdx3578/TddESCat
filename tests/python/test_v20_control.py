"""Finite menu, branch and scheduling contracts. No intervention claims."""

import unittest

from scripts.v20_control import checked_action_opportunities, checked_control_front
from tests.bench.check_real_public import frozen_offer_ranking, projection_guarantees


class ControlTest(unittest.TestCase):
    def test_null_routing_cannot_disable_the_frozen_comparison(self):
        from scripts.v14_public_validation import check_control_routing

        session = dict(control_routing_version=1)
        self.assertTrue(check_control_routing(session, dict(control_routing={"version": 1}), False))
        self.assertTrue(check_control_routing(session, {}, True))
        self.assertFalse(check_control_routing({}, {}, False))
        for record in (None, False, [], 0, "v1"):
            with self.assertRaises(ValueError):
                check_control_routing(session, dict(control_routing=record), False)
        for state, raw in (({}, False), (dict(session, frozen=True), False), (session, True)):
            with self.assertRaises(ValueError):
                check_control_routing(state, dict(control_routing=None), raw)

    def test_click_parameters_and_components_stay_counted_without_readers(self):
        prior = dict(frame=[[[0, 0], [0, 1]]], available_actions=[1, 6])
        event = dict(before_ref="f", action=dict(id=6, x=1, y=1))
        choice = dict(action=event["action"], ready=True)
        actions = [dict(id=1, legal=1, offered=0, ready=0, selected=0),
                   dict(id=6, legal=4096, offered=1, ready=1, selected=1)]
        opportunity = dict(version=1, before_ref="f", command=[6, 1, 1], actions=actions, commands=4097,
                           components=2, command_component_pairs=8194, other_commands=8192,
                           selected_without_motion_reader=2, motion_readers=[], phase_readers=[],
                           click_partition="partition", isolated=False)
        decision = dict(task_arbitration=dict(candidates=[choice, choice]), question_contracts=[dict(question="q")],
                        click_binding_domain=dict(partition="partition"), action_opportunities=opportunity)
        self.assertEqual(checked_action_opportunities(decision, event, prior), opportunity)
        for mutation in (dict(command=[6, 1, 0]), dict(commands=2), dict(selected_without_motion_reader=0)):
            with self.assertRaises(ValueError):
                checked_action_opportunities(dict(decision, action_opportunities=dict(opportunity, **mutation)),
                                             event, prior)

    def test_unread_cannot_eliminate_conflict_or_erase_irreversible_loss(self):
        enabled = [dict(state=s, actions=[[1]] if s < 3 else []) for s in range(1, 5)]
        steps = [dict(state=s, action=[1], domain="proven", complete=True, failed=False, successors=[s+2], reads=[])
                 for s in (1, 2)]
        proof = dict(states=list(range(1, 5)), enabled=enabled, belief=[1, 2], goal=[3], transitions=steps,
                     observations=[dict(state=i, labels=[i]) for i in range(1, 5)], versions={}, max_work=None)
        successor, ranks, _, _ = projection_guarantees(proof)
        row = dict(action=[1], branches=[
            dict(label=3, survivors=[1], successors=[3], rank=0, retained=[], lost=[]),
            dict(label=4, survivors=[2], successors=[4], rank=None, retained=[], lost=[4])],
            worst=[1, 0, 1], conditional=1, guaranteed=0, ordinary=False,
            unread=dict(survivors=[1, 2], retained=[1], rank=None))
        query = dict(control_front=[row], proof=proof, probes=[dict(action=[1])],
                     refinement=dict(groups=[dict(result=dict(core=[1, 2], status="conflict"))]))
        checked_control_front(query, successor, ranks)
        for mutation in (dict(guaranteed=1), dict(ordinary=True), dict(unread=None)):
            with self.assertRaises(ValueError):
                checked_control_front(dict(query, control_front=[dict(row, **mutation)]), successor, ranks)

    def test_recheck_has_its_own_no_priority_alternative(self):
        baseline = dict(action=dict(id=1), question="base", source="base", unit="observation",
                        comparison_scope="a", ready=True, control=False)
        other = dict(baseline, action=dict(id=2), question="test", source="spatial",
                     comparison_scope="b", control_recheck=dict(scope="prior"))
        report = dict(version=1, mode="local_recheck", without=dict(question="base", action=dict(id=1), control=False),
                      changed_command=True, changed_question=True)

        def rank(rows):
            return frozen_offer_ranking(rows, {"base", "test"}, 0, arbitration=dict(control_routing=report),
                                        check_report=True)[0]

        self.assertEqual(rank([baseline, other]), other)
        report.update(changed_command=False)
        with self.assertRaises(ValueError):
            rank([baseline, other])
        report.update(mode=None, changed_question=False)
        self.assertEqual(rank([dict(baseline, source="repeat_confirmation"), other])["question"], "base")


if __name__ == "__main__":
    unittest.main()
