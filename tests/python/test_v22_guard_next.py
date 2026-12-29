"""Separate a later paid re-use from a reader first published on that action."""

from unittest import TestCase

from tests.bench.v22_guard_feedback import history_at, intervention
from tests.bench.v22_guard_next import later_calls
from tests.python.test_v22_guard_feedback import make


def example():
    p = make([(0, 2), (1, 3), (0, 2)])
    q = history_at(p, 2)
    values = [s.edits[2] for s in q.samples]
    repair, = q.repairs(q.query(values)[3], values, [2])
    key = repair["id"]
    read = dict(id=key, conflict=["e1", "e2"], port=repair["added"], primary=True)
    first = intervention(q, "e2", [2], read, {})
    trial = dict(role="g", kind="uniform", old_step=2, failure="e2", sites=[2],
                 variants=[first], fixed=[2], status="different")
    saved = dict(activation=trial, command=p.command, step=3, event="e3", before="e2", prior=0, seal="r")
    claim = dict(sites=[2], value=3, causes=[key], status="known", prior=0)
    return p, saved, claim


class Reuse(TestCase):
    def test_only_matching_consumer_and_exact_program_count(self):
        p, saved, claim = example()
        pending = [saved]
        self.assertFalse(later_calls(p, [dict(claim, causes=["another"])], pending, 4))
        response, = later_calls(p, [claim], pending, 4)
        self.assertTrue(response["same_command"])
        self.assertEqual(response["actual_reader"]["with"]["value"], 3)
        self.assertEqual(response["actual_reader"]["without"]["value"], 2)
        self.assertEqual(response["without_registration"]["value"], 3)
        self.assertEqual(response["without_both"]["value"], 2)
        self.assertEqual(response["without_both"]["support"], ["e1"])
        self.assertRaises(ValueError, later_calls, p, [claim], pending, 3)

    def test_missing_answers_cannot_close_or_cross_a_binding(self):
        p, saved, claim = example()
        self.assertFalse(later_calls(p, [dict(claim, status="unseen", value=None)], [saved], 4))
        self.assertRaises(ValueError, later_calls, p, [dict(claim, sites=[1])], [saved], 4)
