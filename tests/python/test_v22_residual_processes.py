import unittest
from collections import defaultdict
from itertools import product

import numpy as np

from scripts.v22_generated_reads import original
from scripts import v22_residual_processes as r

COLORS = [7, 8]


def prefix(blocks):
    frame = np.zeros((2, 8), dtype=np.uint8)
    frame[1, :2] = COLORS
    samples = []
    before = "a"
    for i, block in enumerate(blocks, 1):
        event = f"e{i}"
        new = frame.copy()
        new[1, :2] = new[1, 1::-1]
        for p in block:
            new[0, abs(p)-1] = 3 if p > 0 else 4
        samples.append(original(dict(event_id=event, before_ref=before), [1, -1, -1],
                                frame.ravel(), [new.ravel()]))
        before, frame = event, new
    return samples, frame, COLORS, 1, []


class ResidualTests(unittest.TestCase):
    def test_external_forecast(self):
        inputs = prefix([[1], [2]])
        p = r.propose(*inputs)
        self.assertEqual(p["writes"], [[3, 3]])
        self.assertEqual(p["status"], "defined")
        self.assertEqual(r.verify(p, *inputs), p)
        self.assertEqual([a["count"] for a in p["alternatives"]], [0, 1, 2])
        self.assertEqual(r.propose(*inputs, "consensus")["status"], "disagreement")
        self.assertEqual(r.propose(*inputs, "period")["writes"], p["writes"])
        self.assertTrue(r.protect(p, [9, 10]))
        self.assertFalse(r.protect(p, [3]))
        before = inputs[1]
        after = before.copy()
        after[0, 2] = 3
        after[1, :2] = [8, 7]
        self.assertTrue(r.measure(p, COLORS, before, after)["correct"])
        self.assertIsNone(r.measure(p, COLORS, before, after, claimed=[3])["correct"])
        self.assertEqual(r.measure(p, COLORS, before, before)["extra"], [3])
        after[0, 2:4] = [6, 3]
        self.assertEqual(r.measure(p, COLORS, before, after),
                         dict(status="defined", correct=False, missed=[4], wrong=[3], extra=[]))
        for cause in [p["ref"], p["binding"], p["method"], *p["sources"]]:
            self.assertEqual(r.propose(*inputs[:-1], [cause])["status"], "withdrawn")
            self.assertFalse(r.protect(p, [], invalid=[cause]))
        for fake in [dict(p, writes=[]), dict(p, trigger=None), dict(p, alternatives=[]), dict(p, authority=True)]:
            self.assertFalse(r.protect(fake, []))
            with self.assertRaises(ValueError):
                r.verify(fake, *inputs)
        inputs[0][0].edits.clear()
        self.assertEqual(r.verify(p, *inputs), p)  # raw frames, no cached edits
        inputs[0][0].event = "bad"
        with self.assertRaises(ValueError):
            r.propose(*inputs)

    def test_guard_and_unknown(self):
        inputs = prefix([[], [1], [], [2]])
        p = r.propose(*inputs)
        self.assertEqual(p["writes"], [])
        self.assertTrue(r.protect(p, [1, 2, 3]))
        self.assertTrue(r.measure(p, COLORS, inputs[1], inputs[1])["correct"])
        self.assertEqual(r.propose(*inputs[:-1], ["e3"])["status"], "withdrawn")
        for blocks, status in [([], "empty"), ([[]], "no_failure"), ([[1]], "insufficient_path"),
                               ([[3, 4]], "direction_disagreement"), ([[1], [-2]], "mixed_transform"),
                               ([[1], [3], [2]], "interleaved_path"), ([[7], [8]], "outside"),
                               ([[1], [2], [4]], "irregular_path"), ([[1, 2], [3], []], "unresolved_time")]:
            inputs = prefix(blocks)
            p = r.propose(*inputs)
            self.assertEqual(p["status"], status)
            self.assertFalse(r.protect(p, []))
            self.assertIsNone(r.measure(p, COLORS, inputs[1], inputs[1])["correct"])

    def test_remove_and_reconstruct(self):
        inputs = prefix([[1], [], [-3]])

        def trial(blocks, *, extent, frame):
            self.assertEqual(extent, frame.shape)
            self.assertEqual(blocks, [[(0, 0, 0, 3)], [], [(2, 0, 0, 4)]])
            return dict(state="solved", edits=[(3, 0, 0, 4)], certificate=dict(operator="example"), authority=False)
        self.assertEqual(r.propose(*inputs, "removed", rebuild=trial)["status"], "removed")
        self.assertEqual(r.propose(*inputs, "rebuilt")["status"], "missing_generator")
        self.assertEqual(r.propose(*inputs, "rebuilt", rebuild=trial)["writes"], [[4, 4]])
        for state in ("unknown", "pending", "conflict"):
            def generate(*args, **kwargs):
                return dict(state=state, certificate=None, authority=False)
            self.assertEqual(r.propose(*inputs, "rebuilt", rebuild=generate)["status"], state)

    def test_exhaustive_finite_phase_checker(self):
        for n in range(1, 6):
            for increments in product(range(3), repeat=n):
                possible = defaultdict(list)
                for d in range(1, 2*n+1):
                    for rate, phase in product(range(3*d+1), range(d)):
                        if all(((i+1)*rate+phase)//d-(i*rate+phase)//d == k for i, k in enumerate(increments)):
                            possible[((n+1)*rate+phase)//d-sum(increments)].append((d, rate, phase))
                self.assertEqual({k: [len(v), *v[0]] for k, v in possible.items()},
                                 {v["count"]: v["rate"] for v in r.clocks(list(increments), "rate")["alternatives"]
                                  if v["rate"]})


if __name__ == "__main__":
    unittest.main()
