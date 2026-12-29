"""仅可读取的前提、期间必须保持的条件和末端义务不能混算。"""
from copy import deepcopy
import unittest

from scripts.v22_route_scope import bound, measure


def records():
    initial = [[1, 2, 3, 4]]
    command = [2, -1, -1]
    p = dict(step=4, kind="experiment", mode="changed", generated_arm="selected", goals=[[0, 0, 1, 5, 1]],
             selected=command, alternative=[1, -1, -1], holds=[[1, 0, 2]], before="e",
             predicted=dict(selected=[[0, 0, 5], [1, 0, 9]], alternative=[]))
    offer = dict(kind="experiment", command=command, effect=dict(guards=[[1, 0, 2], [0, 0, 1]]), plan=None)
    issued = dict(held=[[0, 2, 0, 3, 3]], status="issued")
    ticket = dict(forecast=dict(quotient=dict(held=[[2, 0]])),
                  generation=dict(programs=dict(bindings=[issued])))
    d = dict(generated_route=dict(before="e", selected=command, offer=offer), adjacent_effect=ticket)
    return d, p, initial


class ScopeTest(unittest.TestCase):
    def test_changed_condition_is_not_a_protection_violation(self):
        d, p, before = records()
        profile = bound(d, p, before)
        result = measure(profile, p, before, [[[2, 9, 8, 4]], [[5, 9, 3, 8]]], "selected")
        self.assertEqual(result["reads"]["changed"], 1)
        self.assertEqual(result["reads"]["predicted_write"], 1)
        self.assertEqual(result["external"]["unpredicted_write"], 1)
        self.assertEqual(result["external"]["changed"], 2)
        self.assertEqual(result["external"]["restored"], 1)
        self.assertEqual(result["endpoint"]["checked"], 1)
        self.assertEqual(result["endpoint"]["violations"], [])
        self.assertIsNone(result["throughout"]["preserved"])
        self.assertTrue(result["endpoint"]["preserved"])
        self.assertTrue(result["goal"])

    def test_explicit_intermediate_guard_restored_too_late(self):
        d, p, before = records()
        p["kind"] = "prepare"
        offer = d["generated_route"]["offer"]
        offer.update(kind="prepare", plan=dict(holds=p["holds"], wanted=[[0, 0, 5]]))
        profile = bound(d, p, before)
        result = measure(profile, p, before, [[[1, 8, 3, 4]], [[5, 2, 0, 4]]], "selected")
        self.assertEqual(result["throughout"]["violations"], [[1, 1, 0, 2, 8]])
        self.assertEqual(result["endpoint"]["violations"], [[2, 2, 0, 3, 0]])
        self.assertFalse(result["throughout"]["preserved"])
        self.assertFalse(result["endpoint"]["preserved"])

    def test_neither_target_inputs_nor_unissued_holds_are_eligible(self):
        d, p, before = records()
        bogus = deepcopy(d)
        ticket = bogus["adjacent_effect"]
        ticket["forecast"]["quotient"]["held"] = []
        ticket["generation"]["programs"]["bindings"][0]["status"] = "rejected"
        r = bound(bogus, p, before)
        self.assertFalse(r["endpoint"])
        self.assertFalse(r["throughout"])
        self.assertEqual(r["reads"], [[1, 0, 2]])
        p["holds"].append([0, 0, 1])
        with self.assertRaises(ValueError):
            bound(d, p, before)

    def test_conflicting_issued_target_is_exposed(self):
        d, p, before = records()
        d["adjacent_effect"]["forecast"]["quotient"]["held"] = [[0, 0]]
        r = measure(bound(d, p, before), p, before, [[[5, 9, 3, 4]]], "selected")
        self.assertTrue(r["goal"])
        self.assertEqual(r["endpoint"]["violations"], [[1, 0, 0, 1, 5]])
        self.assertEqual(r["external"]["changed"], 1)

    def test_guard_cannot_be_transferred_to_another_prefix(self):
        d, p, before = records()
        d["generated_route"]["before"] = "other"
        with self.assertRaises(ValueError):
            bound(d, p, before)
        d, p, before = records()
        before[0][1] = 9
        with self.assertRaises(ValueError):
            bound(d, p, before)

    def test_external_change_and_joint_identity_conflict_are_distinct(self):
        from scripts.v22_route_scope import inverse, totals
        d, p, before = records()
        scope = bound(d, p, before)
        arms = dict(selected=measure(scope, p, before, [[[5, 9, 1, 4]]], "selected"),
                    alternative=measure(scope, p, before, [[[1, 2, 3, 4]]], "alternative"))
        joint = inverse(p, scope, arms)
        self.assertEqual(joint["target"]["preimage"], ["selected"])
        self.assertEqual(joint["endpoint"]["preimage"], [])
        self.assertEqual(len(joint["combined"]["conflict"]), 2)
        stats = totals([dict(inverse=joint, arms=arms, scope=scope)])
        self.assertEqual(stats["joint_conflict"], 1)
        self.assertEqual(stats["selected_endpoint_violations"], 1)
        self.assertEqual(stats["selected_reads_changed"], 1)
        self.assertFalse(stats["selected_throughout_visits"])
        self.assertIsNone(inverse(dict(p, mode="replicated"), scope, arms))

    def test_rejected_preparation_creates_no_actual_duty(self):
        from scripts.v22_route_scope import totals
        d, p, before = records()
        p.update(kind="prepare", mode="retained", generated_arm="alternative", served=False,
                 goals=[[0, 0, 1, 1, 5]])
        d["generated_route"]["offer"].update(kind="prepare", command=p["alternative"],
                                            plan=dict(holds=p["holds"], wanted=[[0, 0, 5]]))
        scope = bound(d, p, before)
        arms = dict(selected=measure(scope, p, before, [[[5, 9, 3, 4]]], "selected"), alternative=None)
        stats = totals([dict(inverse=None, scope=scope, arms=arms)])
        self.assertEqual(stats["selected_throughout_violations"], 1)
        self.assertEqual(stats["assigned_throughout_violations"], 0)
        self.assertEqual(stats["assigned_throughout_visits"], 0)

    def test_broken_decision_seal_is_rejected(self):
        import json
        from hashlib import sha256
        from tests.bench.v22_route_scope import verified_decision
        raw = json.dumps(dict(command_id="cx"))
        signature = sha256(raw.encode()).hexdigest()
        p = dict(command="cx", decision_sha256=signature)
        self.assertEqual(verified_decision({}, p, {signature: raw}), dict(command_id="cx"))
        with self.assertRaises(ValueError):
            verified_decision({}, p, {signature: raw+" "})
