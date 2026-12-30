"""Missing sparse holds need raw aligned phase witnesses."""
import unittest

import numpy as np

from scripts.v22_generated_reads import original
from tests.bench.v22_conditional_proof import completion


ARM = [6, 3, 0]
FRAME = np.array([[8, 8, 4, 5]], dtype=np.uint8)


def sample(event="a", *, command=ARM, prior=FRAME, transient=False, opposed=False):
    mid = np.array([[1, 8 if opposed else 1, 2 if transient else 4, 7]], dtype=np.uint8)
    final = np.array([[1, 8 if opposed else 1, 4, 7]], dtype=np.uint8)
    return original(dict(event_id=event, before_ref="anchor"), command, prior.ravel(), [mid.ravel(), final.ravel()])


def prove(samples, *, holds=None, reserve=(), selected=("a",), phase=0):
    held = holds if holds is not None else [[2, 0, 4]]
    proposal = dict(command=ARM, plan=dict(holds=held), safety=[False, False, True],
                    effect=dict(members=[[0, 0], [1, 0]], prior=1))
    wanted = [[0, 0, 1], [1, 0, 1]]
    table = {"w": dict(phase=phase, members=[[0, 0], [1, 0]],
                       evidence=[dict(value=1, sources=selected)])}
    witnesses = [{"guard": [2, 0, 4]}]
    return completion(proposal, FRAME, table, wanted, reserve, samples, witnesses)


class Conditional(unittest.TestCase):
    def test_sparse_identity_filled_by_exact_raw_predecessor(self):
        v = prove([sample()])
        self.assertEqual(v["supports"], ["a"])
        self.assertEqual(v["observed"], ["a"])
        self.assertEqual(v["held"], [[2, 0, 4]])
        self.assertEqual(v["endpoint"], 1)
        self.assertEqual(v["touched"], 1)
        self.assertIsNone(prove([sample(command=[6, 2, 0])]))
        self.assertIsNone(prove([sample()], phase=1))
        self.assertIsNone(prove([sample()], selected=["b"]))
        self.assertIsNone(prove([sample()], reserve=[[3, 0, 5]]))
        self.assertIsNone(prove([sample()], holds=[]))

    def test_same_context_counterexample_and_transient_damage_each_close_the_offer(self):
        self.assertIsNone(prove([sample(), sample("b", opposed=True)]))
        self.assertIsNone(prove([sample(), sample("b", transient=True)]))
        other = sample("b", prior=np.array([[9, 8, 4, 5]], dtype=np.uint8), transient=True)
        self.assertEqual(prove([sample(), other]), prove([sample()]))
        self.assertIsNone(prove([other]))

    def test_every_same_context_occurrence_is_checked_even_if_unlisted(self):
        v = prove([sample(), sample("b")])
        self.assertEqual(v["supports"], ["a"])
        self.assertEqual(v["observed"], ["a", "b"])


if __name__ == "__main__":
    unittest.main()
