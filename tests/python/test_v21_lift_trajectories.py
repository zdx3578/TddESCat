from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v21_lift_conflicts import checked_lift_family, checked_lift_review
from scripts.v21_lift_trajectories import check_paid_trail


@unittest.skipUnless(os.environ.get("TDDE_LIFT_TRAJECTORIES"), "Julia joint trajectories")
class JointTrajectories(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(Path(os.environ["TDDE_LIFT_TRAJECTORIES"]).read_bytes())

    def test_verified_later_experiment(self):
        for key in ("collapsed", "merged", "incomplete"):
            self.assertEqual(checked_lift_family(self.data[key]), {})
        q = self.data["original"]
        visited = checked_lift_family(q)
        (marker, rows), = visited.values()
        self.assertEqual(marker, self.data["selected"]["lift_probe"])
        self.assertEqual(rows, self.data["selected"]["support"])
        offer = dict(route=2, command=[2, -1, -1], status="policy", available=True, first=[1, -1, -1],
                     preparation_rank=1, reads=3, target=4, elapsed_ns=19, allocated=97)
        review = dict(problem=marker["problem"], alternatives=[offer], route=2, selected=offer["command"])
        self.assertEqual(checked_lift_review(review, q, visited), offer["command"])
        for fault in (dict(route=1), dict(first=[2, -1, -1]), dict(preparation_rank=2)):
            with self.assertRaises(ValueError):
                checked_lift_review(dict(review, alternatives=[dict(offer, **fault)]), q, visited)

    def test_refuse_changed_scope_member_and_visit(self):
        real = self.data["real"]
        self.assertEqual(list(checked_lift_family(real)), [(2, (2, -1, -1))])
        for kind in ("missing", "path", "hypothesis", "claim", "blocked", "drop", "version", "mapping"):
            q = deepcopy(real)
            audit = q["trajectory"]
            r = audit["tested"][0]
            if kind == "missing":
                q.pop("trajectory")
            elif kind == "path":
                r["path"][0]["targets"].reverse()
            elif kind == "hypothesis":
                r["states"].reverse()
            elif kind == "claim":
                r["probes"][0]["best"] = 3
            elif kind == "blocked":
                audit["blocked"].append({})
            elif kind == "drop":
                audit["tested"].pop()
            elif kind == "version":
                q["scope"]["classes"][1]["cell"] = 19
            else:
                q["scope"]["mapping"][0]["commands"].clear()
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                checked_lift_family(q)

    def test_paid_aliases_cannot_swap(self):
        marker = self.data["selected"]["lift_probe"]
        scopes = [dict(state=i, targets=[i+3]) for i in (1, 2, 3)]
        first = dict(id=1, action=[1, -1, -1], branches=[dict(label="next", next=2)], scopes=scopes)
        end = dict(id=2, action=None, belief=[4, 5, 6])
        proof = dict(comparison={}, root=1, nodes=[first, end])
        check_paid_trail(marker, proof)
        scopes[0]["targets"], scopes[1]["targets"] = scopes[1]["targets"], scopes[0]["targets"]
        with self.assertRaises(ValueError):
            check_paid_trail(marker, proof)
