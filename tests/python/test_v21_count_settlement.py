import unittest

from scripts.v21_count_settlement import verify_count_settlement
from tests.python import test_v20_count_plan


class CountSettlement(unittest.TestCase):
    def setUp(self):
        # The finite count request is sufficient. No game result is needed.
        fixture = test_v20_count_plan.PhysicalCountPlans()
        fixture.setUp()
        decision = fixture.decision
        decision.update(before_ref="input", command_id="request")
        reader = dict(stage=1, vote=1, attempt=1, action=[1, -1, -1],
                      version="mechanism-" + "d"*64, channel=fixture.demand["channel"])
        delivery = dict(required=4, possible=24, actual=4, recovery=dict(restored=0, postponed=20),
                        identity_error=None, time_error_ns=None, first_deviation=None,
                        costs=dict(total_ns=20, generation_ns=10, planning_ns=3, restore_ns=0,
                                   definition_ns=8, preparation_ns=2))
        row = dict(reader=reader, shape=[1, 3, 4, 2, 6, False], first_shape=True, delivery=delivery,
                   reason="on_demand", expected=None, expected_ns=None)
        ledger = dict(version=1, before="input", command="request", selected=[2, -1, -1], rows=[row],
                      first_deviation=None,
                      comparison=dict(equivalent=None, first_difference="unpaired", gross_ns=None, net_ns=None))
        decision["count_settlement"] = dict(ledger=ledger, monitoring_ns=12, previous_maintenance=None)
        self.decision, self.row, self.ledger = decision, row, ledger

    def test_repeat_shape_with_expired_history(self):
        state = {}
        initial = verify_count_settlement(state, self.decision)
        self.assertEqual((initial["first_shapes"], initial["total_ns"]), (1, 20))
        self.decision["count_settlement"]["previous_maintenance"] = dict(command="request", history_ns=2)
        self.decision["command_id"] = self.ledger["command"] = "second"
        with self.assertRaises(ValueError):
            verify_count_settlement(state, self.decision)
        self.row["first_shape"] = False
        answer = verify_count_settlement(state, self.decision)
        self.assertEqual((answer["first_shapes"], answer["forecasts"]), (0, 0))

    def test_reject_unsupported_gain_and_double_billing(self):
        self.ledger["comparison"]["net_ns"] = 1
        with self.assertRaises(ValueError):
            verify_count_settlement({}, self.decision)
        self.ledger["comparison"]["net_ns"] = None
        self.row["delivery"]["costs"]["total_ns"] += 3
        with self.assertRaises(ValueError):
            verify_count_settlement({}, self.decision)

    def test_recompute_reader_and_first_deviation(self):
        plan = self.decision["scalar_work"]["competition"][0]["attempts"][0]["demand"]["physical"]
        plan.update(samples=1, complete=1, expected=24)
        self.row.update(expected=24)
        self.row["delivery"].update(first_deviation="unused_at_delivery", identity_error=-20)
        with self.assertRaises(ValueError):
            verify_count_settlement({}, self.decision)
        self.ledger.update(first_deviation=dict(reader=self.row["reader"], reason="unused_at_delivery"))
        self.assertEqual(verify_count_settlement({}, self.decision)["forecasts"], 1)
