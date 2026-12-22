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


class SettlementTests(unittest.TestCase):
    def test_proofs_are_not_interventions(self):
        from scripts.v21_scoped_claims import adjudicate

        base = dict(id="a", proof="a", group="one", sequence=4, eligible=True, outcome="supported",
                    scope="q", question="task", purpose="control", reader="one")
        duplicate = dict(base, id="b", proof="b")
        negative = dict(base, id="c", group="two", sequence=5, outcome="refuted")
        unread = dict(base, id="d", group="three", sequence=6, eligible=False)
        decision = adjudicate([base, duplicate, negative, unread])
        self.assertEqual(adjudicate([unread, negative, duplicate, base, base]), decision)
        self.assertEqual(decision["judgment"], dict(status="conflict", support=["one"], against=["two"],
                                                   proofs=["a", "b"], unread=["d"]))
        self.assertEqual(decision["revision"]["since"], negative["sequence"])
        again = dict(negative, id="e", sequence=8)
        self.assertEqual(adjudicate([again, negative, base])["revision"], decision["revision"])
        self.assertEqual(adjudicate([unread])["revision"]["since"], unread["sequence"])
        self.assertEqual(adjudicate([base, duplicate])["judgment"]["support"], ["one"])
        with self.assertRaises(ValueError):
            adjudicate([base, dict(base, outcome="refuted")])

    def test_paired_julia_consumer_evidence(self):
        import json
        import os
        from pathlib import Path
        from scripts.v21_scoped_claims import ScopedAudit, scoped_verdict

        if "TDDE_SCOPED_EXAMPLE" not in os.environ:
            self.skipTest("Set TDDE_SCOPED_EXAMPLE from v21_scoped_claims.jl")
        rows = json.loads(Path(os.environ["TDDE_SCOPED_EXAMPLE"]).read_bytes())
        session = dict(frozen=False, scoped_use_version=2)
        audit = ScopedAudit()
        q = rows["query"]
        contract = dict(rows["contract"], before_ref=q["before_ref"], action=q["action"])
        decision = dict(effect_declarations=[q], adopted_proofs=[rows["adopted"]], action=q["action"],
                        question_contracts=[contract], before_ref=q["before_ref"], scoped_use_version=2,
                        scoped_uses=rows["reading"])
        for second in (False, True):
            if second:
                decision["scoped_history"] = rows["prior"]
            event = rows["next_event" if second else "event"]
            ref = event["event_id"]
            expected = checked_dispatch_uses(session, decision, event, lambda _: lambda *_: {})
            answer = dict(rows["answer"], event=ref, status="supported" if second else "refuted")
            component = dict(rows["component"], event=ref, continuation_status="pending" if second else "withdrawn")
            question = dict(rows["settlement"]["questions"][0], reason="measured", event=ref)
            verdict = dict(rows["check"], event=ref, status="refuted" if second else "supported")
            check = dict(question_settlement=dict(questions=[question]), effect_query_checks=[verdict],
                         control_components=[component], scoped_settlement=rows["second_read" if second else "first_read"])

            def observe(data):
                audit.observe(session, expected, decision, data, event, rows["groups"], {"q": verdict["status"]},
                              {"one": ("resolved", "measured")}, {"one": dict(receipt=answer, verified=True)})

            if not second:
                self.assertEqual(scoped_verdict(check, event), rows["verdict"])
                selector = "3/" + rows["selected"]["id"]
                masked = ScopedAudit()
                masked.observe(dict(session, withdraw_scoped_use=selector), expected, decision,
                               dict(check, scoped_settlement=rows["changed"]), event, rows["groups"],
                               {"q": verdict["status"]}, {"one": ("resolved", "measured")},
                               {"one": dict(receipt=answer, verified=True)})
                self.assertEqual(masked.report()["withdrawals"], [rows["changed"]["withdraw"]])
            else:
                decision["scoped_history"] = []
                with self.assertRaisesRegex(ValueError, "consumer history"):
                    observe(check)
                decision["scoped_history"] = rows["prior"]
            tampered = copy.deepcopy(check)
            tampered["scoped_settlement"]["updates"][0]["judgment"]["status"] = "unknown"
            start = copy.deepcopy(audit.report())
            with self.assertRaisesRegex(ValueError, "Scoped settlement changed"):
                observe(tampered)
            self.assertEqual(audit.report(), start)
            observe(check)
            with self.assertRaisesRegex(ValueError, "counted twice"):
                observe(check)
        self.assertEqual(audit.report()["interventions"], 2)
        self.assertEqual(audit.report()["scopes"], 3)
        self.assertEqual(audit.report()["unverified"], [])
