"""Ablate one old response without inventing another environment outcome."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

import numpy as np

from scripts.v22_operational import response_frontier
from tests.bench.v22_role_ablation import compare, consumers, predict, withdraw
from tests.python.test_v22_handoffs import fixture


def translated():
    sample = json.loads((Path(__file__).parents[1]/"fixtures/v22_admission_translated.json").read_bytes())
    domain = sample["report"]
    before = dict(frame=[sample["frame"]], available_actions=domain["stamp"]["menu"])
    history = {r["event"]: dict(r, command=tuple(r["command"]), prior=np.array(r["prior"]), after=np.array(r["after"]))
               for r in sample["history"]}
    program, = domain["programs"]
    offer, = domain["offers"]
    old = dict(program="old", event="e4", supplier="src", question="old", action=offer["command"], origin=[4, 1],
               goals=[[4, 1, 4, 7], [5, 1, 2, 8]], observed=[7, 2])
    use = dict(event="e6", program=program["version"], supplier=offer["supplier"], question=offer["question"],
               origin=offer["origin"], action=offer["command"], members=program["pattern"], source_atoms=program["atoms"],
               positive=[4], negative=[5], goals=[[4, 1, 4, 7], [5, 1, 2, 2]])
    steps = {s["event"]: dict(step=i, event=s["event"], command=str(i), action=s["action"],
                               before=b, decision=str(i), prefix=b) for i, s, b in [(4, old, "p4"), (6, use, "u")]}
    return "e6", before, domain, steps, history, [(old, use, [4, 1], 4)]


class RoleAblation(unittest.TestCase):
    def test_only_a_real_refutation_reopens_the_query(self):
        item, = compare(*translated())
        self.assertEqual(item["role"], "positive")
        self.assertEqual(item["before"]["readings"], [["command", "binding"]])
        self.assertEqual(item["removed"]["readings"], [["command"]])
        for query in item["probes"].values():
            self.assertEqual(query["with_source"]["answer"], [7, 2])
            self.assertEqual(query["without_source"]["answer"], [7, 8])
            self.assertTrue(query["restores_error"])

    def test_wrong_reply_or_unissued_version_is_rejected(self):
        for k, v in (("observed", [7, 3]), ("origin", [3, 1]), ("action", [1, -1, -1])):
            args = translated()
            args[-1][0][0][k] = v
            with self.assertRaisesRegex(ValueError, "refutation|intervention"):
                compare(*args)
        args = translated()
        args[2]["offers"][0]["admitted"] = False
        with self.assertRaisesRegex(ValueError, "crossed issued"):
            compare(*args)

    def test_remove_every_binding_of_one_event_only(self):
        args = translated()
        history = args[4]
        pattern = ((0, 0, 4), (1, 0, 2))
        rows = [(history["e1"], (0, 1)), (history["e2"], (0, 1)),
                (history["e3"], (0, 1)), (history["e3"], (4, 1))]
        retained, table = withdraw(pattern, rows, history, "e3")
        self.assertEqual(retained, rows[:2])
        self.assertEqual(table, response_frontier(pattern, rows[:2], history))
        self.assertEqual(len(history), 5)
        with self.assertRaisesRegex(ValueError, "missing intervened"):
            withdraw(pattern, retained, history, "e3")

    def test_unknown_does_not_turn_into_a_correction(self):
        pattern = ((0, 0, 1), (1, 0, 1))
        table = response_frontier(pattern, [], {})
        result = predict(pattern, [], table, (1, -1, -1), (0, 0), 0)
        self.assertEqual(result, dict(answer=None, missing=True, conflict=False))
        table = ([dict(command=1, preceding=2)], [None], [0, 0], None, [("command",), ("preceding",)])
        result = predict(pattern, [None], table, (1, -1, -1), (0, 0), 3)
        self.assertEqual(result, dict(answer=None, missing=True, conflict=True))

    def test_index_uses_actual_supplier_payment(self):
        ledger = fixture()
        _, found = consumers(ledger)
        self.assertEqual(list(found), ["6"])
        self.assertEqual(found["6"][0][3], 1)
        altered = deepcopy(ledger)
        altered.rows[2]["payments"].clear()
        with self.assertRaisesRegex(ValueError, "unaudited payment"):
            consumers(altered)
