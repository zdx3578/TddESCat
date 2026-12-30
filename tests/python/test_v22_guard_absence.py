"""An unseen question, an input-domain mismatch and a collision are different failures."""

from unittest import TestCase

from scripts.v22_generated_reads import Prefix, original
from tests.bench.v22_guard_absence import AbsenceReview, missing
from tests.python.test_v22_guard_feedback import make


def ticket(status="unseen"):
    row = dict(prior=0, sites=[2], status=status, id="want", value=None,
               path=[], conflict=None, causes=[], support=[], conditions=None)
    return dict(rows=[row], repairs=[])


class Missing(TestCase):
    def test_command_domain_and_value_conflict_are_not_interchangeable(self):
        p = make([(0, 2), (1, 3)])
        row = ticket()["rows"][0]
        self.assertEqual(missing(p, row), "binding")
        self.assertEqual(missing(p.with_command([2, -1, -1]), row), "command")
        self.assertEqual(missing(p, dict(row, prior=1)), "prior")
        self.assertEqual(missing(p, dict(row, status="inapplicable")), "inapplicable")
        self.assertRaises(ValueError, missing, p, dict(row, status="inseparable"))
        identical = make([(0, 2), (0, 3)])
        self.assertEqual(missing(identical, dict(row, status="inseparable", conflict=[1, 2])), "inseparable")
        self.assertRaises(ValueError, missing, p, dict(row, status="inseparable", conflict=[1, 2]))

    def test_first_full_domain_revisit_with_a_new_sample_has_its_own_charge(self):
        p = make([(0, 2), (1, 3)])
        study = AbsenceReview()
        study.prepare(p, ticket(), 3)
        event = original(dict(event_id="e3", before_ref="e2"), p.command, p.current, [p.current])
        study.settle("e3", event)
        q = Prefix((*p.samples, event), p.current.reshape(1, -1), p.command)
        after = ticket("known")
        after["rows"][0].update(value=0, support=[3])
        study.prepare(q, after, 4)
        later = original(dict(event_id="e4", before_ref="e3"), p.command, p.current, [p.current])
        study.settle("e4", later)
        counts = study.finish()["binding"]
        self.assertEqual((counts["paid"], counts["direct"], counts["new_primary"]), (1, 1, 0))

    def test_boundary_never_reuses_an_unanswered_member(self):
        p = make([(0, 2), (1, 3)])
        study = AbsenceReview()
        study.prepare(p, ticket(), 3)
        study.settle("e3", None)
        self.assertEqual(study.finish()["binding"]["boundary_at_issue"], 1)
