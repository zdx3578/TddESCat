"""双步见证的同一组成员、方向、准备维持与保护位应可破坏。"""
from copy import deepcopy
import unittest

from tests.bench.v22_generated_follow import linked, outcomes


def seed():
    p = dict(id="entry", kind="prepare", before="a", step=2, mode="changed", generated_arm="selected",
             goals=[[0, 0, 9, 6, 9], [1, 0, 9, 6, 9]], holds=[[2, 0, 5]])
    q = dict(id="next", kind="continue", before="b", step=3, mode="retained", generated_arm="alternative",
             selected=[1, -1, -1], alternative=[2, -1, -1],
             goals=[[1, 0, 6, 6, 9], [0, 0, 6, 6, 9]], holds=[])
    first = dict(pair="entry", handoff="ready", event="b")
    second = dict(pair="next", opened="b", before="b", offered=q["alternative"])
    return dict(plans=[p, q], issued=[first, second])


def image(*pixels):
    return dict(frame=[[[value, value, guard]] for value, guard in pixels], levels_completed=0)


class FollowChecks(unittest.TestCase):
    def test_reject_changed_binding_and_incomplete_members(self):
        sample = seed()
        self.assertEqual(linked(sample, 2), tuple(sample["plans"]))
        for path, value in ((("plans", 1, "before"), "a"), (("plans", 1, "goals"), [[1, 0, 6, 6, 9]]),
                            (("issued", 1, "offered"), [1, -1, -1]), (("issued", 0, "handoff"), "expired")):
            with self.subTest(path=path), self.assertRaises((ValueError, AssertionError)):
                broken = deepcopy(sample)
                broken[path[0]][path[1]][path[2]] = value
                linked(broken, 2)

    def test_restored_intermediate_guard_and_partial_knowledge(self):
        args = linked(seed(), 2)
        start, prepared = image((9, 5)), image((6, 5))
        result = outcomes(start, prepared, start, *args)
        self.assertTrue(result["complete_sequence"])
        self.assertEqual((result["restored"], result["maintained"], result["net_changed"]), (2, 0, 0))
        self.assertIsNone(result["protection"][1]["preserved"])
        bad = outcomes(start, image((6, 2), (6, 5)), start, *args)
        self.assertFalse(bad["complete_sequence"])
        self.assertEqual(bad["protection"][0]["violations"], [[1, 2, 0, 5, 2]])
        late = outcomes(start, start, prepared, *args)
        self.assertEqual(late["maintained"], 0)
        self.assertEqual(late["final_preparation_matches"], 2)
        self.assertFalse(late["complete_sequence"])
        fleeting = outcomes(start, prepared, image((9, 5), (6, 5)), *args)
        self.assertEqual(fleeting["maintained"], 0)
        self.assertEqual(fleeting["final_preparation_matches"], 2)
        self.assertEqual(fleeting["restored"], 0)
