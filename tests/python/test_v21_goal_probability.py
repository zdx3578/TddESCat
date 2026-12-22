"""Cross-check pre-dispatch probabilities and independently measured outcomes."""
from copy import deepcopy
from fractions import Fraction
import json
import os
from pathlib import Path
import unittest

from scripts.v21_goal_probability import check_distribution, check_offers, evaluate, ratio


class ExactGoalRisk(unittest.TestCase):
    def test_rational_order_and_rejection(self):
        self.assertGreater(ratio(dict(num=1, den=10**500)), 0)
        self.assertEqual(ratio(dict(num=0, den=1)), Fraction())
        for value in (0.5, True, dict(num=1, den=0), dict(num=True, den=1), dict(num=2, den=4),
                      dict(num=1, den=2, extra=0)):
            with self.assertRaises(ValueError):
                ratio(value)


@unittest.skipUnless(os.environ.get("TDDE_GOAL_PROBABILITY"), "Julia same-input successor distribution")
class PublicPartition(unittest.TestCase):
    def setUp(self):
        data = json.loads(Path(os.environ["TDDE_GOAL_PROBABILITY"]).read_bytes())
        self.offers = data["offers"]
        self.records = {r["event"]["event_id"]: (r["event"], r["response"]) for r in data["records"]}
        self.action = data["candidate"]["action"]
        self.original = data["candidate"]["projected_sources"]
        self.probes = {p["preimage"]["quantifier"]: p for p in data["probes"]}
        self.groups, self.event = data["groups"], data["event"]
        self.before = self.records[self.event["before_ref"]][1]
        self.risk = self.probes["probability"]
        self.data = self.risk["preimage"]["preimage"]
        self.d = self.data["distribution"]
        self.visits = {self.d["context"]: [k for k, (e, _) in self.records.items() if e["action"] == self.action]}
        self.reads = self.risk["preimage"]["reads"]
        self.goals = {self.probes["guaranteed"]["goal"]["definition"]: self.probes["guaranteed"]["goal"]}

    def audit(self, item=None):
        return check_distribution(item or self.risk, self.action, self.original, self.before, self.event,
                                  self.records.__getitem__, self.visits, self.groups, self.reads, goals=self.goals)

    def test_every_paid_source_and_only_one_weight_per_group(self):
        for p in self.probes.values():
            self.audit(p)
        self.assertEqual(self.probes["guaranteed"]["operation"], "observe_goal_preimage")
        self.assertEqual(self.risk["operation"], "regress_public_goal")
        self.assertEqual(len(self.d["samples"]), 4)
        self.assertEqual(len(self.d["aliases"]), 4)
        self.assertEqual(len(self.data["projections"]), 2)
        self.assertEqual(ratio(self.data["answer"]["mass"]), Fraction(1, 2))

    def test_goal_source_and_candidate_agree_before_dispatch(self):
        risk = self.risk["goal"]
        alternative = dict(definition=risk["preparation"]["risk"]["parent"], risk_reader=risk["definition"],
                           action=self.action, reads=self.reads, operation=self.risk["operation"])
        decision = dict(task_arbitration=dict(candidates=self.offers),
                        candidates=[dict(action=self.action, projected_sources=self.original)],
                        goal_producers=dict(goals=list(self.goals.values()), before_ref=self.event["before_ref"],
                                            alternatives=[alternative]), goal_probability_version=1)

        def verify():
            return check_offers({"goal_probability_version": 1}, decision, {"event_reads": self.reads},
                                self.event, self.before, self.records.__getitem__, self.visits, self.groups, {}, None)
        self.assertEqual(verify(), 2)
        alternative["risk_reader"] = "forged"
        with self.assertRaises(ValueError):
            verify()
        alternative["risk_reader"] = risk["definition"]
        self.records["paid-12"][1]["levels_completed"] = 0
        with self.assertRaises(ValueError):
            verify()

    def test_forgery_after_dispatch_fails_even_with_renormalization(self):
        def mutate(item):
            p = item["preimage"]["preimage"]
            d = p["distribution"]
            return [
                lambda: d["partition"][1].update(actions=[1, 2]),
                lambda: d["partition"][1]["sources"].pop(),
                lambda: d["partition"].reverse(),
                lambda: d.update(cutoff=self.event["sequence"]+1),
                lambda: d.update(history=[1]),
                lambda: d["samples"][0].update(outcome=2),
                lambda: d["fit"].__setitem__(0, 2),
                lambda: d["aliases"][0].update(outcome=2),
                lambda: d["aliases"][0].update(support="late"),
                lambda: d["aliases"].append(deepcopy(d["aliases"][0])),
                lambda: d["aliases"][0].update(support="paid-4"),
                lambda: p.update(weights=[1, 0]),
                lambda: p["answer"].update(mass=1),
                lambda: p["readings"].reverse(),
                lambda: p["reads"].pop(),
                lambda: p["contracts"].pop(),
                lambda: item.update(operation="observe_goal_preimage"),
                lambda: item["goal"]["preparation"]["risk"].update(parent="wrong"),
            ]
        for i in range(len(mutate(self.risk))):
            with self.subTest(index=i):
                item = deepcopy(self.risk)
                mutate(item)[i]()
                with self.assertRaises(ValueError):
                    self.audit(item)

    def test_mixed_group_missing_receipt_or_old_menu(self):
        del self.groups["paid-2"]
        with self.assertRaises(ValueError):
            self.audit()
        self.groups["paid-2"] = self.groups["paid-4"]
        with self.assertRaises(ValueError):
            self.audit()
        self.groups["paid-2"] = "group-1"
        self.visits[self.d["context"]].pop()
        with self.assertRaises(ValueError):
            self.audit()

    def test_independent_interval_may_veto_equal_aggregate(self):
        w = deepcopy(self.risk["preimage"])
        d = w["preimage"]["distribution"]
        d.update(fit=[2, 0], check=[0, 2])
        self.assertFalse(evaluate(w, {1}, True))
        self.assertTrue(evaluate(self.risk["preimage"], {1}, True))
