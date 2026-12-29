"""A lost historical transition must not become a shortcut across a discontinuity."""
from unittest import TestCase

import numpy as np

from scripts.v22_generated_reads import original
from scripts.v22_generated_routes import frozen_effects
from tests.bench.v22_dispatch_rebuild import contiguous, restrictions, recover, inspect_branch


def member_case():
    frame, command = np.array([[1, 1]], dtype=np.uint8), [2, -1, -1]
    trials = []
    for i, colour in enumerate((2, 4, 2), 1):
        after = np.array([colour, colour], dtype=np.uint8)
        trials.append(original(dict(event_id=str(i), before_ref=str(i-1)), command, frame.ravel(), [after]))
    proposal, = list(frozen_effects(trials, frame, command).values())
    offer = dict(kind="experiment", effect=proposal, trial=dict(events=[]), command=command)
    return offer, frame, trials


class Rebuild(TestCase):
    def test_dropping_a_transition_and_denial_of_its_entire_before_image_are_separate(self):
        reads = ["r", "a", "b", "c"]
        self.assertEqual(contiguous(reads, {"b"}, images=False), 2)
        self.assertEqual(contiguous(reads, {"b"}, images=True), 3)
        self.assertEqual(contiguous(reads, {"c"}, images=True), 4)
        self.assertEqual(contiguous(reads, {"r", "a"}, images=False), 1)
        self.assertEqual(contiguous(reads, set(), images=True), 0)
        self.assertRaises(ValueError, contiguous, reads, {"x"}, images=True)
        self.assertRaises(ValueError, contiguous, reads+["r"], {"r"}, images=True)

    def test_confirmation_aliases_include_nonrepresentatives_before_rebinding(self):
        reads = ["r", "a", "b", "c"]
        group = dict(a="x", b="q", c="x")
        cut = dict(origins=dict(a={}, b={}), confirmation=dict(x={}, q={}), roles=dict(answer=dict(roots=["a"])))
        plans = {(kind, name): set(removed) for kind, name, removed in restrictions(reads, group, "x", cut)}
        self.assertEqual(plans["confirmation", "x"], {"a", "c"})
        self.assertEqual(plans["independence", "transitions"], {"a", "c"})
        self.assertEqual(plans["independence", "readings"], {"r", "a", "c"})
        self.assertEqual(plans["equivalent", "answer"], {"a"})

    def test_losing_the_last_rival_or_a_caller_revokes_the_original_purpose(self):
        offer, frame, trials = member_case()
        self.assertEqual(recover(offer, frame, trials, moved=False)["status"], "available")
        self.assertNotEqual(recover(offer, frame, trials[-1:], moved=True)["status"], "available")
        self.assertEqual(recover(dict(offer, kind="continue"), frame, trials, moved=True)["status"], "expired")
        self.assertEqual(recover(offer, frame, [], moved=True)["status"], "empty")

    def test_equal_suffixes_can_share_work_but_a_different_anchor_cannot(self):
        offer, frame, trials = member_case()
        reads = ["0", "1", "2", "3"]
        cache = {}
        a = inspect_branch(offer, frame, trials, reads, {"1", "2"}, False, cache)
        b = inspect_branch(offer, frame, trials, reads, {"2"}, False, cache)
        self.assertIs(a, b)
        self.assertEqual(len(cache), 1)
        other = inspect_branch(offer, frame, trials, reads, {"2"}, True, cache)
        self.assertNotEqual(other["anchor"], a["anchor"])
        no_image = inspect_branch(offer, frame, trials, reads, {"3"}, True, cache)
        self.assertIsNone(no_image["anchor"])
        self.assertEqual(no_image["status"], "no_image")
