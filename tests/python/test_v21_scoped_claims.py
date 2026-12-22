import copy
import unittest

from scripts.v21_scoped_claims import checked_dispatch_uses, dispatch_uses


class ScopedUseTests(unittest.TestCase):
    def setUp(self):
        base = dict(action=dict(id=6, x=5, y=12), before_ref="before")
        ancestors = [dict(definition="d", question="p", evidence="other"),
                     dict(definition="absent", question="p", evidence="unused")]
        query = dict(base, query_ref="q", definition="rule", definition_version="v", qualification="qualification",
                     window="final", phase=-1, port=1, semantics="sufficient",
                     qualification_origin=dict(question="p", evidence="main", ancestor_evidence=ancestors),
                     output_reads=[dict(definition="d")])
        control = dict(scope="target", grant=dict(event="old"), ports=[dict(query="q")])
        service = dict(base, question="one", queries=["q"], source="effect_discrimination", control_use=control)
        self.dispatch = dict(base, effect_declarations=[query], question_contracts=[service],
                             adopted_proofs=[dict(question="one", query_ref="q", kind="effect")], scoped_use_version=1)
        self.dispatch["scoped_uses"] = dispatch_uses(self.dispatch, publication=self.lookup)
        self.session = dict(scoped_use_version=1)
        self.event = base

    @staticmethod
    def lookup(definition, proof, question):
        if (definition, question) != ("d", "p") or proof not in ("main", "other"):
            raise AssertionError("Another proof was never read")
        return dict(method_applications=[dict(term=dict(kind="ApplyMethod", method="method", operators=[]))]
                    if proof == "main" else [])

    def check(self, decision):
        return checked_dispatch_uses(self.session, decision, self.event, lambda _: self.lookup)

    def test_paths_and_roles(self):
        result = self.check(self.dispatch)
        self.assertEqual(result["services"], [dict(reader="one", roles=["service", "accompanying", "experiment",
                                                                        "control"], queries=1, target="target")])
        self.assertEqual(len(result["constructed"]), 9)
        self.assertEqual({r["proof"] for r in result["constructed"]}, {"main", "other"})
        self.assertEqual([r["proof"] for r in result["constructed"] if r["purpose"] == "method_evaluation"], ["main"])
        self.assertEqual(len({r["id"] for r in result["constructed"]}), 9)

    def test_reject_loss_duplicate_target_or_ancestor_swap(self):
        for change in (lambda d: d["scoped_uses"]["constructed"].pop(),
                       lambda d: d["scoped_uses"]["constructed"].append(d["scoped_uses"]["constructed"][0]),
                       lambda d: d["question_contracts"][0]["control_use"].update(scope="other"),
                       lambda d: d["effect_declarations"][0]["qualification_origin"].update(ancestor_evidence=[]),
                       lambda d: d["question_contracts"][0].update(before_ref="another"),
                       lambda d: d.update(scoped_use_version=True),
                       lambda d: d.pop("scoped_uses")):
            decision = copy.deepcopy(self.dispatch)
            change(decision)
            with self.assertRaises(ValueError):
                self.check(decision)

    def test_shadow_validation_and_legacy(self):
        self.assertIsNone(checked_dispatch_uses({}, {}, self.event, None))
        self.dispatch["adopted_proofs"].clear()
        self.dispatch["question_contracts"][0]["control_use"]["grant"] = None
        uses = dispatch_uses(self.dispatch, publication=self.lookup)
        self.assertNotIn("control", uses["services"][0]["roles"])
        self.assertEqual(sum(r["purpose"] == "control_validation" for r in uses["constructed"]), 2)
        with self.assertRaises(ValueError):
            checked_dispatch_uses(self.session, self.dispatch, self.event, lambda _: None)
