"""Role-erased induction and independent retest of a restricted projection."""
from copy import deepcopy
from collections import Counter
from types import SimpleNamespace
import unittest

from scripts.v22_generated_methods import method_definition
from scripts.v22_ordered_revisions import OrderRevisions, apply_generator, constraints, derive, generator
from scripts.v22_paid_orders import OrderPayments
from scripts.v22_revision_binding import learn, problem
from tests.bench.v22_ordered_effects import full_scan, independent_value
from tests.bench.v22_ordered_retraction import branches, typed_digest


def witness(name, purpose, at):
    return dict(scope=name, purpose=purpose, at=at, roots=[name], query=[0, 3, 2], actual=1,
                rows=[[0, 3, 2], [0, 4, 2]], target=[1, 0], ports=[1], failure=None)


def material():
    a, b = witness("x", "A", 5), witness("y", "B", 15)
    q = problem([[80, 1, 0, 0, 8, 4], [80, 3, 6, 1, 7, 3], [80, 3, 4, 1, 7, 3]], [0, 6, 0], [1])
    d = dict(purpose="C", generation=1, parent="prior", definition=method_definition(1, learn(a, b)),
             at=11, roots=["z"], question=q, domain=(("x", 1, 2), 80, 1), event="z", guard=3, value=1,
             operands=[[80, 3, x, 1, 7, 3] for x in (6, 7, 6)], supported=[6, 7, 6], failed=4, actual=0)
    return a, b, d


class OrderedTests(unittest.TestCase):
    def test_link_payment_requires_the_old_paid_correction_and_later_independent_grant(self):
        a, b, d = material()
        ledger = OrderRevisions()
        ledger.requests["job"] = dict(d, reader="old", map="visible", old_expected=9,
                                      confirmed=dict(at=9, event="before", group="earlier"))
        ledger.witnesses = [dict(a, test="x"), dict(b, test="y")]
        state = OrderPayments()

        def pair(step, probes=(), choices=()):
            event = "z" if step == 5 else f"event-{step}"
            plan = dict(sequence=step, before=f"prior-{step}", ordered=dict(probes=probes, choices=choices))
            paid = dict(event=event, group=f"group-{step}",
                        ordered=dict(requests=[], derived=[], results=[], authorized=[], withdrawn=[]))
            return plan, paid

        first, failed = pair(5)
        failed.update(challenges=[dict(id="old", new_role=True, members=[1], status="refuted", actual=0)],
                      visible=dict(results=[dict(id="visible", member=1, status="refuted", actual=0)]))
        failed["ordered"]["requests"].append(dict(id="job", reader="old", correction="fix", denied=True))
        witness = dict(failure="z", original="old", method="prior", old_expected=9, answers=[9, 0],
                       added=[2], ports=[1, 2])
        with self.assertRaises(ValueError):
            state.record(ledger, {}, first, failed)
        state.record(ledger, {("fix", 1): witness}, first, failed)
        later, created = pair(7)
        created["ordered"]["derived"] = ledger.activate(15, set())
        state.record(ledger, {}, later, created)
        trial = ledger.active["job"]["id"]
        call = dict(id=trial, request="job", member=1, expected=8)
        issue, result = pair(9, [call])
        result["ordered"]["results"] = [dict(call, expected=8, actual=8, status="supported", probe=True)]
        with self.assertRaises(ValueError):
            deepcopy(state).record(ledger, {}, issue, result)
        proof = dict(trial=trial, event=result["event"], before=issue["before"], group=result["group"], at=19)
        reader = "order-reader/"+typed_digest(proof)
        result["ordered"]["authorized"] = [dict(proof, id=reader)]
        state.record(ledger, {}, issue, result)
        with self.assertRaises(ValueError):
            deepcopy(state).record(ledger, {}, issue, result)
        chosen = dict(call, id=reader)
        issue, result = pair(10, choices=[chosen])
        result["ordered"]["results"] = [dict(chosen, actual=1, status="refuted", probe=False)]
        result["ordered"]["withdrawn"] = [reader]
        with self.assertRaises(ValueError):
            deepcopy(state).record(ledger, {}, issue, dict(result, group=proof["group"]))
        state.record(ledger, {}, issue, result)
        self.assertEqual(state.report()["counts"]["used_refuted"], 1)
        self.assertEqual(state.report()["chains"][0]["retired"], 10)
        with self.assertRaises(ValueError):
            state.record(ledger, {}, issue, result)

    def test_intervention_is_bound_to_original_independent_sources(self):
        a, b, d = material()
        orders = OrderRevisions()
        orders.requests["job"] = d
        orders.witnesses = [dict(a, test="x"), dict(b, test="y")]
        issued, = orders.activate(15, set())
        t = orders.active["job"]
        t.update(id="approved", paid=True, proof=dict(at=17, event="test"))
        plan = dict(sequence=10, before="pre", ordered=dict(choices=[dict(id="approved", request="job")]))
        paid = dict(group="group", event="later", ordered=dict(results=[
            dict(id="approved", actual=9, expected=9, status="supported")]))
        actions, replies = [], []
        for kind, root in (("parent", "prior"), ("source", "y"), ("failure", "z"), ("test", "test")):
            probe = dict(id=issued["id"], expected=9)
            proof = dict(trial=probe["id"], before="pre", group="group", event="later", at=21)
            restored = dict(proof, id="order-reader/"+typed_digest(proof))
            choice = dict(choices=[], probes=[probe] if kind == "test" else [])
            settled = dict(results=[], authorized=[])
            if kind == "test":
                settled = dict(results=[dict(probe, actual=9, status="supported", probe=True)], authorized=[restored])
            actions.append(dict(kind=kind, root=root, original="approved", trial=probe["id"], request="job",
                                generator=issued["generator"], evidence=["x", "y"], roles=["A", "B", "C"],
                                ordered=choice))
            replies.append(dict(kind=kind, root=root, ordered=settled, original_retired=True))
        live = SimpleNamespace(ordered=orders)
        self.assertEqual(len(branches(live, actions, replies, plan, paid)), 4)
        for index in range(4):
            forged, messages = deepcopy(actions), deepcopy(replies)
            forged[index]["root"] = messages[index]["root"] = "unrelated"
            if index == 1:
                forged[index]["evidence"][1] = "unrelated"
            with self.assertRaises(ValueError):
                branches(live, forged, messages, plan, paid)
        replies[-1]["ordered"]["authorized"][0]["id"] = "approved"
        with self.assertRaises(ValueError):
            branches(live, actions, replies, plan, paid)

    def test_direct_search_keeps_disagreement_and_cached_candidates(self):
        rows = [[80, 3, x, 1, x, 3] for x in (6, 7, 6, 4)]
        given = [dict(row=r, observed=y) for r, y in zip(rows, [6, 7, 6, 0], strict=True)]
        question = rows[:1], [6], [1]
        self.assertEqual(full_scan(False, question, 3, given, Counter()), [])
        spent = Counter()
        rules = full_scan(True, question, 3, given, spent)
        self.assertEqual([r[2] for r in rules], [2, 4])
        self.assertEqual(spent["columns"], 2)
        self.assertEqual(independent_value(rules, [80, 3, 9, 1, 9, 3]), 9)
        self.assertIsNone(independent_value(rules, [80, 3, 9, 1, 8, 3]))
        self.assertIsNone(independent_value(rules, [80, 3, 4, 1, 4, 3]))
        self.assertIsNone(independent_value(rules, [80, 3, 9, 0, 9, 3]))

    def test_reuse_one_source_only_program_on_different_columns_and_bounds(self):
        a, b, d = material()
        rule = generator(a, b)
        self.assertEqual(apply_generator(rule, constraints(d)), derive(a, b, d))
        rows = [[80, 1, 0, 0, 8, 4], [80, 3, 1, 1, 9, 3], [80, 3, 1, 1, 6, 3]]
        other = dict(d, purpose="fourth", question=problem(rows, [0, 9, 0], [1]), failed=6,
                     operands=[[80, 3, 1, 1, x, 3] for x in (9, 10, 9)], supported=[9, 10, 9],
                     original_port=1, supplied=[1, 5])
        delta = constraints(other)
        self.assertFalse(set(delta).intersection({"supplied", "original_port", "correction", "map"}))
        result = apply_generator(rule, delta)
        self.assertEqual(result["body"], rule)
        self.assertEqual((result["port"], result["boundary"], result["up"]), (4, 9, True))
        self.assertIsNone(apply_generator(dict(rule, operation="invented"), delta))
        self.assertIsNone(apply_generator(dict(rule, source="later"), delta))
        self.assertIsNone(apply_generator(dict(rule, condition="permit"), delta))
        self.assertIsNone(apply_generator(rule, dict(delta, supported=[9, 10, 8])))

    def test_same_generator_two_failures_cannot_share_one_withdrawal(self):
        a, b, d = material()
        state = OrderRevisions()
        state.witnesses.extend([a, b])
        state.requests["first"] = d
        state.requests["second"] = dict(d, roots=["q"], event="q")
        trials = state.activate(15, set())
        self.assertEqual(len(trials), 2)
        self.assertEqual(len({t["generator"] for t in trials}), 2)
        self.assertEqual(trials[0]["program"]["body"], trials[1]["program"]["body"])
        state.activate(17, {"z"})
        self.assertEqual(list(state.active), ["second"])

    def test_no_published_method_no_alias_or_no_held_out_purpose(self):
        a, b, d = material()
        claim = derive(a, b, d)
        self.assertEqual((claim["port"], claim["boundary"], claim["up"]), (2, 6, True))
        self.assertIsNone(derive(a, a, d))
        self.assertIsNone(derive(a, dict(b, purpose=a["purpose"]), d))
        self.assertIsNone(derive(a, b, dict(d, purpose=b["purpose"])))
        self.assertIsNone(derive(a, b, dict(d, roots=["x"])))
        self.assertIsNone(derive(a, b, dict(d, definition="invented")))
        self.assertIsNone(derive(a, b, dict(d, failed=3)))
        self.assertIsNone(derive(a, b, dict(d, actual=4)))
        self.assertIsNone(derive(a, b, dict(d, supported=[5, 7, 6])))
        decision = deepcopy(d)
        decision["question"]["rows"][-1][2] = 9
        decision["failed"] = 9
        alternative = derive(a, b, decision)
        self.assertEqual((alternative["port"], alternative["boundary"], alternative["up"]), (2, 7, False))

    def test_cross_proof_uses_only_supplied_earlier_material(self):
        a, b, d = material()
        state = OrderRevisions()
        state.requests["job"] = d
        state.witnesses.append(a)
        self.assertFalse(state.activate(11, set()))
        state.witnesses.append(b)
        self.assertFalse(state.activate(13, set()))
        self.assertFalse(state.activate(15, {"y"}))
        self.assertTrue(state.activate(15, set()))
        method = state.active["job"]["id"]
        self.assertFalse(state.activate(17, set()))
        self.assertFalse(state.activate(19, {"x"}))
        self.assertNotIn("job", state.active)
        state.witnesses.append(witness("w", "A", 21))
        self.assertTrue(state.activate(21, {"x"}))
        self.assertNotEqual(state.active["job"]["id"], method)
        self.assertFalse(state.active["job"]["paid"])
