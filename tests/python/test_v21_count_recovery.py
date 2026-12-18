from copy import deepcopy
import unittest

from scripts.v19_count_demand_audit import audit_count_history
from tddesc_tools.generation_diagnosis import decision_demand
from scripts.v21_count_settlement import verify_count_settlement
from tests.python import test_v20_count_plan, test_v21_count_settlement


def prefix(readers, *, mix=(), samples=0, expected=None, expected_ns=None, legacy=False):
    fixture = test_v20_count_plan.PhysicalCountPlans()
    fixture.setUp()
    plan = fixture.plan
    plan.update(samples=samples, expected=expected, expected_ns=expected_ns)
    if not legacy:
        fixture.decision["count_settlement"] = dict(ledger=dict(version=2))
    if mix:
        plan.update(recovery_mix=[dict(sample=i, restored=k, readers=n) for i, k, n in mix])
    vote = fixture.decision["scalar_work"]["competition"][0]
    candidate, = vote["attempts"]
    groups = []
    for signature, read in readers:
        group = deepcopy(candidate)
        group["version"] = "mechanism-" + signature * 64
        group["demand"]["partition"].update(restored=20 * read, restore_ns=40 * read)
        groups.append(group)
    vote.update(attempts=groups, total=24 * len(groups),
                projection=dict(programs=2 * len(groups), aliases=21 * len(groups)))
    return fixture.decision


class RecoveryForecast(unittest.TestCase):
    def test_equal_weights_and_unchanged_time_scope(self):
        history = {}
        a = prefix([("a", 1), ("b", 0)])
        b = prefix([("a", 1), ("b", 0), ("c", 0), ("d", 0), ("e", 0)],
                   samples=1, mix=[(1, 1, 2)], expected=14)
        c = prefix([("a", 0)], samples=2, mix=[(1, 1, 2), (2, 1, 5)], expected=11, expected_ns=26)
        audit_count_history(history, a)
        self.assertEqual(audit_count_history(history, b)["identity_absolute_error"], 50)
        result = audit_count_history(history, c)
        self.assertEqual((result["identity_absolute_error"], result["time_absolute_error_ns"]), (7, 8))

    def test_ratio_rebuilt_even_if_rounded_expected_unchanged(self):
        history = {}
        audit_count_history(history, prefix([("a", 1), ("b", 0)]))
        fake = prefix([("a", 1)], samples=1, mix=[(1, 2, 4)], expected=14)
        with self.assertRaisesRegex(ValueError, "sealed readers"):
            audit_count_history(history, fake)
        with self.assertRaisesRegex(ValueError, "protocol changed"):
            audit_count_history(history, prefix([("a", 0)], samples=1, expected=4, legacy=True))
        with self.assertRaisesRegex(ValueError, "sealed readers"):
            audit_count_history(history, prefix([("a", 0)], samples=1, expected=4))

    def test_protocol_is_sealed_and_empty_mix_is_absent(self):
        decision = prefix([("a", 1)])
        plan = decision["scalar_work"]["competition"][0]["attempts"][0]["demand"]["physical"]
        self.assertNotIn("recovery_mix", plan)
        plan["recovery_mix"] = []
        with self.assertRaisesRegex(ValueError, "history"):
            decision_demand(decision)
        del plan["recovery_mix"]
        with self.assertRaisesRegex(ValueError, "legacy"):
            decision_demand(prefix([("a", 1)], samples=1, mix=[(1, 1, 2)], expected=14, legacy=True))
        for bad in (True, None, 3):
            decision["count_settlement"]["ledger"]["version"] = bad
            with self.assertRaisesRegex(ValueError, "protocol"):
                decision_demand(decision)
        fixture = test_v21_count_settlement.CountSettlement()
        fixture.setUp()
        fixture.ledger["version"] = 2
        state = {}
        verify_count_settlement(state, fixture.decision)
        fixture.ledger["version"] = 1
        with self.assertRaisesRegex(ValueError, "protocol changed"):
            verify_count_settlement(state, fixture.decision)

    def test_legacy_keeps_unanimous_only_estimator(self):
        history = {}
        audit_count_history(history, prefix([("a", 1), ("b", 0)], legacy=True))
        result = audit_count_history(history, prefix([("a", 0)], samples=1, expected=4, legacy=True))
        self.assertEqual(result["identity_absolute_error"], 0)

    def test_no_fractional_reader_or_false_history(self):
        for rows in ([(True, 1, 2)], [(2, 1, 2)], [(1, 0, 2)], [(1, 1, True)], [(1, 2, 1)],
                     [(1, 1, 2), (1, 1, 2)]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                decision_demand(prefix([("a", 0)], samples=1, mix=rows, expected=14))
        a = prefix([("a", 0)])
        a["scalar_work"]["competition"][0]["attempts"][0]["demand"]["partition"]["restored"] = 10
        with self.assertRaisesRegex(ValueError, "identity restoration"):
            decision_demand(a)
        with self.assertRaisesRegex(ValueError, "physical|Physical"):
            decision_demand(prefix([("a", 0)], samples=1, mix=[(1, 1, 2)], expected=4))

    def test_duplicate_reader_and_distinct_action_coordinates(self):
        history = {}
        a = prefix([("a", 1), ("b", 0)])
        votes = a["scalar_work"]["competition"]
        duplicate = deepcopy(votes[0])
        duplicate["attempts"][1]["demand"]["partition"].update(restored=20, restore_ns=40)
        votes.append(duplicate)
        audit_count_history(history, a)
        b = prefix([("a", 0)], samples=1, mix=[(1, 2, 2)], expected=24)
        audit_count_history(history, b)

        history = {}
        duplicate["action"][1:] = [3, 4]
        audit_count_history(history, a)
        b = prefix([("a", 0)], samples=1, mix=[(1, 3, 4)], expected=19)
        audit_count_history(history, b)
