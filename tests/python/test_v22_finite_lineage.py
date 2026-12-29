from collections import Counter
from copy import deepcopy
from itertools import product
import unittest

from tests.bench.v22_finite_lineage import cohort, counters, deletion_expectation, digest, shape, support_cases, verify


class FiniteLineage(unittest.TestCase):
    def test_reads_and_role_exchange_for_every_partial_domain(self):
        rows = [[*p, 1 + i] for i, p in enumerate(product(range(3), repeat=3))]
        for mask in range(32):
            known = {k for k in range(1, 6) if mask & (1 << (k-1))}
            counts = Counter()
            for a, b, c, n in rows:
                if a == b:
                    counts["agreed"] += n
                    if shape((a, b, c)) not in known:
                        counts["open"] += n
                    elif a != c:
                        counts["errors"] += n
                swapped = [b == c, a == c]
                if shape((b, a, c)) not in known:
                    counts["uncovered"] += n
                elif sum(swapped) == 1:
                    counts[swapped.index(True)] += n
            self.assertEqual(counters(rows, known),
                             dict(agreed=counts["agreed"], missed=counts["errors"], unknown=counts["open"],
                                  swap=[counts[0], counts[1], counts["uncovered"]]))

    def test_shared_endpoints_and_latest_prestate(self):
        examples = {1: {("d", "e"), ("b", "c"), ("a", "b")}, 2: {("b", "c")}, 3: {("d", "e")}}
        first, full, second, _, third, _ = list(support_cases(examples, "e"))
        self.assertEqual(first["removed"], ["b"])
        self.assertEqual(first["lost"], [2])
        self.assertEqual(full["lost"], [1, 2, 3])
        self.assertEqual(second["lost"], [2])
        self.assertEqual(third["removed"], ["d"])
        self.assertEqual(third["lost"], [3])

    def test_deduplicate_only_identical_histories_and_programs(self):
        def stream(history="x", program="A", value=1, cut=False):
            counts = dict(calls=1, missed=value, unknown=0)
            if cut:
                counts["all_withdrawn"] = 2
            return dict(game="g", compared=counts), [dict(history=history, programs=program, counts=counts)]
        cases = [stream(), stream(cut=True), stream("x", "B", 2), stream("y"), stream(cut=True)]
        report = cohort(cases)
        self.assertEqual((report["histories"], report["streams"], report["games"]), (2, 5, 1))
        self.assertEqual(report["raw"], dict(calls=5, missed=6, unknown=0, all_withdrawn=4))
        self.assertEqual(report["distinct"], dict(calls=3, missed=4, unknown=0, all_withdrawn=2))
        with self.assertRaises(ValueError):
            cohort([*cases, stream(value=3)])
        with self.assertRaises(ValueError):
            cohort([])
        with self.assertRaises(ValueError):
            cohort([(cases[0][0], cases[1][1])])

    def test_alternatives_are_all_or_nothing(self):
        examples = {1: {("a", "b"), ("c", "d")}, 2: {("e", "f")}}
        first, full, *_ = support_cases(examples, "g")
        self.assertEqual(first["alternatives"], [1, 1])
        self.assertEqual(first["sources"], ["c", "d", "e", "f"])
        self.assertTrue(first["live"])
        self.assertFalse(full["live"])

    def test_no_retroactive_use_and_no_implied_opportunity(self):
        rows = [dict(at=i, before=f"e{i-1}", event=f"e{i}", rows=[[a, b, c, 1]])
                for i, (a, b, c) in enumerate([(0, 0, 0), (1, 1, 1), (0, 1, 2)], 1)]
        self.assertIsNone(deletion_expectation(rows, None))
        challenge = deletion_expectation(rows, 3)
        self.assertEqual([v["shape"] for v in challenge["cases"]], [1, 1])
        self.assertNotIn("e2", challenge["cases"][1]["removed"])
        with self.assertRaises(ValueError):
            deletion_expectation(rows[::-1], 3)

    def test_incomplete_or_substituted_evidence(self):
        rows = [dict(at=i, before=f"e{i-1}", event=f"e{i}", rows=[[i, i, i+1, 2]]) for i in range(1, 4)]
        binding = dict(inputs=digest(rows), producer="version", count=3)
        request = dict(rows=rows, target=3)
        expected = dict(binding=binding, results=[dict(at=1, paid=None), dict(at=2, paid=None),
                                                  dict(at=3, paid=counters(rows[-1]["rows"], [2]))],
                        challenge=deletion_expectation(rows, 3))
        self.assertEqual(verify(request, expected, expected)["compared"]["missed"], 2)
        for change in ("result", "order", "evidence", "epoch", "proof", "detached", "cut", "swap"):
            data, answer = deepcopy(request), deepcopy(expected)
            if change == "result":
                answer["results"].pop()
            if change == "order":
                answer["results"].reverse()
            if change == "evidence":
                data["rows"][0]["rows"][0][0] = 3
            if change == "epoch":
                answer["binding"]["producer"] += "new"
            if change == "proof":
                answer["challenge"]["cases"][0]["live"] = True
            if change == "detached":
                answer["challenge"]["detached"] = False
            if change == "cut":
                answer["challenge"]["cases"].pop()
            if change == "swap":
                answer["results"][-1]["paid"]["swap"][0] += 1
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify(data, expected, answer)


if __name__ == "__main__":
    unittest.main()
