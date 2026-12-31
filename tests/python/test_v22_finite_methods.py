from itertools import product
import unittest

from scripts.v22_finite_discovery import OPERATORS, application, rebuild
from scripts.v22_finite_methods import covers_lesson, induce, propose, selected, settle, upgrade, without_upgrade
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

    def test_recursive_cancellation(self):
        from tests.bench.v22_discovery_transfer import boundary_test
        a = solve([2, 1, 1, 2, 1], 1)
        b = solve([1, 2, 1, 1], 2)
        first = induce(a["receipt"]["lesson"], b["receipt"]["lesson"])
        c = solve([1, 1, 2, 1, 1, 1], 3, first)
        d = solve([2, 1, 1, 1, 2], 4, first)
        left, right = c["receipt"]["lesson"], d["receipt"]["lesson"]
        repeated = induce(left, right, ancestor=first)
        next_method = upgrade(repeated, left, right, c["counts"], d["counts"])
        self.assertEqual(without_upgrade(next_method), repeated)
        def pick(parent="x", roots=None, **kwargs):
            blocks = data(d["counts"])
            return selected([first, next_method], blocks, parent=parent, epoch=5,
                            roots=d["trial"]["roots"] if roots is None else roots, **kwargs)
        self.assertEqual(pick(), first)
        self.assertEqual(pick("parent/4"), first)
        self.assertEqual(pick("parent/1"), next_method)
        self.assertEqual(pick(reconsider=False), next_method)
        self.assertEqual(pick(roots=[]), next_method)
        self.assertEqual(pick(invalid=[next_method["seal"]]), first)
        self.assertIsNone(pick(invalid=[first["seal"]]))
        self.assertEqual(next_method["program"]["eliminate"], dict(slot=3, left=2, right=1))
        with self.assertRaises(ValueError):
            upgrade(repeated, left, right, d["counts"], c["counts"])
        sizes = [1, 1, 2, 1, 1, 2, 1, 1, 1]
        reduced = solve(sizes, 5, next_method)["trial"]
        previous = solve(sizes, 5, first)["trial"]
        self.assertEqual(reduced["answer"]["edits"], previous["answer"]["edits"])
        self.assertEqual(reduced["answer"]["certificate"]["terms"], previous["answer"]["certificate"]["terms"])
        budget = reduced["answer"]["certificate"]["charged"]
        self.assertLess(budget, previous["answer"]["certificate"]["charged"])
        for method, cost, state in ((first, budget, "pending"), (next_method, budget, "solved"),
                                    (next_method, budget-1, "pending"), (next_method, 0, "pending")):
            self.assertEqual(solve(sizes, 5, method, budget=cost)["trial"]["answer"]["state"], state)
        scope = {k: reduced[k] for k in ("parent", "roots", "epoch")}
        grid = boundary_test(data(sizes), dict(scope, frame=[[1]*70]),
                             dict(old=(first, previous), new=(next_method, reduced)))
        self.assertEqual(dict(grid["tested"])[budget], dict(old="pending", new="solved"))
        for invalid in (reduced["parent"], repeated["seal"], first["seal"]):
            self.assertEqual(solve(sizes, 5, next_method, [invalid])["trial"]["state"], "withdrawn")
        for invalid in (reduced["parent"], reduced["seal"]):
            rejected = settle(reduced, reduced["answer"]["edits"], "last", invalid=[invalid])
            self.assertFalse(rejected["fresh"])
            self.assertIsNone(rejected["lesson"])

    def test_corner_screening(self):
        from copy import deepcopy
        from tests.bench.v22_screened_transfer import charge, check, screened
        a = solve([2, 1, 1, 2, 1], 1)["receipt"]["lesson"]
        b = solve([1, 2, 1, 1], 2)["receipt"]["lesson"]
        first = induce(a, b)
        c, d = solve([1, 1, 2, 1, 1, 1], 3, first), solve([2, 1, 1, 1, 2], 4, first)
        left, right = c["receipt"]["lesson"], d["receipt"]["lesson"]
        candidate = upgrade(induce(left, right, ancestor=first), left, right, c["counts"], d["counts"])
        ledger = {candidate["seal"]: candidate}
        counts = [2, 1, 1, 1, 2, 1, 1, 2, 1, 1, 1, 2]
        trial = solve(counts, 5, candidate)
        stats = screened(candidate["program"], counts)
        self.assertEqual(stats, dict(minimum=5, examined=11, combined=11, ordered=8, scalar=2, expanded=1))
        base = dict(id=[1, "fresh", 1], packet=trial["trial"], retired="withdrawal",
                    result=dict(learned=None, outcome=trial["receipt"]))
        row = dict(base, projection=stats)
        check(row, base, ledger)
        for key in ("minimum", "combined", "examined", "ordered", "scalar", "expanded"):
            corrupt = deepcopy(row)
            corrupt["projection"][key] += 1
            with self.assertRaises(ValueError):
                check(corrupt, base, ledger)
        for key in ("retired", "result", "packet"):
            with self.assertRaises(ValueError):
                check(dict(row, **{key: None}), base, ledger)
        with self.assertRaises(ValueError):
            charge(dict(order=[1, 2, 3, 4], issue=[]), None, 1)
        with self.assertRaises(ValueError):
            charge(dict(order=[1, 2, 3, 4]), None, 2)

    def test_different_lessons_on_one_parent(self):
        a = solve([2, 1, 1, 2, 1], 1)
        b = solve([1, 2, 1, 1], 2)
        first = induce(a["receipt"]["lesson"], b["receipt"]["lesson"])
        old = solve([1, 1, 2, 1, 1], 4, first)["receipt"]["lesson"]
        new = solve([1, 1, 2, 1, 1, 2, 1, 1, 1], 4, first)["receipt"]["lesson"]
        self.assertTrue(covers_lesson(old, new, typed=False))
        self.assertFalse(covers_lesson(old, new))
        self.assertTrue(covers_lesson(new, new))
        self.assertIsNone(induce(old, new, ancestor=first))
        unfired = dict(new, usage=dict(new["usage"], contracted=0))
        self.assertFalse(covers_lesson(unfired, new))
        self.assertTrue(covers_lesson(new, unfired))
        self.assertFalse(covers_lesson(dict(new, used="other"), new))
        for revoked in (new["issue"], new["seal"], new["roots"][0]):
            self.assertFalse(covers_lesson(new, new, invalid=[revoked]))

    def test_compare_only_paid_work(self):
        from copy import deepcopy
        from tests.bench.v22_method_arms import observation
        attempt = solve([1, 1, 2, 1, 1, 1], 5)
        row = dict(id=[1, "new", 2], ordinary=attempt["trial"]["seal"], packet=attempt["trial"],
                   result=dict(outcome=attempt["receipt"], first=True))
        changed = deepcopy(row)
        changed["packet"]["answer"]["certificate"]["charged"] += 1
        self.assertEqual(observation(row), observation(changed))
        changed["packet"]["answer"]["certificate"]["terms"].clear()
        self.assertNotEqual(observation(row), observation(changed))
        changed = deepcopy(row)
        changed["packet"]["roots"].pop()
        self.assertNotEqual(observation(row), observation(changed))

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
