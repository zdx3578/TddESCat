"""Independent control replay for the native v21_contact_control.jl observation sequence."""

from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v14_control_qualification import checked_control_ranking, checked_control_uses, checked_goal_recheck
from scripts.v14_effect_alternatives import ConfirmationGroups
from scripts.v14_public_validation import checked_contact_receipt, spatial_role_binding
from scripts.v21_contact_boundary import checked_contact_control, checked_contact_input, contact_receipt_value
from tests.bench.autonomous_audit import OBSERVED_CONTACT_DOMAIN, SiteDomain
from tests.bench.v14_preimage_evidence import UNKNOWN


class ContactInput(unittest.TestCase):
    def test_unread_and_bare_goals_never_validate(self):
        with self.assertRaises(ValueError):
            checked_contact_control(None, {}, {}, {}, None, None, [])
        self.assertEqual(contact_receipt_value(dict(rows=[]), dict(frame=[[[1]]])), UNKNOWN)


@unittest.skipUnless(os.environ.get("TD_TEST_CONTACT_CONTROL"), "set TD_TEST_CONTACT_CONTROL to the Julia receipt file")
class NativeContactReplay(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(Path(os.environ["TD_TEST_CONTACT_CONTROL"]).read_text())
        samples = {}
        for sample in self.data["samples"]:
            event, after = self.receipt(sample["event"])
            before = self.receipt(event["before_ref"])[1]
            checked_contact_receipt(samples, event, before, after, sample, self.receipt)
        self.role = self.data["samples"][0]["role"]
        domain = SiteDomain(OBSERVED_CONTACT_DOMAIN)
        source = self.data["survey"]
        survey = dict(role=self.role, origin=[2, 2], stride=[6, 3], event=source)
        domain.observe([survey], {source: self.receipt(source)[1]}, 0)
        self.evidence = samples, domain

    def receipt(self, ref):
        row = self.data["records"][ref]
        return row["event"], row["response"]

    def use(self, packet):
        return next(c["control_use"] for c in packet["decision"]["question_contracts"] if "control_use" in c)

    def facts(self, decision, prior, raw):
        # The native fixture declares one moving public shape. Recompute the
        # displacement from the pixels, independently of the reported verdict.
        facts = []
        for query in decision["effect_declarations"]:
            before, after = (spatial_role_binding(r["frame"][-1], [self.role])[1]["point"] for r in (prior, raw))
            self.assertEqual(query["channel"], f"translation-{before[0]}-{before[1]}")
            delta = [b-a for a, b in zip(before, after, strict=True)]
            facts.append(dict(ref=query["query_ref"], status="supported" if delta == query["value"] else "refuted"))
        return facts

    def test_receipts_through_adoption_and_withdrawal(self):
        registry = {}
        packets = self.data["packets"]
        answers = []
        for i, packet in enumerate(packets):
            e, d, check, pred = (packet[k] for k in ("event", "decision", "check", "prediction"))
            previous, prior = self.receipt(e["before_ref"])
            raw = self.receipt(e["event_id"])[1]
            if i in (1, 2):
                parent = packets[i-1]
                checked_goal_recheck(d, pred, e, previous, parent["decision"], parent["check"])
                if i == 2:
                    binding = d["public_goal_recheck"]["contact_current"]
                    self.assertTrue(checked_contact_input(binding, parent["decision"]["policy"]["goal"],
                                                          e, self.receipt, self.evidence)[0])
                    self.assertEqual(self.use(parent)["contact_binding"]["scope"], binding["scope"])
            context = dict(receipt=self.receipt, registry=registry, contact_evidence=self.evidence)
            checked_control_ranking(d, check, pred, e, prior, **context)
            result = checked_control_uses(d, check, pred, e, prior, raw, self.facts(d, prior, raw), [],
                                          groups=ConfirmationGroups(self.data["groups"]), before_typed=[], typed=[],
                                          **context)
            answer, = result.values()
            self.assertTrue(answer["verified"])
            answers.append(answer["receipt"])
        self.assertEqual([a["status"] for a in answers], ["supported"] * 4 + ["refuted"] * 2)
        self.assertEqual(answers[0]["admitted"], answers[3]["grant"])
        self.assertEqual(answers[2]["admitted"], answers[5]["grant"])
        self.assertEqual([a["withdrawal"] is not None for a in answers], [False] * 4 + [True, True])

    def test_cannot_discard_a_branch_or_backfill_its_evidence(self):
        packet = self.data["packets"][1]
        use = self.use(packet)
        target = use["definition"]["target"]
        event = packet["event"]
        def replay(b, evidence=self.evidence):
            return checked_contact_control(b, target, event["action"], event, self.receipt, evidence, use["training"])
        original = use["contact_binding"]
        self.assertFalse(replay(original))
        for mutate in (lambda b: b["rows"].clear(), lambda b: b["pixels"].clear(),
                       lambda b: b["rows"][0]["row"].update(settled=False),
                       lambda b: b["rows"][0]["row"]["reads"].append(event["event_id"]),
                       lambda b: b.update(before=event["event_id"]),
                       lambda b: b["rows"][0]["row"]["plan"]["progress"].update(induction={})):
            binding = deepcopy(original)
            mutate(binding)
            with self.assertRaises(ValueError):
                replay(binding)
        with self.assertRaises(ValueError):
            replay(original, ({}, self.evidence[1]))
