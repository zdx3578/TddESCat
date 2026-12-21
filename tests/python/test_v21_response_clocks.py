from copy import deepcopy
import unittest

from scripts.v21_response_clocks import next_tick, phase_changes
from scripts.v21_response_operator import OperatorAudit, forecast, settle, Screen


class ResponseClocks(unittest.TestCase):
    def test_period_and_rate(self):
        self.assertEqual(next_tick([0, 1, 0, 1]), (0, 2, None))
        self.assertEqual(next_tick([1, 0, 1, 1, 0]), (1, None, (2, 3)))
        self.assertIsNone(next_tick([3, 0, 0, 2]))

    def test_versioned_action_withdrawal_and_phase_tamper(self):
        def obs(rows):
            return dict(frame=rows, state="NOT_FINISHED", game_id="test", guid="g", levels_completed=0)

        a = [[0, 2, 1], [0, 1, 2]]
        b = [[0, 2, 3], [0, 4, 2]]
        before = obs([a])
        response = obs([a, b, a])
        verifier = OperatorAudit()
        packet = []
        for i in range(1, 4):
            event = dict(event_id=str(i), before_ref=str(i-1), action=dict(id=6, x=i-1, y=1))
            plan = forecast(verifier.history, str(i-1), Screen(a), (6, i-1, 1), version=2)
            score = settle(plan, event, before, response)
            args = (dict(response_operator_version=2), dict(query_batch=dict(transfer=False),
                    response_operator=plan), dict(response_operator=score), event, before, response)
            verifier.verify(*args)
            packet.append(args)
        self.assertEqual(score["phase"], "supported")
        self.assertEqual(plan["scope"], ["1", "2"])
        self.assertEqual([p["changes"] for p in phase_changes(before, response)], [0, 2, 2])
        self.assertEqual(settle(plan, event, before, obs([b, a, a]))["phase"], "refuted")
        for mutate in (lambda a: a[1]["response_operator"]["phase"]["phases"].reverse(),
                       lambda a: a[1]["response_operator"]["scope"].pop(),
                       lambda a: a[2]["response_operator"].update(phase=None),
                       lambda a: a[0].update(response_operator_version=1)):
            verifier = OperatorAudit()
            for row in packet[:2]:
                verifier.verify(*row)
            damaged = deepcopy(packet[-1])
            mutate(damaged)
            with self.assertRaises(ValueError):
                verifier.verify(*damaged)
