"""Finite proof algebra only. No environment or operation receipts are used."""
from itertools import combinations, product
import unittest

from scripts.v14_public_validation import semantic_digest
from tests.bench.v14_program_process import count_necessity, count_support_model


class CountNecessity(unittest.TestCase):
    def test_future_distinctions(self):
        def views(row):
            present = [item for item in row if item]
            return bool(present), len(present), set(present), row

        for width in range(1, 4):
            proof = count_necessity(width)
            _, _, _, _, stable = count_support_model(width)
            obligations = []
            selected = set(proof["selected"])
            for left, right in combinations(product(range(3), repeat=width), 2):
                self.assertNotEqual(stable[left], stable[right])
                columns = [i for i, (a, b) in enumerate(zip(views(left), views(right), strict=True), 1) if a != b]
                obligations.append(dict(source=[list(left), list(right)], columns=columns))
                self.assertFalse(selected.isdisjoint(columns))
            self.assertEqual(proof["requirements"], len(obligations))
            self.assertEqual(proof["digest"], semantic_digest(obligations))
            self.assertEqual(selected, {3 if width == 1 else 4})
            self.assertEqual({w["column"] for w in proof["deletion"]}, selected)
            for witness in proof["deletion"]:
                obligation = next(r for r in obligations if r["source"] == witness["source"])
                self.assertEqual(selected.intersection(obligation["columns"]), {witness["column"]})
