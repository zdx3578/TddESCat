"""Refinements must repair an actual use, within the same command and domain."""

from copy import deepcopy
from unittest import TestCase

import numpy as np

from scripts.v22_generated_reads import Prefix, original
from scripts.v22_guard_objects import ObjectReview
from tests.python.test_v22_guard_orders import setup


def response(prefix, number, a, b):
    after = prefix.current.copy()
    after[2:4] = [a, b]
    return original(dict(event_id=f"e{number}", before_ref=f"e{number-1}"), prefix.command, prefix.current, [after])


def failed(*, uniform=False):
    p, r = setup()
    obs = ObjectReview()
    r.update(path=[[0, 1, 0]], causes=[])
    obs.issue(5, p, dict(before="e4", seal="first", rows=[r], repairs=[], phases=[]))
    sample = response(p, 5, 3 if uniform else 2, 3)
    obs.settle("e5", sample)
    q = Prefix((*p.samples, sample), p.current.reshape(1, -1), p.command)
    refined = [dict(r, sites=[3], value=2, id="left"),
               dict(r, sites=[4], value=3, id="right", path=[[0, 1, 0], [0, 2, 0]], causes=["extra"])]
    change = dict(id="extra", conflict=["e1", "e5"], added=[0, 2])
    return obs, q, dict(before="e5", seal="second", rows=refined, repairs=[change], phases=[])


class Objects(TestCase):
    def test_split_can_outperform_every_possible_uniform_answer_on_the_whole_original_group(self):
        obs, p, ticket = failed()
        obs.issue(6, p, ticket)
        body = obs.settle("e6", response(p, 6, 2, 3))
        case, = body["revisits"]
        self.assertTrue(case["overlap"])
        self.assertEqual(case["observed"], [2, 3])
        self.assertEqual(case["losses"], dict(frozen=1, current=0, uniform=1))
        self.assertEqual(case["parts"][1]["added"][0]["id"], "extra")
        self.assertEqual(obs.finish()["split"]["beats_uniform"], 1)

    def test_missing_members_and_failures_must_not_silently_disappear(self):
        obs, p, ticket = failed()
        ticket["rows"][0].update(status="unseen", value=None)
        obs.issue(6, p, ticket)
        body = obs.settle("e6", response(p, 6, 1, 1))
        self.assertIsNone(body["revisits"][0]["losses"]["current"])
        self.assertEqual(obs.finish()["split"]["incomplete"], 1)
        obs, p, ticket = failed()
        ticket["rows"].pop()
        self.assertRaises(ValueError, obs.issue, 6, p, ticket)

    def test_never_borrow_other_command_or_unacknowledged_response(self):
        obs, p, ticket = failed()
        q = p.with_command([2, -1, -1])
        obs.issue(6, q, ticket)
        self.assertFalse(obs.settle("e6", response(q, 6, 2, 3))["revisits"])
        self.assertEqual(obs.finish()["split"]["pending"], 1)
        obs.issue(7, p, dict(ticket, before="e6"))
        self.assertRaises(ValueError, obs.issue, 8, p, ticket)
        self.assertEqual(obs.settle("e7", None)["revisits"][0]["status"], "boundary")
        self.assertEqual(obs.finish()["split"]["boundary"], 1)

    def test_old_error_cannot_pay_for_an_unrelated_revision(self):
        obs, p, ticket = failed(uniform=True)
        trial = deepcopy(ticket)
        trial["repairs"][0]["conflict"][1] = "e3"
        obs.issue(6, p, trial)
        body = obs.settle("e6", response(p, 6, 2, 3))
        case, = body["revisits"]
        self.assertEqual(case["parts"][1]["added"], [])
        self.assertEqual(obs.finish()["uniform"]["new_read"], 0)

    def test_identical_endpoint_histories_can_hide_two_issued_intermediate_values(self):
        old = np.zeros(2, dtype=np.uint8)
        mid = np.array([1, 3], dtype=np.uint8)
        event = dict(event_id="e1", before_ref="e0")
        first = original(event, [1, -1, -1], old, [mid, old])
        p = Prefix([first], old.reshape(1, 2), first.command)
        ticket = dict(rows=[], phases=list(p.phases()), seal="window", repairs=[], before=first.event)
        obs = ObjectReview()
        obs.issue(2, p, ticket)
        other = original(dict(event_id="e2", before_ref="e1"), first.command, old, [mid, old])
        window, = obs.settle("e2", other)["windows"]
        self.assertEqual(window["losses"], dict(current=0, uniform=1))
        self.assertEqual(window["sources"], ["e1"])
        obs.issue(3, p, ticket)
        last = original(dict(event_id="e3", before_ref="e1"), first.command, old, [old])
        self.assertEqual(obs.settle("e3", last)["windows"][0]["losses"], dict(current=2, uniform=0))
