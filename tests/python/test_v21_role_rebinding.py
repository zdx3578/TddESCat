from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v21_role_rebinding import evaluate, projection
from scripts.v21_scoped_claims import receipt_root
from tests.bench.v14_computation_process import digest


class RoleRebindingTests(unittest.TestCase):
    def setUp(self):
        shape = dict(origins=[[[2, 1, 3]], [[13, 1, 3]]], targets=[[[4, 1, 3]], [[15, 1, 3]]])
        self.probe = dict(action={"id": 1}, current=[3, 0, 0, 0, 0], scope="target",
                          spec=dict(attribute=dict(origins=[[[4, 1, 3]]], targets=[[[6, 1, 3]], [[15, 1, 3]]])))
        self.rows = {"scope": dict(parent=dict(sequence=1, group="g1", event="e1"),
                                   paid=dict(id="paid", spec=dict(attribute=shape), action={"id": 1}, sequence=2,
                                             group="g2", role_sources=["parent"], answer=1, event="e2",
                                             readings=[3, 0, 0, 0, 0]))}

    def test_confirmations_and_alternatives(self):
        plan = projection(self.rows, self.rows, self.probe)
        self.assertEqual(plan["expected"], 1)
        self.assertEqual(plan["events"], ["e1", "e2"])
        self.assertFalse(evaluate(plan, 1, "g2", True)["independent"])
        self.assertFalse(evaluate(plan, 1, "g3", False)["independent"])
        self.assertTrue(evaluate(plan, 1, "g3", True)["independent"])
        self.assertEqual(evaluate(plan, 0, "g3", True)["status"], "refuted")
        self.assertEqual(evaluate(plan, None, "g3", True)["status"], "unknown")
        self.assertIsNone(projection(self.rows, self.rows, dict(self.probe, action={"id": 2})))
        self.assertIsNone(projection(self.rows, self.rows, dict(self.probe, scope="scope")))
        self.assertIsNone(projection(self.rows, self.rows, dict(self.probe, current=[3, 0, 0, 0, 1])))
        for value, status in [(0, "conflict"), (2, "unbound")]:
            rows = deepcopy(self.rows)
            rows["scope"]["paid"]["answer"] = value
            self.assertEqual(projection(rows, rows, self.probe)["status"], status)
        row = self.rows["scope"]["paid"]
        row["group"] = "g1"
        self.assertEqual(projection(self.rows, self.rows, self.probe)["status"], "dependent")
        row["sequence"] = 1
        with self.assertRaises(ValueError):
            projection(self.rows, self.rows, self.probe)

    @unittest.skipUnless(os.getenv("TDDE_TRANSLATED_ROLE"), "needs Julia role receipts")
    def test_issued_julia_results(self):
        cases = json.loads(Path(os.environ["TDDE_TRANSLATED_ROLE"]).read_bytes())
        source = cases["paid"]
        facts = {}
        for tag, group in (("paid", "g10"), ("further", "g10"), ("independent", "g14")):
            row = cases[tag]
            probe, ack, event = row["probe"], row["ack"], row["event"]
            plan = projection(facts, facts, probe)
            self.assertEqual(plan, probe["role_rebinding"])
            if plan:
                self.assertEqual(evaluate(plan, ack["answer"], group, ack["outside"]), ack["role_rebinding"])
            scope = probe["scope"]
            parent, = probe["facts"]
            address = "observation-fact/" + digest([scope, receipt_root(event)])
            facts[scope] = {parent: dict(sequence=probe["first_sequence"], group=probe["groups"][0],
                                         event=probe["events"][0]),
                            address: dict(ack, id=address, action=probe["action"], group=group,
                                          sequence=event["sequence"], readings=probe["current"])}
        self.assertNotIn("role_rebinding", source["ack"])
        self.assertEqual(cases["independent"]["ack"]["role_rebinding"]["status"], "refuted")
