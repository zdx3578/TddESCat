from copy import deepcopy
import unittest

from tests.bench.v22_whole_contrasts import inspect, reconcile, measure


def example(phase=2):
    initial = [[0] * 64 for _ in range(64)]
    frames = []
    previous = initial
    for t in range(1, 4):
        image = deepcopy(previous)
        for j, active in enumerate(((1, 2), (1, 2, 3), (2, 3), (3,), (phase,), (2, 3))):
            if t in active:
                image[0][j] ^= 1
        frames.append(image)
        previous = image
    return initial, frames


def sealed():
    trial = dict(
        paths=[[1, 2], [3, 4]],
        sources=["a"],
        column=1,
        predicted=[True, True, False],
        abstracted=[True] * 3,
        proof=dict(
            outputs=[[1, 2], [3]],
            support=[2],
            alt=[5, 6],
            cert=dict(event="a", column=1),
        ),
    )
    answer = dict(actual=[True, True, False], supports=[[1, 2], [3], []])
    return trial, answer


class SignedContexts(unittest.TestCase):
    def test_reused_context_may_disappear(self):
        old = example()
        ok = reconcile(*sealed(), old, old)
        lost = reconcile(*sealed(), old, example(3))
        self.assertTrue(ok["both"])
        self.assertTrue(lost["members"])
        self.assertTrue(lost["original_hit"])
        self.assertFalse(lost["both"])
        self.assertEqual(measure([ok, lost])["fixed_answers"], 3)
        self.assertEqual(measure([ok, lost])["source_answers"], 3)
        self.assertEqual(measure([ok, lost])["slot_hits"], 3)
        self.assertEqual(measure([ok, lost])["distinct_sources"], 1)
        self.assertEqual(ok["overlap"], [0, 0])

    def test_self_and_unmatched_roles_cannot_add_a_success(self):
        old = example()
        t, r = sealed()
        before, frames = example()
        before[0][4] = 3
        stale = reconcile(t, r, old, (before, frames))
        self.assertEqual(stale["kind"], "other_input")
        t["proof"].update(alt=[2, 1], support=[1, 2])
        self_pair = reconcile(t, r, old, old)
        self.assertEqual(self_pair["kind"], "self")
        self.assertEqual(measure([self_pair, stale]).get("distinct", 0), 0)

    def test_public_edits_include_their_direction(self):
        self.assertEqual(inspect(example(), [[4]], 2), [{0}])
        self.assertEqual(inspect(example(), [[4]], 3), [{1}])
        t, r = sealed()
        t["proof"]["support"] = [1]
        with self.assertRaises(ValueError):
            reconcile(t, r, example(), example())
        t, r = sealed()
        r.update(supports=[[2], [3], []])
        with self.assertRaises(ValueError):
            reconcile(t, r, example(), example())
