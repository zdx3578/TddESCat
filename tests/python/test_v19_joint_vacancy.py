"""Check joint vacancy columns against an exhaustive independent projection."""

import unittest
from itertools import combinations, product

from scripts.v14_joint_role_binding import vacancy_cover


class VacancyTests(unittest.TestCase):
    def test_each_triple_uses_the_least_distinguishing_columns(self):
        vectors = list(product((False, True), repeat=4))
        choices = [c for size in range(1, 5) for c in combinations(range(4), size)]
        for rows in combinations(vectors, 3):
            first = next(c for c in choices if len({tuple(r[k] for k in c) for r in rows}) == 3)
            result = vacancy_cover(rows)
            self.assertEqual(result["selected"], [k+1 for k in first])
            for witness in result["deletion"]:
                i, j = witness["source"]
                self.assertEqual([k+1 for k in first if rows[i-1][k] != rows[j-1][k]], [witness["column"]])

    def test_unseparated_and_empty(self):
        self.assertIsNone(vacancy_cover([[True], [False], [True]]))
        self.assertIsNone(vacancy_cover([[], []]))
        self.assertIsNone(vacancy_cover([]))
