from copy import deepcopy
import json
from pathlib import Path
import unittest

from scripts.v22_publish_fold import proof, seal
from tests.bench.v22_joint_audit import reference, split
from tests.bench.v22_joint_tasks import matrices


ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT/"tests/fixtures/v22_joint_fold"


class FiniteFold(unittest.TestCase):
    def test_authority_and_counterexamples(self):
        columns = [[3, 1, 3, 3], [1, 3, 2, 3]]
        self.assertEqual(reference([2]*4, columns), [1, 1, 0, 4, 3])
        self.assertEqual(reference([2, 2, 1, 1], columns), [0, 0, 2, 1, 2])
        self.assertEqual(reference([2, 2, 1, 1], [*columns, columns[0]]), [0, 0, 2, 1, 2])
        self.assertEqual(reference([1]*4, columns), [0, 0, 0])
        self.assertEqual(reference([2, 2, 1, 1], columns[1:]), [1, 0, 0, 2])
        self.assertEqual(reference([2], [[2], [1]]), [0, 0, 1, 2])
        for bad in ([], [[0]], [[4]], [[1, 3]]):
            with self.assertRaises(ValueError):
                reference([2], bad)

    def test_covered_sources(self):
        rows = [(dict(command=[6, 2, 2]), dict(targets=[(3, 4, 1, 5), (5, 6, 1, 5)], negative=[]))]
        counts = dict(joint_computations=1, joint_commands=1, joint_members=2,
                      joint_columns=1, joint_uses=1, incompatible=0)
        status = dict(anchor=1, selected=[1], unknown=[], core=[])
        proof_row = dict(order=[1], proofs=[status])
        self.assertEqual(matrices(rows, proof_row, counts),
                         {((3,),): [dict(rows=[0], owners=[0], rivals=[], obligations=[1, 1])]})
        with self.assertRaises(ValueError):
            matrices(rows, proof_row, dict(counts, joint_computations=2))
        status["selected"] = []
        with self.assertRaises(ValueError):
            matrices(rows, proof_row, counts)

    def test_no_credit_for_repeated_problems(self):
        sets, counts = split(FIXTURE/"pure.jsonl.gz")
        self.assertEqual([len(s) for s in sets], [674, 148, 8])
        self.assertEqual((counts["calls"], counts["uses"], counts["distinct"]), (3930, 11361, 830))
        keys, games = set(), set()
        for tasks in sets:
            here = {t["source"][0] for t in tasks}
            self.assertFalse(games.intersection(here))
            games.update(here)
            for item in tasks:
                self.assertNotIn(item["key"], keys)
                keys.add(item["key"])
        self.assertEqual(proof(FIXTURE), (ROOT/"gap/ActionCognition/gap/goal.proof").read_bytes())

    def test_release_boundaries(self):
        original = json.loads((FIXTURE/"verification.json").read_bytes())
        for change in ("control", "prior", "scope", "duplicate", "timing", "regression", "withdrawal", "nonfinite"):
            report = deepcopy(original)
            row = report["records"][1]
            if change == "control":
                report["control"] = True
            elif change == "prior":
                report["parent"] = "other"
            elif change == "scope":
                row["source"] = original["records"][0]["source"]
            elif change == "duplicate":
                report["records"].append(row)
            elif change == "timing":
                row["median_ns"][1] -= 1
            elif change == "regression":
                for m in row["results"][1]:
                    m["total_ns"] = int(row["median_ns"][0]*2)
                row["median_ns"][1] = row["median_ns"][0]*2
            elif change == "withdrawal":
                report["altered"] -= 1
            else:
                row["results"][1][0]["runtime_ns"] = True
            with self.subTest(change=change), self.assertRaises(ValueError):
                seal(FIXTURE/"pure.jsonl.gz", report)
