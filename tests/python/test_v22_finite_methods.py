from itertools import product
import unittest

from scripts.v22_finite_discovery import OPERATORS, application, rebuild
from scripts.v22_finite_methods import induce, propose, settle
from scripts.v22_operational import digest
from scripts.v22_program_bounds import inequalities, recipes, restrict


def data(counts):
    start = 0
    blocks = []
    for n in counts:
        blocks.append([(i, 0, 1, 3) for i in range(start, start+n)])
        start += n
    return blocks


def solve(counts, index, method=None, invalid=(), budget=65536):
    blocks = data(counts)
    parent = f"parent/{index}"
    frame = [[1]*70]
    packet = propose(blocks, parent=parent, epoch=index, frame=frame, method=method, invalid=invalid,
                     roots=[f"{parent}/{i+1}" for i in range(len(blocks))], budget=budget)
    original = rebuild(blocks, frame=frame, budget=budget)
    receipt = settle(packet, original["edits"], parent+"/settled", invalid=invalid)
    return dict(counts=counts, ordinal=index, method=method, invalid=invalid, budget=budget, trial=packet,
                ordinary=original, receipt=receipt)


class FiniteMethodTests(unittest.TestCase):
    def test_independence(self):
        a = solve([2, 1, 1, 2, 1], 1)
        b = solve([1, 2, 1, 1], 2)
        left, right = a["receipt"]["lesson"], b["receipt"]["lesson"]
        self.assertIsNone(induce(left, left))
        self.assertIsNone(induce(right, left))
        self.assertIsNone(induce(left, right, invalid=left["roots"]))
        self.assertIsNone(settle(a["trial"], [], "wrong")["lesson"])
        method = induce(left, right)
        self.assertNotIn("args", method["program"])
        c = solve([1, 1, 2, 1, 1, 1], 3, method)
        d = solve([2, 1, 1, 1, 2], 4, method)
        for output in (c, d):
            packet = output["trial"]
            self.assertEqual(digest(packet["answer"]["edits"]), digest(output["ordinary"]["edits"]))
            self.assertLess(packet["answer"]["certificate"]["charged"], output["ordinary"]["certificate"]["charged"])
            self.assertGreater(packet["usage"]["contracted"], 0)
        child = induce(c["receipt"]["lesson"], d["receipt"]["lesson"], ancestor=method)
        self.assertIn(method["seal"], child["lineage"])
        revoked = solve(c["counts"], 5, child, left["roots"])
        self.assertEqual(revoked["trial"]["state"], "withdrawn")
        self.assertEqual(revoked["trial"]["answer"], revoked["ordinary"])
        with self.assertRaises(ValueError):
            induce(dict(left, parent="other"), right)

    def test_every_recipe(self):
        for depth in range(1, 4):
            for word in product(OPERATORS, repeat=depth):
                code = recipes(word)
                if code is None:
                    continue
                for x, y in product(range(6), range(10)):
                    constraints = inequalities(word, code, x, y)
                    box = [(1, 4)]*depth
                    feasible = all(restrict(box, c, a) for c, a in constraints)
                    for args in product(range(1, 5), repeat=depth):
                        valid = application(x, word, args) == y
                        self.assertEqual(valid, all(c+sum(v*t for v, t in zip(a, args, strict=True)) >= 0
                                                    for c, a in constraints))
                        if valid:
                            self.assertTrue(feasible)
                            self.assertTrue(all(lo <= x <= hi for (lo, hi), x in zip(box, args, strict=True)))
