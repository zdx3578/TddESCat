from copy import deepcopy
import json
import unittest

from scripts.v22_publish_demand import derive, proof, verify
from tests.bench.v22_demand_audit import PACKAGE, ROOT, STAGES, batches, check_column_replies


class DemandDerivation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = ROOT/"tests/fixtures/v22_demand"
        cls.groups = batches(cls.folder.parent/"v22_pairs/production.tsv.gz", cls.folder/"transfer.json.gz")
        cls.trial = json.loads((cls.folder/"trial.json").read_bytes())

    def test_covered_aliases_replay_stale_prefix_and_charge(self):
        # The two copies of the first reading must remain distinct winners.
        body = [[3], [1, 1, 2], [1, 2, 1], [2], [1, 2, 1, 1, 1, 2], [1, 2, 1]]
        panel = [[("source", 1, 3, body, None)]]
        replies = [
            [1, 0, 2, 0, 9, 0, 2, 0, 0, 1, 1],
            [2, 3, 2, 2, 0, 0, 0, 0, 0, 1, 1],
            [3, 3, 2, 2, 3, 0, 0, 2, 0, 1, 1],
            [4, 3, 2, 2, 0, 3, 0, 0, 0, 1, 1],
        ]

        def audit(values, mode="installed"):
            queue = iter(values)
            return check_column_replies(lambda *_: next(queue), mode, panel)["totals"]

        self.assertEqual(audit(replies), dict(queries=4, positions=4, names=8, deferred=2, restored=2))
        self.assertEqual(audit([[0]], "ancestor"), dict(unavailable=1))
        with self.assertRaises(ValueError):
            audit(replies, "ancestor")
        for i, j in ((0, 6), (1, 1), (2, 7), (3, 5), (3, 8), (3, 9), (3, 10)):
            other = deepcopy(replies)
            other[i][j] += 1
            with self.assertRaises(ValueError):
                audit(other)
        for invalid in ([1, 1], [1, 2], [], [0]):
            with self.assertRaises(ValueError):
                audit([replies[0][:-1]+invalid])

    def test_rebuild_parent_and_child(self):
        package = ROOT/PACKAGE/"gap"
        self.assertEqual(proof(self.folder), (package/"demand.proof").read_bytes())
        self.assertEqual([len(g) for g in self.groups], [74, 79, 133, 42, 28])
        parent = (package/"pairs.proof").read_bytes()
        for damaged in (b"0\n", b"\n".join(parent.splitlines()[:-1]),
                        parent.replace(b"10 1 0 0", b"10 1 1 0", 1)):
            with self.assertRaises(ValueError):
                derive(damaged)

    def test_install_and_retract_each_generation(self):
        for mode in ("installed", "withdrawn", "ancestor"):
            report = json.loads((self.folder/(mode+".json")).read_bytes())
            receipts = verify(self.groups, report, mode)
            self.assertEqual([row[5] for row in receipts],
                             [len(g) for g in self.groups] if mode == "installed" else [0]*len(STAGES))
            with self.assertRaises(ValueError):
                verify(self.groups, report)

    def test_reject_wrong_provenance_and_partial_receipts(self):
        for name in ("parent", "transfer", "questions"):
            with self.assertRaises(ValueError):
                verify(self.groups, {**self.trial, name: ""})
        bad = deepcopy(self.trial)
        del bad["phases"]["transfer_consume"]
        with self.assertRaises(ValueError):
            verify(self.groups, bad)
        bad = deepcopy(self.trial)
        bad["phases"]["consume"]["cases"].pop()
        with self.assertRaises(ValueError):
            verify(self.groups, bad)

    def test_reject_forged_work_and_slower_release(self):
        for i in range(9):
            bad = deepcopy(self.trial)
            bad["phases"]["consume"]["cases"][0][4][i] += 1
            with self.subTest(i=i), self.assertRaises(ValueError):
                verify(self.groups, bad)
        for phase in ("consume", "transfer_review"):
            bad = deepcopy(self.trial)
            row = bad["phases"][phase]
            row["samples"].reverse()
            row["median_ns"].reverse()
            with self.assertRaisesRegex(ValueError, "insufficient savings"):
                verify(self.groups, bad)
