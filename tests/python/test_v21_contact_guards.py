"""Test all binary response tables on three bits without using the solver's search."""
from itertools import combinations, product
import unittest

from scripts.v21_contact_guards import decide, separators


class ContactPredicates(unittest.TestCase):
    def test_all_minimal_keys(self):
        examples = list(product(range(2), repeat=3))
        table = [list(col) for col in zip(*examples, strict=True)]
        # An exact copy is a genuine alternative in a different placement.
        table.append(table[1])
        for labels in product((True, False), repeat=len(examples)):
            solution = []
            for n in range(5):
                for keys in combinations(range(1, 5), n):
                    if any(set(prev).issubset(keys) for prev in solution):
                        continue
                    values = {}
                    for i, result in enumerate(labels):
                        key = tuple(table[j-1][i] for j in keys)
                        if values.setdefault(key, result) != result:
                            break
                    else:
                        solution.append(list(keys))
            found = separators(table, labels)
            self.assertEqual(found["minimal"], sorted(solution))
            self.assertEqual(found["status"], "complete")

    def test_limited_unknown_and_competing_bindings(self):
        self.assertEqual(separators([[1, 2]], [0, 1], limit=1)["status"], "limited")
        self.assertEqual(separators([[1, 1]], [0, 1])["status"], "inseparable")
        past = [[2, 2], [1, 1]]
        answers = [True, False]
        divergent = decide(past, [1, 2], [1, 1], answers)
        self.assertEqual(divergent["mode"], "unknown")
        self.assertEqual(divergent["search"]["minimal"], [[1], [2]])
        self.assertEqual(decide(past, [2, 2], [1, 1], answers)["aliases"], [[1, 2]])
        self.assertEqual(decide(past, [1, 1], [1, 1], answers)["mode"], "hold")
        unseen = decide(past, [1, 7], [1, 1], answers)
        self.assertEqual(unseen["mode"], "unknown")
        self.assertEqual(unseen["unbound"], [2])

    def test_partial_binding_does_not_authorize_either_answer(self):
        past = [[1, 1, 9], [2, 2, 9]]
        moved = [True, False]
        for i, label in enumerate(("move", "hold"), 1):
            prior = decide(past, [3, i, 9], [2, 1], moved, require_all=False)
            self.assertEqual(prior["mode"], label)
            self.assertNotIn("suggestion", prior)
            partial = decide(past, [3, i, 9], [2, 1], moved)
            self.assertEqual(partial["unbound"], [])
            self.assertEqual(partial["unmatched"], [1])
            self.assertEqual(partial["suggestion"], label)
            self.assertEqual(partial["reason"], "unbound_projection")
            self.assertEqual(partial["mode"], "unknown")
        for x, y, z in product(range(1, 4), range(1, 4), range(8, 11)):
            target = [x, y, z]
            expected = {tuple(row): label for row, label in zip(past, ("move", "hold"), strict=True)}
            for direction in (1, -1):
                result = decide(past[::direction], target, [2, 1], moved[::direction])
                self.assertEqual(result["mode"], expected.get(tuple(target), "unknown"))
