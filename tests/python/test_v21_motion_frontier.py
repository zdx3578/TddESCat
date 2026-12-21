"""A possible landing can break a service tie without voting for control."""
import unittest

from scripts.v21_motion_frontier import motion_probes, frontier_choice
from scripts.v21_response_operator import Screen


def scene(x, wall=False):
    frame = [[0]*12 for _ in range(8)]
    for row in frame[3:5]:
        row[x:x+2] = [7, 7]
    if wall:
        frame[3][6] = 5
    return Screen(frame)


def example():
    a, b = scene(4), scene(2)
    offers = [dict(source="intervention", control=False, question=f"x{i}",
                   action=dict(id=i), reason="sample_action_alternative") for i in [1, 2]]
    return [("m1", (1, -1, -1), a, b), ("m2", (2, -1, -1), b, a)], offers, a


class FrontierTests(unittest.TestCase):
    def test_observed_inverse_and_retraction(self):
        history, offers, a = example()
        probe = motion_probes(history, a, offers)
        self.assertTrue(probe[1][0]["visited"])
        self.assertEqual(probe[2], [dict(box=(4, 3, 2, 2, 7), shift=(2, 0), target=(6, 3),
                                         example="m2", inverse="m1", visited=False)])
        self.assertFalse(motion_probes(history[:1], history[0][-1], offers))
        self.assertFalse(motion_probes(history, scene(4, wall=True), offers))
        further = scene(6)
        moved = history+[("m3", (2,), a, further)]
        self.assertEqual(motion_probes(moved, further, offers)[2][0]["target"], (8, 3))
        self.assertFalse(motion_probes(moved+[("m4", (1,), further, a)], a, offers))
        for next_scene in [scene(4), scene(2)]:
            longer = history+[("m3", (2, -1, -1), a, next_scene)]
            self.assertFalse(motion_probes(longer, next_scene, offers))
        gap = Screen([[0]*12 for _ in range(8)])
        self.assertFalse(motion_probes(history+[("m3", (3,), a, gap), ("m4", (4,), gap, a)], a, offers))

    def test_no_unpaid_or_incomparable_improvement(self):
        history, offers, a = example()
        probe = motion_probes(history, a, offers)
        leaders = {i: dict(o, motion_probe=probe[i]) for i, o in enumerate(offers, 1)}
        winner, trial = frontier_choice(leaders, [1, 2])
        self.assertEqual((winner, trial["improved"], trial["without"]["action"]), (2, [[4, 3, 2, 2, 7]], {"id": 1}))
        self.assertIsNone(frontier_choice(leaders, [2, 1]))
        self.assertIsNone(frontier_choice(leaders, [1]))
        for patch in [dict(control=True), dict(source="relation"), dict(motion_probe=[])]:
            self.assertIsNone(frontier_choice({1: leaders[1], 2: dict(leaders[2], **patch)}, [1, 2]))
        for i, seen in [(1, False), (2, True)]:
            leaders[i]["motion_probe"].append(dict(box=(5, 5, 1, 1, 8), visited=seen))
        self.assertIsNone(frontier_choice(leaders, [1, 2]))
