"""A common observed transformation does not prove a durable causal identity."""
from copy import deepcopy
from unittest import TestCase

import numpy as np

from scripts.v22_generated_reads import Prefix, original, resulting
from scripts.v22_object_recurrence import bind, evidence, observe, rank, Future, Unknown


C = [2, -1, -1]


def wave(n, prior, *frames):
    return original(dict(event_id=f"e{n}", before_ref=f"e{n-1}"), C, np.array(prior, dtype=np.uint8),
                    [np.array(f, dtype=np.uint8) for f in frames])


def setup(two=False):
    source = wave(1, [1, 1, 0, 0], [2, 2, 0, 0], [3, 3, 0, 1])
    prior = wave(2, [3, 3, 0, 1], [1, 1, 4, 0])
    prefix = Prefix([source, prior], prior.windows[-1].reshape(1, -1), C)
    old, = evidence(1, "old", source, resulting(source, 4)[1], 4)
    rows = [dict(id="all", status="known", value=3, sites=[1, 2], support=[1])]
    if two:
        rows = [dict(rows[0], id="left", sites=[1]), dict(rows[0], id="right", value=4, sites=[2], support=[2])]
    phase = dict(id="phase", phase=1, prior=1, value=2, sources=["e1"], members=[[0, 0], [1, 0]])
    issue = dict(seal="now", before="e2", rows=rows, phases=[phase], command=C)
    return old, prefix, issue


class CrossContext(TestCase):
    def test_same_terminal_is_insufficient_for_a_shared_word(self):
        old, p, issue = setup()
        claim = bind(p, old, issue, {})
        self.assertTrue(claim["source_bound"])
        self.assertEqual(claim["outside"], [3, 0, 4])
        first = [1, 1, 4, 0]
        a = observe(claim, wave(3, first, [2, 2, 4, 0], [3, 3, 4, 0]))
        b = observe(claim, wave(3, first, [5, 5, 4, 0], [3, 3, 4, 0]))
        c = observe(claim, wave(3, first, [3, 3, 4, 0]))
        self.assertEqual([r["process"] for r in (a, b, c)], ["same", "terminal_only", "short"])
        self.assertEqual([r["terminal"] for r in (a, b, c)], ["supported"]*3)
        self.assertEqual(observe(claim, None)["terminal"], "boundary")
        self.assertRaises(ValueError, observe, dict(claim, source_bound=False), wave(3, first, first))

    def test_count_single_removed_member_and_swap_of_two_real_roles(self):
        old, p, issue = setup()
        sample = wave(3, [1, 1, 4, 0], [2, 2, 4, 0], [3, 4, 4, 0])
        a = observe(bind(p, old, issue, {}), sample)
        self.assertEqual((a["terminal"], a["omit"]), ("refuted", 2))
        old, p, issue = setup(True)
        b = observe(bind(p, old, issue, {}), sample)
        self.assertEqual(b["swap"]["sites"], [1, 2])
        self.assertTrue(b["beats_uniform"])
        self.assertFalse(b["source_bound"])
        issue["rows"][1].update(status="unseen", value=None)
        c = observe(bind(p, old, issue, {}), sample)
        self.assertEqual(c["terminal"], "partial")
        self.assertIsNone(c["wrong"])
        self.assertIsNone(c["swap"])

    def test_command_colour_segment_and_member_forgery(self):
        old, p, issue = setup()
        self.assertEqual(rank(p, old), "eligible")
        self.assertEqual(rank(p.with_command([3, -1, -1]), old), "no_command")
        self.assertEqual(rank(Prefix(p.samples, np.array([[1, 2, 4, 0]]), C), old), "wrong_prior")
        self.assertEqual(rank(Prefix(p.samples, np.array([[1, 1, 0, 0]]), C), old), "same_frame")
        self.assertRaises(ValueError, bind, Prefix(p.samples[1:], p.current.reshape(1, -1), C), old, issue, {})
        self.assertRaises(ValueError, bind, p, dict(old, sites=[1, 3]), issue, {})
        original_group = resulting(p.samples[0], 4)[1]
        for name, v in (("members", [[0, 0], [2, 0]]), ("control", True), ("identity", True),
                        ("word", [[1, 1, 3]])):
            forged = deepcopy(original_group)
            forged[0][name] = v
            self.assertRaises(ValueError, evidence, 1, "old", p.samples[0], forged, 4)

    def test_boundary_and_history_loss_never_become_success(self):
        old, p, issue = setup()
        future = Future()
        future.remember([old])
        self.assertEqual(future.prepare(p.with_command([1, -1, -1]), issue, {}), [])
        future.expire("cut")
        self.assertEqual(future.prepare(p, issue, {}), [])
        self.assertEqual(future.finish()["cut.no_command"], 1)
        future = Future()
        future.remember([old])
        item, = future.prepare(p, issue, {})
        self.assertEqual(observe(item, None)["terminal"], "boundary")
        self.assertEqual(future.prepare(p, issue, {}), [])
        self.assertEqual(future.finish()["eligible"], 1)

    def test_external_tests_are_bound_to_the_original_occurrence(self):
        old, p, issue = setup()
        cuts = dict(all=[dict(key=1, test=[0, 4, 0], status="required", loss="output",
                              witness=2, observed=1)])
        claim = bind(p, old, issue, cuts)
        self.assertEqual(claim["external"][0]["opposing"], "e2")
        # An unshared external guard cannot justify this prior operation.
        cuts["all"][0]["test"] = [0, 3, 4]
        self.assertRaises(ValueError, bind, p, old, issue, cuts)
        # An internal port is not an independent external constraint.
        cuts["all"][0]["test"] = [0, 1, 1]
        self.assertFalse(bind(p, old, issue, cuts)["external"])

    def test_a_missing_phase_is_not_an_answer_for_a_later_call(self):
        _, p, issue = setup()
        issue["phases"][0]["phase"] = 2
        late = Unknown()
        original = wave(3, [1, 1, 4, 0], [1, 1, 3, 0])
        missing = late.remember(3, issue, original, 4)
        self.assertEqual(len(missing), 1)
        after = Prefix((*p.samples, original), original.windows[-1].reshape(1, -1), C)
        current = dict(issue, before="e3", seal="new")
        wrong = deepcopy(current)
        wrong["phases"][0]["sources"].append("e3")
        self.assertRaises(ValueError, late.prepare, after, wrong)
        plan, = late.prepare(after, current)
        self.assertEqual(plan["status"], "same")
        sample = wave(4, [1, 1, 3, 0], [3, 3, 3, 0], [2, 5, 3, 0])
        self.assertEqual(late.close(plan, sample)["state"], "refuted")
        self.assertEqual(late.finish()["unknown_members"], 2)
        late = Unknown()
        late.remember(3, issue, original, 4)
        absent, = late.prepare(after, dict(current, phases=[]))
        self.assertEqual(absent["status"], "absent")
        self.assertEqual(late.close(absent, sample)["state"], "no_answer")
