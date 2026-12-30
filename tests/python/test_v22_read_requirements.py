"""用直接穷举、预算截断与端口撤回核验有类型读者的独立复算。"""
from collections import Counter
from copy import deepcopy
from itertools import combinations_with_replacement, product
from unittest import TestCase

import numpy as np

from scripts.v22_read_requirements import evaluate, solve


def brute(rows, answers):
    columns = list(zip(*rows))
    direct = Counter(col[-1] for col in columns if col[:-1] == answers)
    if direct:
        return direct
    totals = Counter()
    for a, b in combinations_with_replacement(columns, 2):
        equal = [x == y for x, y in zip(a, b)]
        for left, right in product(columns, repeat=2):
            result = tuple(x if yes else y for yes, x, y in zip(equal, left, right))
            if result[:-1] == answers:
                totals[result[-1]] += 1
    return totals


class TypedRequirements(TestCase):
    def setUp(self):
        self.sites = [9, 12, 31, 35, 0]
        self.table = np.array([[1, 1, 1, 1, 1], [1, 1, 2, 2, 1], [4, 5, 2, 8, 4],
                               [9, 9, 6, 7, 6], [4, 5, 2, 8, 4]], np.uint8).T
        self.answers = [4, 5, 6, 7]

    def run_case(self, mask=(), **kwargs):
        keep = [j for j, site in enumerate(self.sites) if site not in mask]
        ids = [self.sites[j] for j in keep]
        return solve(ids, self.table[:, keep], self.answers, **kwargs)

    def test_agreement_and_alternatives(self):
        plan = self.run_case()
        self.assertEqual(plan["status"], "agreed")
        self.assertEqual(plan["counts"], [[4, "2"]])
        self.assertEqual(plan["classes"], 4)
        self.assertEqual((plan["spent"], plan["calls"]), (151, 39))
        expected = dict(sites=[9, 12, 31, 35], ops=[["equal_colour", [1, 2]],
                                                     ["select_colour", [5, 3, 4]]], root=6)
        self.assertEqual(plan["program"], expected)
        self.assertEqual(evaluate(expected, self.sites, self.table), [*self.answers, 4])
        self.table[-1, -1] = 8
        rival = self.run_case()
        self.assertEqual(rival["status"], "split")
        self.assertEqual(rival["counts"], [[4, "1"], [8, "1"]])
        self.assertIsNone(rival["program"])
        self.assertEqual(self.run_case([0])["counts"], [[4, "1"]])
        alternate = self.run_case([31])
        self.assertEqual(alternate["counts"], [[8, "1"]])
        self.assertEqual(evaluate(alternate["program"], self.sites, self.table), [*self.answers, 8])
        self.assertEqual(self.run_case([31, 0])["status"], "no_match")
        self.assertEqual(self.run_case(self.sites)["status"], "unknown")

    def test_exhaustive_alias_counts_and_values(self):
        ids = [9, 0, 1]
        for flat in product((0, 1), repeat=9):
            rows = tuple(zip(*(iter(flat),) * 3))
            table = np.asarray(rows, np.uint8)
            for labels in product((0, 1), repeat=2):
                expected = brute(rows, labels)
                plan = solve(ids, table, labels)
                status = "no_match" if not expected else "agreed" if len(expected) == 1 else "split"
                self.assertEqual(plan["status"], status)
                self.assertEqual(plan["solutions"], str(sum(expected.values())))
                self.assertEqual(plan["counts"], [[k, str(expected[k])] for k in sorted(expected)])
                if status == "agreed":
                    self.assertEqual(evaluate(plan["program"], ids, table), [*labels, next(iter(expected))])
                else:
                    self.assertIsNone(plan["program"])

    def test_first_depth_only_and_full_byte_domain(self):
        table = np.array([[200, 200, 2], [255, 255, 9], [175, 175, 2]], np.uint8)
        plan = solve([8, 0, 3], table, np.array([200, 255], np.uint8))
        self.assertEqual(plan, dict(status="agreed", spent=9, calls=0, classes=2, solutions="2",
                                    counts=[[175, "2"]], program=dict(sites=[8], ops=[], root=1)))
        table[2, 1] = 255
        self.assertEqual(solve([8, 0, 3], table, [200, 255])["counts"], [[175, "1"], [255, "1"]])
        self.assertEqual(solve([0], table[-1:, :1], [])["status"], "unknown")

    def test_every_budget_boundary(self):
        full = self.run_case()
        for budget in range(1, full["spent"]):
            plan = self.run_case(budget=budget)
            self.assertEqual(plan["status"], "incomplete")
            self.assertLessEqual(plan["spent"], budget)
            self.assertEqual(plan["counts"], [])
            self.assertIsNone(plan["classes"])
            self.assertIsNone(plan["solutions"])
            self.assertIsNone(plan["program"])
        self.assertEqual(self.run_case(budget=full["spent"]), full)
        self.assertEqual(self.run_case(budget=24)["spent"], 0)
        self.assertEqual(self.run_case(budget=29)["spent"], 25)
        # Native charge boundaries include interruptions inside a partial
        # equality pair and inside the conditional probe of a demanded slot.
        for budget, spent, calls in ((36, 35, 2), (72, 70, 19), (84, 81, 24), (132, 129, 36), (144, 144, 38)):
            clipped = self.run_case(budget=budget)
            self.assertEqual((clipped["spent"], clipped["calls"]), (spent, calls))

    def test_witness_in_original_address_order(self):
        data = np.array([[0, 0, 1], [0, 1, 1], [1, 1, 0], [1, 1, 0]], np.uint8)
        plan = solve([44, 22, 0], data, [1, 0, 0])
        program = dict(sites=[0, 22, 44], ops=[["equal_colour", [2, 3]], ["select_colour", [4, 1, 3]]], root=5)
        self.assertEqual(plan, dict(status="agreed", spent=97, calls=11, classes=3, solutions="2",
                                    counts=[[0, "2"]], program=program))
        self.assertEqual(evaluate(program, [0, 22, 44], data[:, ::-1]), [1, 0, 0, 0])

    def test_repeated_addresses_are_not_a_cartesian_product(self):
        table = self.table[:, :4]
        n = 1024
        small = solve(range(4), table, self.answers)
        many = solve(range(4*n), np.tile(table, (1, n)), self.answers)
        self.assertEqual(many["solutions"], str(n**4))
        self.assertEqual(many["spent"], small["spent"] + 5*(4*n-4))
        self.assertEqual(many["calls"], small["calls"])
        self.assertEqual(many["program"], small["program"])

    def test_unbound_and_tampered_inputs(self):
        for sites, data, labels, limit in [
            ([0, 0, 5, 7, 1], self.table, self.answers, 5),
            ([-1, 0, 5, 7, 1], self.table, self.answers, 5),
            ([True, 0, 5, 7, 1], self.table, self.answers, 5),
            (self.sites, self.table, [1, 2, 3, 256], 500),
            (self.sites, self.table, [1, False, 3, 4], 500),
            (self.sites, self.table[:-1], self.answers, 500),
            (self.sites, self.table.astype(bool), self.answers, 500),
            (self.sites, self.table, self.answers, 0),
            (self.sites, self.table, self.answers, True),
        ]:
            with self.assertRaises(ValueError):
                solve(sites, data, labels, limit)
        program = self.run_case()["program"]
        for key, changed in [("root", 5), ("root", True), ("sites", [12, 9, 31, 35]),
                             ("sites", [9, 12, 31, 36]), ("sites", [9, 12, 31, 31]),
                             ("ops", [["equal_colour", [2, 1]], ["select_colour", [5, 3, 4]]]),
                             ("ops", [["equal_colour", [1, 6]], ["select_colour", [5, 3, 4]]]),
                             ("ops", [["equal_colour", [1, 2]], ["select_colour", [2, 3, 4]]]),
                             ("ops", [["equal_truth", [1, 2]], ["select_colour", [5, 3, 4]]])]:
            bad = deepcopy(program)
            bad[key] = changed
            with self.assertRaises(ValueError):
                evaluate(bad, self.sites, self.table)
