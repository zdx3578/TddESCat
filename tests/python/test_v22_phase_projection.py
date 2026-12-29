"""A direct stage query and a whole path have distinct uses and payments."""
from copy import deepcopy
from unittest import TestCase

import numpy as np

from scripts.v22_generated_reads import Prefix
from tests.bench.v22_generated_prefix import raw_samples
from tests.bench.v22_phase_projection import (
    commitments, prepare, settle, restrict, decision, reconcile, statuses,
)


def request():
    history = [dict(event="s", action=[0, -1, -1], response=dict(frame=[[[1, 1]]])),
               dict(event="t", action=[2, -1, -1],
                    response=dict(frame=[[[2, 2]], [[3, 3]], [[1, 1]]]))]
    return Prefix(raw_samples(history), np.array([[1, 1]], dtype=np.uint8), [2, -1, -1])


class Phases(TestCase):
    def test_preserve_every_obligation_whole_members_and_unknowns(self):
        raw = request()
        contracts = commitments(raw)
        self.assertEqual(len(contracts), 2)
        plan = prepare(raw, contracts)
        actual = settle(plan, [[[2, 2]]])
        self.assertEqual(actual["counts"]["announced"], 4)
        self.assertEqual(actual["counts"]["unavailable"], 2)
        self.assertEqual(actual["counts"]["comparable"], 2)
        self.assertEqual(actual["cells"]["candidate"]["right_right"], 2)
        self.assertEqual(actual["cells"]["candidate"]["unknown"], 2)
        self.assertEqual(actual["groups"]["candidate"]["unknown"], 1)
        self.assertEqual(settle(plan, [], continuous=False)["counts"]["boundary"], 4)
        self.assertTrue(all(r["coherent"] for r in plan["rows"]))

    def test_loss_of_projection_never_becomes_a_new_correct_answer(self):
        for status in ("unseen", "inseparable", "no_frame", "missing_read"):
            old = [3, 3]
            row = decision(old, dict(status=status, value=None))
            self.assertIsNone(row["raw"])
            self.assertEqual(row["candidate"], old)
        self.assertEqual(decision([1, 1], dict(status="known", value=[2, 3]))["raw"], [2, 3])
        with self.assertRaisesRegex(ValueError, "partial"):
            decision([1, 1], dict(status="known", value=[2]))

    def test_mismatched_or_retired_sources_must_not_rebind_to_a_competitor(self):
        raw = request()
        prior = commitments(raw)
        with self.assertRaisesRegex(ValueError, "signed"):
            prepare(raw, prior+prior[:1])
        with self.assertRaisesRegex(ValueError, "signed"):
            prepare(raw, prior[1:])
        wrong = deepcopy(prior)
        wrong[0]["members"].pop()
        with self.assertRaisesRegex(ValueError, "signed"):
            prepare(raw, wrong)
        ticket = prepare(raw, prior)
        changes = restrict(ticket, events=["t"])
        self.assertTrue(all(row["candidate"] is None for row in changes["rows"]))
        withdrawn = settle(changes, [[[2, 2]], [[3, 3]]])
        self.assertEqual(withdrawn["counts"]["withdrawn"], 4)
        repaired = restrict(ticket, programs=[ticket["rows"][0]["program"]])
        self.assertEqual(repaired["rows"][0]["status"], "retired")
        self.assertIsNone(repaired["rows"][0]["raw"])
        self.assertEqual(repaired["rows"][0]["candidate"], ticket["rows"][0]["old"])
        bogus = deepcopy(ticket)
        bogus["rows"][0]["old"][0] += 1
        with self.assertRaisesRegex(ValueError, "seal"):
            settle(bogus, [])
        self.assertEqual(prepare(raw, prior), ticket)

    def test_separate_eligible_projections_do_not_prove_a_joint_path(self):
        rows = [dict(phase=n, members=[[1, 0]], old=[2], candidate=[3], support=[name], sources=["x"])
                for name, n in (("u", 1), ("v", 3))]
        reconcile(rows)
        self.assertTrue(all(r["joint"] == [2] and not r["coherent"] for r in rows))
        rows[0]["support"].append("v")
        reconcile(rows)
        self.assertTrue(all(r["joint"] == [3] and r["coherent"] for r in rows))
        with self.assertRaisesRegex(ValueError, "overlap"):
            reconcile([*rows, deepcopy(rows[0])])

    def test_right_wrong_and_lost_answers_have_different_denominators(self):
        self.assertEqual(statuses([2], [3], [2]), "right_wrong")
        self.assertEqual(statuses([2], [3], [3]), "wrong_right")
        self.assertEqual(statuses([2], None, [2]), "right_missing")
        self.assertEqual(statuses(None, [2], [1]), "missing_wrong")
        self.assertEqual(statuses([1], [2], None), "unknown")

    def test_a_historical_gap_must_be_removed_before_any_stage_query(self):
        raw = request()
        original = commitments(raw)
        raw.samples[0].windows[-1][0] = 6
        with self.assertRaisesRegex(ValueError, "chronology"):
            prepare(raw, original)
