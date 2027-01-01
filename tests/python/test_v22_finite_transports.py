import itertools
import unittest

from tests.bench import v22_finite_transports as finite
from tests.bench import v22_transport_trials as trial
from tests.bench import v22_transport_lessons as lessons
from tests.bench.v22_inverse_reads import Picture


def example(rows, w=8, h=1):
    return dict(id=[0, 0], lesson="prefix", command=[1, -1, -1], mark=4, shape=[h, w],
                rows=[dict(event=str(i), before=x, after=y) for i, (x, y) in enumerate(rows)])


class TransportTests(unittest.TestCase):
    def test_orbit_is_frozen_independently_of_outcomes(self):
        z = example([([5], [3]), ([3], [7])])
        fit = finite.derive(z)
        self.assertEqual(fit["carriers"], [[1, 6, 4, 1, 2]])
        self.assertEqual(fit["steps"], [[5], [3], [7]])
        q = trial.question(z, fit)
        # Both out-of-frame moves are unknown, never charged disagreements.
        self.assertEqual([s["differs"] for s in q["steps"]], [False]*3)
        self.assertEqual([s["single"] for s in q["steps"]], [None, None, [7]])
        wide = example([([5], [3]), ([3], [7])], w=12)
        q2 = trial.question(wide, finite.derive(wide))
        self.assertEqual([s["differs"] for s in q2["steps"]], [True, True, False])
        self.assertIsNone(q["steps"][-1]["original"])
        self.assertEqual(finite.derive(example([([2], [4])]))["status"], "plain")

    def test_empty_and_non_bijective(self):
        self.assertEqual(finite.derive(example([([], [])]))["status"], "empty")
        self.assertEqual(finite.derive(example([([1], [])]))["status"], "mass")
        self.assertEqual(finite.derive(example([([1], [2]), ([1], [3])]))["status"], "inconsistent")
        self.assertRaises(ValueError, finite.derive, example([([0], [3])]))
        self.assertRaises(ValueError, finite.derive, example([([1, 1], [2, 3])]))
        click = example([([1], [3])])
        click["command"] = [6, -1, 0]
        self.assertRaises(ValueError, finite.derive, click)

    def test_all_origins_must_support_the_same_answer(self):
        c = [[1, 6, 4, 1, 2]]
        self.assertEqual(finite.advance({(2, 1)}, c), ("defined", {(6, 1)}))
        self.assertEqual(finite.advance({(3, 1)}, c), ("ambiguous", None))
        self.assertEqual(finite.advance({(1, 1)}, c), ("outside", None))
        self.assertEqual(finite.advance({(2, 1)}, c+[[1, 6, 3, 1, 2]]), ("ambiguous", None))
        d = finite.derive(example([([5], [3]), ([3], [7])], 1, 8))
        self.assertEqual(d["carriers"], [[2, 6, 4, 1, 2]])
        e = example([([7], [6]), ([6], [7])])
        e["rows"][1]["event"] = e["rows"][0]["event"]
        self.assertRaises(ValueError, finite.derive, e)

    def test_exhaustive_singleton_histories(self):
        # Full ordinary-coordinate enumeration, including intervals that
        # touch neither end of the screen.
        w = 6
        for a, b, c, d in itertools.product(range(w), repeat=4):
            x = example([([a+1], [b+1]), ([c+1], [d+1])], w)
            fit = finite.derive(x)
            if b-a == d-c:
                self.assertEqual(fit["plain"], [b-a, 0])
                continue
            options = {(m, s, t) for m in range(2, w+1) for s in range(1, m) for t in range(w-m+1)
                       if all(t <= k < t+m for k in (a, b, c, d))
                       and t+(a-t+s) % m == b and t+(c-t+s) % m == d}
            actual = {(m, s, t) for _, m, s, lo, hi in fit["carriers"] for t in range(lo, hi+1)}
            self.assertEqual(options, actual)

    def test_charge_unchanged_sites_and_holes(self):
        a, b = Picture([[4, 4, 1, 1]]), Picture([[4, 1, 1, 4]])
        self.assertEqual(lessons.cells(a, 4), [1, 2])
        role = dict(mark=4, latest=[-1, 0], scope=[1, 4],
                    steps=[dict(sites=[1, 4], unchanged=[1, 2], original=None, single=None, differs=False)])
        paid = trial.settle(role, 1, a, b)["counts"]
        self.assertEqual(paid["sites_right"], 1)
        self.assertEqual(paid["unchanged_mismatch"], 2)
        self.assertEqual(paid["recent_unknown"], 1)
        self.assertEqual(trial.translate([1, 2], [2, 2], [1, 0]), None)
