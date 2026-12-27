"""Review actual source use independently of synthetic withdrawal probes."""
import json
from pathlib import Path
import tempfile
import unittest

from scripts.v22_origin_routes import OriginRouteReview
from tests.bench.v22_origin_recovery import verify_withdrawals
from tests.python.test_v21_origin_derivations import origin_record


class OriginRouteTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.public = Path(root.name)
        (self.public/"learning").mkdir()
        self.session = self.public/"learning/session.json"
        self.session.write_text(json.dumps(dict(confirmation_source_version=2, action_object_stability_version=1,
                                                source_capability_version=1, origin_derivations_version=1)))
        self.previous = None

    def reset(self, review, ref="reset"):
        review.check(dict(event_id=ref, action=dict(id=0)), None, None)
        self.previous = ref

    def receipt(self, ref="now", *, slower=False):
        event = dict(event_id=ref, command_ref="command-"+ref, action=dict(id=5), before_ref=self.previous)
        self.previous = ref
        claims = [dict(query_ref=str(i), reads=[key]) for i, key in enumerate(["x", "x", "y"])]
        decision = dict(command_id=event["command_ref"], action=event["action"], before_ref=event["before_ref"],
                        source_capability_version=1, origin_derivations_version=1, effect_declarations=claims)
        record = origin_record()
        stages = dict(version=1, probe=dict(requests=6, ns=3, identity_hits=1, key_hits=3),
                      construction=dict(requests=5, ns=1), evaluation=dict(requests=2, ns=180),
                      recovery=dict(requests=6, ns=2, declarations=3, eligibility=3))
        record.update(version=1, event=ref, group=ref, requests=3, executions=2, construction_count=5,
                      consumers=dict(eligibility=3), eligibility=[1, 2], setup_ns=4, service_ns=186,
                      runs=[[1, 2], [2, 1]], stages=stages)
        for proof in record["proofs"]:
            proof.update(group=ref, status="unknown", missing=proof["reads"].copy(), overlap=[], source_groups=[])
        record["derivations"]["calls"][1]["active"]["elapsed_ns"] = 9 if slower else 7
        check = dict(event_ref=ref, action=event["action"], repeat_confirmation=dict(origin=ref),
                     coverage=dict(confirmation_group=ref), source_independence=record,
                     effect_query_checks=[dict(query_ref=q["query_ref"]) for q in claims])
        return event, decision, check

    def test_consumers_do_not_multiply_credit_or_authorize_unknowns(self):
        review = OriginRouteReview(self.public)
        self.reset(review)
        row = review.check(*self.receipt())
        self.assertEqual([(s["declarations"], s["eligibility"], s["consumed"], s["status"])
                          for s in row["slots"]], [(2, 1, 0, "unknown"), (1, 2, 1, "unknown")])
        counts = review.finish(1)["counts"]
        self.assertEqual((counts["proofs"], counts["declarations"], counts["eligibility_unknown"]), (2, 3, 3))
        self.assertEqual((counts["eligible"], counts["reused"], counts["measured_reads_saved"]), (1, 1, 1))
        with self.assertRaisesRegex(ValueError, "missing source receipt"):
            review.finish(2)
        with self.assertRaisesRegex(ValueError, "duplicate source receipt"):
            review.check(*self.receipt())

    def test_bad_ownership_withdrawal_and_wrong_command_are_located(self):
        for kind in ("prefix", "active", "removed", "proof", "command", "claim", "shadow", "reset"):
            with self.subTest(kind=kind):
                review = OriginRouteReview(self.public)
                self.reset(review)
                event, decision, check = self.receipt()
                proof = check["source_independence"]
                call = proof["derivations"]["calls"][1]
                if kind == "prefix":
                    call["prefix"] = [1, 1]
                if kind == "active":
                    call["active"]["by_slot"] = [1, 1]
                if kind == "removed":
                    call["comparison"]["removed"]["by_slot"][0] = 1
                if kind == "proof":
                    proof["proofs"][1]["status"] = "separate"
                if kind == "command":
                    decision["command_id"] = "different"
                if kind == "claim":
                    decision["effect_declarations"][2]["reads"] = ["x"]
                if kind == "shadow":
                    call["comparison"]["passive"]["checked"].pop()
                if kind == "reset":
                    self.reset(review, "reset-again")
                suffix = "unrelated" if kind in ("command", "reset") else "slot 2"
                with self.assertRaisesRegex(ValueError, "now.*"+suffix):
                    review.check(event, decision, check)

    def test_three_cost_windows_use_independent_receipts_and_stop_at_reset(self):
        review = OriginRouteReview(self.public)
        self.reset(review)
        for i in range(15):
            row = review.check(*self.receipt(f"r{i}", slower=i in (9, 13, 14)))
        self.assertEqual(row["slots"][1]["trend"], "worsening_twice")
        self.assertEqual(row["slots"][1]["first_slower"], 14)
        self.reset(review, "new")
        row = review.check(*self.receipt("r15"))
        self.assertEqual(row["slots"][1]["trend"], "insufficient")
        self.assertIsNone(row["slots"][1]["followup_of"])
        self.assertEqual(review.finish(16)["counts"]["worsening_twice"], 1)

    def test_repeat_can_consume_but_cannot_earn_another_cost_sample(self):
        review = OriginRouteReview(self.public)
        self.reset(review)
        review.check(*self.receipt("source"))
        event, decision, check = self.receipt("repeat")
        decision["repeat_confirmation"] = dict(group="source", action=event["action"], before_ref="source")
        check["repeat_confirmation"]["origin"] = "source"
        check["coverage"]["confirmation_group"] = "source"
        record = check["source_independence"]
        record["group"] = "source"
        for proof in record["proofs"]:
            proof["group"] = "source"
        review.check(event, decision, check)
        totals = review.finish(2)["counts"]
        self.assertEqual((totals["reused"], totals["timed"]), (2, 1))
        self.reset(review, "next")
        event, decision, check = self.receipt("fresh")
        check["source_independence"]["derivations"]["calls"][0]["prefix"][0] = 1
        with self.assertRaisesRegex(ValueError, "fresh.*slot 1"):
            review.check(event, decision, check)

    def test_legacy_has_no_measured_opportunities(self):
        self.session.write_text("{}")
        review = OriginRouteReview(self.public)
        self.reset(review)
        e, _, _ = self.receipt()
        review.check(e, {}, {})
        self.assertEqual(review.finish(1)["counts"], {})

    def test_withdrawal_cannot_use_an_unrelated_event_or_false_survival(self):
        key = dict(game="g", ordinal=3, event="ev", evidence="original")
        original = dict(**key, proofs=[dict(status="unknown"), dict(status="separate")])
        before = dict(slot=1, key=False, identity=False, eligibility=False, outside=False)
        after = dict(slot=2, key=True, identity=True, eligibility=True, outside=None)
        paid = dict(**key, uses=[before, after], base=True)
        self.assertEqual(verify_withdrawals([original], [paid]), dict(actions=1, retained=3, blocked=4))
        for modified in (dict(paid, event="another"), dict(paid, evidence="different"), dict(paid, base=False),
                         dict(paid, uses=[before]), dict(paid, uses=[before, dict(after, key=False)]),
                         dict(paid, uses=[dict(before, outside=True), after]), dict(paid, uses=[before, before])):
            with self.assertRaises(ValueError):
                verify_withdrawals([original], [modified])
