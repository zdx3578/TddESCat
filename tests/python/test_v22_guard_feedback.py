"""Withhold the outcome delivered to one reader, preserving all chronological inputs."""
from copy import deepcopy
from unittest import TestCase

import numpy as np

from scripts.v22_generated_reads import Prefix, original
from tests.bench.v22_guard_feedback import answer, history_at, intervention, suppress


def make(outcomes):
    samples = []
    command = [3, -1, -1]
    for i, (v, change) in enumerate(outcomes):
        before = np.array([v, 0], dtype=np.uint8)
        after = np.array([v, change], dtype=np.uint8)
        samples.append(original(dict(event_id=f"e{i+1}", before_ref=f"e{i}"), command, before, [after]))
    return Prefix(samples, np.array([[1, 0]], dtype=np.uint8), command)


class Mask(TestCase):
    def test_removal_can_change_an_answer_or_restore_the_same_answer_from_other_sources(self):
        prefix = make([(0, 2), (1, 3)])
        self.assertEqual(answer(prefix, [2])["value"], 3)
        cut = suppress(prefix, [2], "e2")
        self.assertEqual(cut["value"], 2)
        self.assertNotIn("e2", cut["support"])
        again = make([(0, 2), (1, 3), (1, 3)])
        self.assertEqual(suppress(again, [2], "e2")["value"], 3)
        self.assertRaises(ValueError, suppress, again, [2], "future")

    def test_no_claim_is_not_an_identity_response(self):
        prefix = make([(0, 0), (1, 3)])
        cut = suppress(prefix, [2], "e2")
        self.assertIsNone(cut["value"])
        self.assertEqual(cut["status"], "no_obligation")
        self.assertRaises(ValueError, answer, prefix, [1, 2])

    def test_earlier_issue_must_exclude_its_response_and_later_outputs(self):
        prefix = make([(0, 2), (1, 3), (0, 1)])
        old = history_at(prefix, 1)
        self.assertEqual([s.event for s in old.samples], ["e1"])
        self.assertEqual(old.current.tolist(), [1, 0])
        isolated = deepcopy(prefix)
        isolated.samples[1].windows[-1][:] = 9
        self.assertEqual(answer(history_at(isolated, 1), [2]), answer(old, [2]))
        self.assertRaises(ValueError, history_at, prefix, -1)

    def test_first_publication_is_reconstructed_and_verified_on_its_own_prefix(self):
        p = make([(0, 2), (1, 3), (0, 2)])
        earlier = history_at(p, 2)
        values = [s.edits[2] for s in earlier.samples]
        publication, = earlier.repairs(earlier.query(values)[3], values, [2])
        read = dict(id=publication["id"], conflict=["e1", "e2"], port=publication["added"], primary=True)
        registered = {read["id"]: dict(event="e3", before="e2", step=3)}
        request = intervention(p, "e2", [2], read, registered)
        self.assertFalse(request["at_issue"]["kept_port"])
        self.assertEqual(request["at_use"]["without"]["value"], 2)
        self.assertEqual(request["at_use"]["with"]["value"], 3)
        self.assertEqual(request["at_issue"]["with"]["value"], 2)
        duplicate = make([(0, 2), (1, 3), (1, 3)])
        other = intervention(duplicate, "e2", [2], read, registered)
        self.assertEqual(other["at_use"]["without"]["value"], 3)
        self.assertRaises(ValueError, intervention, p, "e1", [2], dict(read,id="fake"), registered)
        self.assertRaises(ValueError, intervention, p, "e3", [2], read, registered)
