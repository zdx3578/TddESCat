"""Count the consequences of asking about availability before opening any colours."""
from unittest import TestCase

import numpy as np

from scripts.v22_generated_reads import Prefix
from scripts.v22_phase_availability import settle_availability
from tests.bench.v22_observation_trials import Branches, Study, compare, costs, observation_slots
from tests.python.test_v22_phase_availability import B, CMD, history, payment, plan


class ObservationTrials(TestCase):
    def test_native_receipt_must_remove_exactly_the_requested_notice(self):
        prefix, waiting = history()
        earlier = plan(prefix, waiting)
        req = waiting[0]["id"]
        omitted = plan(prefix, waiting, retired=[req])["phase_availability"]
        proof = dict(notice=req, changed=omitted["id"], restored=earlier["phase_availability"]["id"])
        trial = dict(proof=dict(removals=[proof]), cost=dict(ns=4, calls=0, bytes=100))
        reader = Study()
        reader.waiting = waiting
        reader.probes(earlier, trial, "issue", prefix=prefix)
        self.assertEqual(reader.counts["probe_removed"], 1)
        proof["notice"] = "another"
        self.assertRaisesRegex(ValueError, "withdrawal", reader.probes, earlier, trial, "issue", prefix=prefix)

    def test_unrelated_commands_leave_an_existing_branch_open_until_the_right_payment(self):
        prefix, waiting = history()
        reader = Study()
        reader.waiting = waiting
        reader.written["e2"] = 2
        earlier = plan(prefix, waiting)
        trials = reader.issue(3, prefix, earlier)
        result = payment("e2", "e3", B, [B, B, B])
        paid, pending = settle_availability(earlier, waiting, "e3", result)
        reader.settle(3, "e3", result, earlier, dict(phase_availability=paid), trials)
        self.assertTrue(reader.forks.open)
        later = Prefix([*prefix.samples, result], np.array([B], dtype=np.uint8), [2, -1, -1])
        dormant = plan(later, pending)
        trials = reader.issue(4, later, dormant)
        unrelated = payment("e3", "e4", B, [B])
        unrelated.command = later.command
        reader.settle(4, "e4", unrelated, dormant, {}, trials)
        self.assertEqual(reader.waiting, pending)
        self.assertTrue(reader.forks.open)
        reader.cut("reset")
        self.assertFalse(reader.forks.open)

    def test_prices_a_missed_observation_failed_attempt_and_ink_separately(self):
        self.assertEqual(costs(True, True, 2), dict(slots=2, attempted=2, received=2))
        self.assertEqual(costs(True, False, 2), dict(slots=2, attempted=2, unnecessary=2))
        self.assertEqual(costs(False, True, 2), dict(slots=2, deferred=2, missed=2))
        self.assertEqual(costs(False, False, 2), dict(slots=2, deferred=2, avoided=2))
        self.assertEqual(costs(None, False, 2), dict(slots=2, unanswered=2, absent=2))
        self.assertEqual(costs(None, True, 2), dict(slots=2, unanswered=2, unclaimed=2))
        self.assertEqual(costs(False, None, 2), dict(slots=2, boundary=2))

    def test_notification_cut_closes_after_its_downstream_role_expires(self):
        prefix, waiting = history()
        original = plan(prefix, waiting)
        branches = Branches()
        issued = branches.offer(prefix, original, waiting)
        self.assertEqual(list(issued), [waiting[0]["id"]])
        self.assertEqual(issued[waiting[0]["id"]]["offers"], {})
        self.assertEqual(observation_slots(original, waiting), {(2, 1): False, (2, 2): False})
        baseline = compare(prefix, waiting[0], False)
        self.assertEqual(baseline, dict(latest=False, attempt=True, projected=False, learned=False))
        sample = payment("e2", "e3", B, [B, B, B])
        paid, next_waiting = settle_availability(original, waiting, "e3", sample)
        branches.close(original, waiting, "e3", sample, next_waiting)
        self.assertEqual(len(branches.open), 1)
        self.assertEqual(branches.totals["withheld_defer"], 2)
        self.assertEqual(branches.totals["withheld_missed"], 2)
        later = Prefix([*prefix.samples, sample], np.array([B], dtype=np.uint8), CMD)
        recovered = plan(later, next_waiting)
        self.assertEqual(observation_slots(recovered, next_waiting), {(2, 1): True, (2, 2): True})
        branches.offer(later, recovered, next_waiting)
        final = payment("e3", "e4", B, [B, [5, 6, 1], B])
        used, rest = settle_availability(recovered, next_waiting, "e4", final)
        self.assertNotEqual(used["uses"][0]["id"], paid["uses"][0]["id"])
        branches.close(recovered, next_waiting, "e4", final, rest)
        self.assertFalse(branches.open)
        self.assertEqual(branches.totals["withheld_read"], 2)
        self.assertEqual(branches.totals["withheld_received"], 2)
        self.assertEqual(branches.totals["closed"], 1)
        self.assertEqual(branches.totals["descendant_change"], 1)
        self.assertRaises(ValueError, branches.close, recovered, next_waiting, "e4", final, rest)
