from fractions import Fraction as F
from itertools import product
import unittest

from scripts.v19_joint_evidence import public_guarantee


class JointEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.scope = ("known-prefix", 1)
        self.worlds = [dict(signal=i, scope=self.scope, payoffs={"left": 1-i, "right": i}) for i in (0, 1)]
        self.total = [dict(scope=self.scope, indices=[0, 1], mass=1)]

    def solve(self, **kwargs):
        return public_guarantee(self.worlds, self.total, scope=self.scope, complete=True, **kwargs)

    def test_public_row_and_common_coupling(self):
        mask = {0: "hidden", 1: "hidden"}
        direct = self.solve(mask=mask)
        mixed = self.solve(mask=mask, mixed=True)
        self.assertEqual(direct["observed"]["value"], 1)
        self.assertEqual(direct["gain"], 1)
        self.assertEqual(mixed["gain"], F(1, 2))
        self.assertEqual(mixed["masked"]["policy"]["hidden"], dict(left=F(1, 2), right=F(1, 2)))
        self.assertEqual(mixed["couplings"], 2)
        self.assertEqual(self.solve(max_work=1)["status"], "work_limit")

    def test_impossible_local_tables_with_full_pair_support(self):
        triples = list(product((0, 1), repeat=3))
        worlds = [dict(signal="shared", scope=self.scope, payoffs={"ask": 1}) for _ in triples]
        tables = [dict(indices=[i for i, t in enumerate(triples) if t[a] != t[b]],
                       scope=self.scope, mass=F(9, 10)) for a, b in [(0, 1), (0, 2), (1, 2)]]
        result = public_guarantee(worlds, tables, scope=self.scope, complete=True)
        self.assertEqual(result["status"], "inconsistent_marginals")
        self.assertEqual(result["core"], [0, 1, 2])
        for i, weights in result["deletion"].items():
            self.assertEqual(sum(weights), 1)
            self.assertGreaterEqual(min(weights), 0)
            for j, row in enumerate(tables):
                self.assertEqual(sum(weights[k] for k in row["indices"]) == row["mass"], i != j)
        duplicate = public_guarantee(worlds, [*tables, tables[0]], scope=self.scope, complete=True)
        self.assertEqual(duplicate["core"], [1, 2, 3])
        self.assertEqual(set(duplicate["deletion"]), {1, 2, 3})
        for row in tables:
            row["mass"] = F(2, 3)
        self.assertEqual(public_guarantee(worlds, tables, scope=self.scope, complete=True)["status"], "solved")

    def test_evidence_boundaries_and_negative_rewards(self):
        self.assertEqual(public_guarantee(self.worlds, None, scope=self.scope, complete=True)["status"], "incomplete")
        self.assertEqual(public_guarantee(self.worlds, self.total, scope=self.scope)["status"], "incomplete")
        self.worlds[0]["payoffs"] = {"left": -3}
        self.worlds[1]["payoffs"] = {"right": -1}
        self.assertEqual(self.solve(mixed=True)["observed"]["value"], -3)
        self.worlds[0]["signal"] = 1
        self.assertEqual(self.solve()["status"], "no_common_action")
        self.total[0]["scope"] = ("other", 1)
        self.assertEqual(self.solve()["status"], "scope_mismatch")


if __name__ == "__main__":
    unittest.main()
