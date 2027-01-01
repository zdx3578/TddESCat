import unittest
from types import SimpleNamespace

from scripts.v22_answer_balance import Balance, compare, counts
from scripts.v22_method_witnesses import (Journal, bound, consequence, difference, impact,
                                          ladder, natural, tickets)


class OutcomeTests(unittest.TestCase):
    def test_all_transitions_and_less_coverage(self):
        b = Balance()
        for a in (0, 1, None):
            for v in (0, 1, None):
                b.record("all", a, v, 0)
        x = b.summarize()
        self.assertEqual(set(x["all"]["changes"].values()), {1})
        self.assertEqual(x["all"]["joint"], 4)
        self.assertEqual(x["all"]["net_correct"], 0)
        self.assertIn("unmeasured_cost", x["limitations"])
        self.assertFalse(x["automatic_promotion"])
        with self.assertRaises(ValueError):
            b.summarize({"original_ns": 12})
        with self.assertRaises(ValueError):
            counts({"absent": 1})
        with self.assertRaises(ValueError):
            compare([3], None, None)
        b.record("large", (1, 2), None, (1, 2))
        x = b.summarize(dict(original_ns=100, candidate_ns=120))
        self.assertIn("lost_correct", x["limitations"])
        self.assertIn("less_coverage", x["limitations"])

    def test_concentration(self):
        b = Balance()
        for _ in range(3):
            b.record("one", None, True, True)
        b.record("two", "a", "b", "a")
        x = b.summarize()
        self.assertEqual(x["all"]["net_correct"], 2)
        self.assertEqual(x["largest"], "one")
        self.assertEqual(x["without_largest"]["net_correct"], -1)
        self.assertIn("no_gain_without_largest", x["limitations"])


class MethodWitnessTests(unittest.TestCase):
    def test_alternative_uses_the_same_obligation(self):
        items = {"a": dict(purpose="p", rows=[[9]], method="alpha"),
                 "b": dict(purpose="p", rows=[[9]], method="beta")}
        ledger = SimpleNamespace(active=items)
        call = dict(id="a", purpose="p", members=[2, 3, 4], method="alpha", expected=1)
        other = dict(call, id="b", method="beta", members=[2])
        original, revised = dict(calls=[call]), dict(calls=[other])
        result = difference(tickets(ledger, original), tickets(ledger, revised))
        self.assertEqual(result["counts"], {"lost": 2, "substituted": 1})
        receipt = dict(uses=[dict(call, status="supported", actual=1)])
        now = dict(uses=[dict(other, status="supported", actual=1)])
        a, b = consequence(ledger, original, receipt), consequence(ledger, revised, now)
        self.assertEqual(impact(a, b), {"supported_to_absent": 2, "supported_to_supported": 1})
        with self.assertRaises(ValueError):
            impact(a, {next(iter(b)): (1, 2, "refuted")})
        with self.assertRaises(ValueError):
            tickets(ledger, dict(calls=[call, other]))
        with self.assertRaises(ValueError):
            consequence(ledger, revised, dict(uses=now["uses"]*2))

    def test_program_requires_the_right_disjoint_publication(self):
        proof = dict(roots={"x", "y"}, examples=[dict(scope="x"), dict(scope="y")])
        method = dict(method="m", roots={"z"}, teaching=proof["roots"], at=8,
                      definition="d", generation=1, invocation="k", program=["slot", 0], parent=None)
        ledger = SimpleNamespace(active={"r": method}, library=SimpleNamespace(proof=lambda *args: proof))
        claims = {("m", ("x", "y")): dict(definition="d", generation=1, claim="c", line=3)}
        reader = dict(id="r", line=4, method="m", program=["slot", 0])
        self.assertEqual(bound(ledger, reader, claims)["claim"], "c")
        with self.assertRaises(ValueError):
            bound(ledger, dict(reader, program=["slot", 2]), claims)
        with self.assertRaises(ValueError):
            bound(ledger, dict(reader, line=3), claims)
        method["roots"].add("x")
        with self.assertRaises(ValueError):
            bound(ledger, reader, claims)

    def test_counterfactual_and_repaired_paths_are_separate(self):
        main, shadow = Journal(), Journal()
        main.methods["m"] = dict(definition="t")
        main.used["m"] = [dict(reader="x", sites=[1], status="supported", line=2, purpose="read")]
        cut = dict(child="m", line=2, disabled=["m"])
        shadow.methods["b"] = dict(id="b", definition="t", line=3, event="e", support=["e"])
        shadow.used["b"] = [dict(line=4, purpose="different", status="supported")]
        diff = dict(differences=[dict(role=["read", 7, 1], prior=[5, "x", "m"], kind="lost")])
        record = ladder(main, shadow, cut, diff)
        self.assertEqual(record["paired_gap"], "no_supported_same_purpose_reuse")
        shadow.used["b"][0]["purpose"] = "read"
        self.assertIsNone(ladder(main, shadow, cut, diff)["paired_gap"])
        self.assertFalse(ladder(main, shadow, cut, diff)["independent_confirmation"])
        self.assertIsNone(ladder(main, shadow, cut, diff)["supported_before_cut"])
        self.assertIsNone(natural(main, "m"))
        diff["differences"][0]["kind"] = "substituted"
        self.assertEqual(ladder(main, shadow, cut, diff)["paired_gap"], "no_changed_output")

    def test_actual_link_requires_exact_failure_and_child_claim(self):
        main = Journal()
        main.revoked["a"].append(dict(id="u", members=[1], cause="refutation", event="fail", line=4))
        main.used["a"].append(dict(reader="u", sites=[1], line=3, status="supported"))
        main.methods["c"] = dict(parent="a", examples=[dict(site=1, failure=dict(reader="u", event="other"))],
                                 line=8, claim="claim")
        main.used["c"].append(dict(status="supported", sites=[2], reader="later", line=10,
                                   proof=dict(claim="claim")))
        main.contrasts[10, "later", 2] = dict(earlier=5, removed_now=None)
        self.assertIsNone(natural(main, "a"))
        main.methods["c"]["examples"][0]["failure"]["event"] = "fail"
        match = natural(main, "a")
        self.assertEqual(match["later"]["line"], 10)
        self.assertEqual(match["ablated"], [dict(earlier=5, removed_now=None)])
        main.used["c"][0]["proof"]["claim"] = "unrelated"
        self.assertIsNone(natural(main, "a"))
