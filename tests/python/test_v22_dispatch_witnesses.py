"""Fixed-demand root removal, first service and complete joint memberships."""
from copy import deepcopy
from unittest import TestCase

import numpy as np

from scripts.v22_generated_reads import original
from tests.bench.v22_dispatch_witnesses import clauses, erase, layer, leading


def roots():
    return {name: dict(step=i, command=[2, -1, -1], group=("a" if name == "b" else name))
            for i, name in enumerate("abcdefg", 1)}


def effect():
    return dict(id="prog", members=[[0, 0], [1, 0]], value=4, prior=1, guards=[], phase=0, sources=["a", "b"],
                evidence=[dict(value=4, sources=["a", "b"])], rivals=[])


def experiment():
    e = effect()
    e.update(rivals=[6], sources=["a", "b", "c"], evidence=[*e["evidence"], dict(value=6, sources=["c"])])
    return dict(scope="experiment", command=[2, -1, -1], kind="experiment", effect=e, trial=dict(answers=[4, 6]))


def prepare():
    e = effect()
    e.update(guards=[[0, 0, 1], [1, 0, 1], [2, 0, 9]],
             guard_witnesses=[dict(guard=[2, 0, 9], source="b", counterexample="c")])
    plan = dict(caller=[2, -1, -1], wanted=[[0, 0, 1], [1, 0, 1]], holds=[[2, 0, 9]],
                sources=["a", "b", "d", "e", "f"])
    offer = dict(scope="prepare", command=[1, -1, -1], kind="prepare", effect=e, plan=plan)
    table = [dict(members=[[0, 0]], phase=0, evidence=[dict(value=1, sources=["d", "f"])]),
             dict(members=[[1, 0]], phase=0, evidence=[dict(value=1, sources=["e", "f"])])]
    samples = []
    for name in "abcg":
        positive = name in "ab"
        before = np.array([1, 1, 9 if positive else 8], dtype=np.uint8)
        after = np.array([4 if positive else 1, 4, 9 if positive else 8], dtype=np.uint8)
        samples.append(original(dict(event_id=name, before_ref="-"), plan["caller"], before, [after]))
    return offer, table, samples


class Witnesses(TestCase):
    def test_deleting_an_event_and_its_confirmation_group_do_not_coincide(self):
        role = clauses(experiment(), [], [], 3)
        current, removed = [2, -1, -1], [5, -1, -1]
        result = layer(role, roots(), current, removed)
        self.assertEqual(result["one"]["a"]["choice"], current)
        self.assertEqual(result["one"]["a"]["rebound"], {"answer": "b"})
        self.assertEqual(result["one"]["c"]["choice"], removed)
        self.assertEqual(result["confirmation"]["a"]["choice"], removed)
        self.assertEqual(result["equivalent"]["answer"]["lost"], ["answer"])
        self.assertEqual(result["all"]["choice"], removed)
        self.assertEqual(result["restored"]["choice"], current)
        self.assertEqual(len(result["one"]), 3)
        self.assertRaises(ValueError, erase, role, {"outside"}, current, removed)
        other = roots()
        other["a"]["group"] = None
        self.assertEqual(layer(role, other, current, removed)["unconfirmed"], ["a"])

    def test_preparation_needs_one_event_for_all_wanted_members_and_counterexamples(self):
        offer, table, samples = prepare()
        role = clauses(offer, table, samples, 3)
        self.assertEqual(role["preparation"]["roots"], ["f"])
        self.assertEqual(role["guard:2:0"]["roots"], ["c", "g"])
        self.assertEqual(role["answer"]["roots"], ["a", "b"])
        table[0]["evidence"][0]["sources"].remove("f")
        self.assertRaisesRegex(ValueError, "joint", clauses, offer, table, samples, 3)
        offer, table, samples = prepare()
        offer["effect"]["guard_witnesses"][0]["counterexample"] = "d"
        self.assertRaises(ValueError, clauses, offer, table, samples, 3)

    def test_successor_keeps_the_first_actual_payment_and_every_prior_role(self):
        offer, table, samples = prepare()
        first = clauses(offer, table, samples, 3)
        offer.update(kind="continue", command=offer["plan"]["caller"], opened="e", effect=effect())
        self.assertRaises(ValueError, clauses, offer, [], samples, 3)
        roles = clauses(offer, [], samples, 3, opening=("e", first))
        self.assertEqual(roles["opened"]["roots"], ["e"])
        self.assertEqual(roles["earlier/preparation"]["roots"], ["f"])
        self.assertEqual(layer(roles, roots(), [2, -1, -1], [2, -1, -1])["one"]["f"]["changed"], False)
        self.assertEqual(layer(roles, roots(), [2, -1, -1], [5, -1, -1])["one"]["f"]["lost"],
                         ["earlier/preparation"])

    def test_relabelled_sources_and_partial_experiments_fail_closed(self):
        for field, value in (("sources", ["a", "b"]), ("rivals", []), ("phase", 1)):
            offer = deepcopy(experiment())
            offer["effect"][field] = value
            self.assertRaises(ValueError, clauses, offer, [], [], 3)
        offer = experiment()
        offer["effect"]["evidence"][0]["sources"].append("a")
        self.assertRaises(ValueError, clauses, offer, [], [], 3)
        role = clauses(experiment(), [], [], 3)
        missing = roots()
        missing.pop("b")
        self.assertRaises(ValueError, layer, role, missing, [2, -1, -1], [1, -1, -1])

    def test_indirect_command_and_passive_credit_are_not_intervention_proof(self):
        case = dict(mode="changed", selected=[2, -1, -1], alternative=[1, -1, -1], without=[1, -1, -1],
                    generated_arm="selected", served=True)
        self.assertTrue(leading(case))
        self.assertFalse(leading(dict(case, mode="indirect")))
        self.assertFalse(leading(dict(case, generated_arm="alternative")))
        self.assertFalse(leading(dict(case, without=[1, 1, 1])))
        self.assertFalse(leading(dict(case, served=False)))
        self.assertFalse(leading(dict(case, companion=True)))

    def test_independence_requires_confirmation_outside_all_training_roles(self):
        from tests.bench.v22_dispatch_witnesses import provenance

        events = roots()
        invoice = layer(clauses(experiment(), [], [], 3), events, [1, -1, -1], [5, -1, -1])
        self.assertEqual(provenance(invoice, None)["coverage"], "unknown")
        self.assertEqual(provenance(invoice, "a")["coverage"], "overlap")
        self.assertEqual(provenance(invoice, "a")["unavailable"], ["answer"])
        self.assertEqual(provenance(invoice, "z")["coverage"], "separate")
        events["b"]["group"] = None
        partial = layer(clauses(experiment(), [], [], 3), events, [1, -1, -1], [5, -1, -1])
        self.assertEqual(provenance(partial, "z")["coverage"], "unknown")
        self.assertEqual(provenance(partial, "z")["unavailable"], [])
        self.assertEqual(provenance(partial, "a")["unavailable"], ["answer"])
        self.assertEqual(provenance(partial, "c")["unavailable"], ["rival:6"])
        self.assertTrue(partial["confirmation"]["a"]["rebound"])
        self.assertEqual(provenance(partial, "z")["unknown_groups"], ["b"])

    def test_first_frame_is_not_silently_relabelled_as_a_successful_action(self):
        from tests.bench.v22_dispatch_witnesses import bases, provenance

        offer = experiment()
        offer["trial"]["events"] = ["d"]
        invoice = layer(clauses(offer, [], [], 3), roots(), [1, -1, -1], [5, -1, -1])
        histories = roots()
        histories["d"]["group"] = "payment"
        result = bases(["r", "a", "b", "c", "d"], offer, invoice, histories, "payment")
        self.assertEqual(result["anchor"], "r")
        self.assertEqual(result["declaration"], "overlap")
        self.assertEqual(result["training"], "overlap")
        self.assertEqual(result["extra"], ["d"])
        self.assertEqual(provenance(invoice, "payment")["coverage"], "separate")
        self.assertRaises(ValueError, bases, ["r", "a", "b", "c"], offer, invoice, histories, "payment")
        self.assertRaises(ValueError, bases, ["r", "a", "b", "c", "x", "d"], offer, invoice, histories, "payment")
