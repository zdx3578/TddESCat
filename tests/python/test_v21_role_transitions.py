from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from scripts.v21_role_transitions import _plan, address, pay, propose, training, verify


class TestTransitionForecasts(unittest.TestCase):
    def setUp(self):
        self.key = (1, 1, 1, 1, 3, 0)
        self.source = {i: dict(game=g, root="r"+g, value=value, columns=(x, 1, 1, y, 3, 0), event=g,
                               before=g+"-1", views=[g+"1", g+"2"], parents=[g+"-1"], ancestry=["prev"+g],
                               point=False)
                       for i, (g, x, y, value) in enumerate([
                           ("a", 1, 1, "replaced"), ("b", 1, 1, "replaced"),
                           ("c", 2, 1, "partial"), ("d", 1, 2, "retained")], 1)}

    def test_every_kept_column_needs_a_contradicting_row(self):
        r = _plan(self.source, tuple(self.source), self.key)
        p, = r["proofs"]
        self.assertEqual(p["opposite"], [3, 4])
        self.assertEqual(p["mask"], 9)
        self.assertEqual(p["origins"], ["a", "b"])
        self.assertEqual(_plan(self.source, (1, 3, 4), self.key)["proofs"], [])
        self.assertEqual(_plan(self.source, (1, 2), self.key[:-2]+(0, 0))["status"], "missing_history")
        self.source[2]["game"] = "a-2"
        self.assertEqual(_plan(self.source, tuple(self.source), self.key)["proofs"], [])

    def test_only_real_independent_conflicts_retire_an_address(self):
        p, = _plan(self.source, tuple(self.source), self.key)["proofs"]
        votes = [dict(status="probe", expected="replaced", proofs=[dict(p, removed=[])])]
        packet = dict(action=dict(id=2), root="target", binding=[dict(columns=self.key)])
        retired = defaultdict(set)
        for group in (None, "another", "confirmed"):
            receipt = dict(event="confirmed", group=group, values=["retained"])
            report = pay(dict(packet=packet, votes=votes), receipt, retired, defaultdict(Counter), Counter())
            self.assertEqual(report["withdrawals"], [[1, 1]] if group == "confirmed" else [])
            self.assertEqual(bool(retired), group == "confirmed")
        self.assertEqual(retired[address(2, self.key, p)], {"confirmed"})
        self.assertNotIn(address(1, self.key, p), retired)

    def test_equivalent_frame_exclusion_and_missing_sources(self):
        packet = dict(game="held", action=dict(id=1), root="new", views=["b2"], before="turn",
                      parents=["p"], ancestry=["old"], binding=[dict(columns=self.key)])
        no = propose(dict(receipt=None), self.source, packet, {}, {}, 1)
        self.assertIsNone(no["votes"])
        self.assertEqual(no["eligible"], 3)

    @unittest.skipUnless(os.getenv("TDDE_TRANSITIONS") and os.getenv("TDDE_ORDER_INPUTS"), "needs original transfers")
    def test_held_out_forecasts_and_all_their_witnesses(self):
        paths = sorted(Path(os.environ["TDDE_ORDER_INPUTS"]).glob("*/*/public"))
        lines = Path(os.environ["TDDE_TRANSITIONS"]).read_text().splitlines()
        limit = json.loads(lines[0])["limit"]
        data = training(paths, limit)
        with patch("scripts.v21_role_transitions.training", return_value=data):
            r = verify(paths, limit, iter(lines))
            self.assertEqual(len(r["folds"]), len(paths))
            self.assertGreater(r["counts"]["withdrawals"], 0)
            for i, line in enumerate(lines):
                row = json.loads(line)
                if row.get("kind") == "before" and any(v["proofs"] for v in row["value"]["votes"]):
                    p = next(v["proofs"][0] for v in row["value"]["votes"] if v["proofs"])
                    p["evidence"] = "0"*64
                    with self.assertRaisesRegex(ValueError, "forecast"):
                        verify(paths, limit, iter(lines[:i]+[json.dumps(row)]))
                    break
            else:
                self.fail("No projection to check")
