from copy import deepcopy
import json
import unittest

from scripts.v22_publish_pairs import derive, proof, verify
from tests.bench.v22_pair_audit import PACKAGE, ROOT, check_work, expected, panels


class PairDerivation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = ROOT/"tests/fixtures/v22_pairs"
        cls.groups = panels(cls.folder/"production.tsv.gz")
        cls.trial = json.loads((cls.folder/"trial.json").read_bytes())

    def test_rebuild_publication(self):
        stored = (ROOT/PACKAGE/"gap/pairs.proof").read_bytes()
        self.assertEqual(proof(self.folder), stored)
        self.assertEqual([len(batch) for batch in self.groups], [187, 97, 74, 79, 133])
        self.assertEqual(len({g for group in self.groups for g, *_ in group}), 11)
        with self.assertRaises(ValueError):
            derive(b"0\n")

    def test_consumed_and_withdrawn(self):
        for mode in ("installed", "withdrawn"):
            run = json.loads((self.folder/(mode+".json")).read_bytes())
            summary = verify(self.groups, run, mode)
            self.assertEqual([r[5] for r in summary], [185, 97, 14] if mode == "installed" else [0]*3)
            with self.assertRaises(ValueError):
                verify(self.groups, run)

    def test_cannot_borrow_review_or_drop_consumer(self):
        damaged = deepcopy(self.trial)
        damaged["phases"]["review"] = damaged["phases"]["derive"]
        with self.assertRaises(ValueError):
            verify(self.groups, damaged)
        duplicate = deepcopy(self.groups)
        duplicate[1][0] = (*duplicate[1][0][:2], *duplicate[0][0][2:])
        with self.assertRaisesRegex(ValueError, "earlier question"):
            verify(duplicate, self.trial)
        for field in ("parent", "questions"):
            with self.assertRaises(ValueError):
                verify(self.groups, {**self.trial, field: ""})
        damaged = deepcopy(self.trial)
        del damaged["phases"]["consume"]
        with self.assertRaises(ValueError):
            verify(self.groups, damaged)

    def test_no_unearned_savings(self):
        for mutation in ("identity", "visits", "consumer", "alteration", "time", "replicate"):
            with self.subTest(mutation=mutation):
                damaged = deepcopy(self.trial)
                stage = damaged["phases"]["derive"]
                if mutation == "identity":
                    stage["cases"][0][3] = ""
                elif mutation == "visits":
                    stage["cases"][0][4][1] = 0
                elif mutation == "consumer":
                    stage["cases"].pop()
                elif mutation == "alteration":
                    stage["work"]["mutations"] -= 1
                elif mutation == "time":
                    stage["samples"].reverse()
                    stage["median_ns"].reverse()
                else:
                    stage["samples"][0].pop()
                with self.assertRaises(ValueError):
                    verify(self.groups, damaged)

    def test_consistent_aliases_and_bounded_cost(self):
        task = [[3], [1, 1, 2], [1, 2, 2], [2], [1, 2, 1, 1, 2, 2], [2, 1, 1]]
        response = [2, 6, 1, 1, 3, 1, 1, 1, 2, 3]
        self.assertEqual(expected(3, task), ([2, 6, 1, 1, 2, 3], 1))
        self.assertEqual(check_work(3, task, response, "installed")["actual"], 6)
        with self.assertRaises(ValueError):
            check_work(3, task, response[:-1], "installed")
        with self.assertRaises(ValueError):
            check_work(3, task, response, "withdrawn")
        with self.assertRaises(ValueError):
            check_work(3, task, response[:3]+[2, 2, 0, 0]+response[7:], "installed")
