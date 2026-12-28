"""Counterexamples for the pre-action Brier consumer and subsequent risk checks."""
from copy import deepcopy
from fractions import Fraction
from pathlib import Path
import unittest
from unittest.mock import patch

from scripts.v22_health_watch import calibration, probability_report
from scripts.v22_special_audit import risk_origin, risk_test
from scripts.v22_special_calibration import ResponseReader, choose, next_arm, settle, verify_record
from scripts.v22_special_circuit import score
from scripts.v22_special_effects import summarize
from tests.bench.v14_computation_process import digest


class ResponseCalibration(unittest.TestCase):
    def test_risk_origin_needs_a_real_receipt(self):
        sources, groups = ["a"], {"a": "a"}
        self.assertEqual(risk_origin({}, {}, [], False, sources, groups), "unknown")
        check = {"coverage": {"confirmation_group": "b"}}
        for issued, chosen, receipt in (([1], False, {}), ([], True, {}), ([], False, check)):
            with self.assertRaisesRegex(ValueError, "54 missing event"):
                risk_origin({}, receipt, issued, chosen, sources, groups)
        for ref, expected in (("a", "overlap"), ("b", "separate"), ("c", "repeat")):
            self.assertEqual(risk_origin({"event_id": ref}, check, [1], True, sources, groups), expected)

    def setUp(self):
        self.reader = ResponseReader(Path("."))
        self.reader.labels.update(a=1, b=1)
        self.groups = dict(a="a", b="b")
        self.steps = [self.step(i+1, k, v) for i, (k, v) in enumerate(self.groups.items())]
        self.rows = []
        self.law = [.2, .4, .2, .2]
        baseline = [1/6, .5, 1/6, 1/6]
        target = dict(id="public-action-response", kind="response", phase="receipt", domain=list(range(4)))
        self.job = dict(targets=[1], schema=[target], construction_events=["a", "b"], baseline=baseline,
                        samples=[dict(event=ref, values=[1]) for ref in self.groups])
        member = dict(id="m", posterior_ref="posterior", weight=1., weight_status="supported",
                      forecast=dict(probabilities=self.law))
        self.ticket = dict(targets=[target], scope="s", model_ref="m", schema_digest="schema", before_ref="b",
                           question_scope="q", action=dict(id=1), conditions=[0], random=[], role=None, outside=[],
                           weight_version="version", baseline=baseline, weight_events=[], reads=[], members=[member],
                           unresolved=[])
        self.duty = dict(special_circuit_duty=dict(version=2))

    @staticmethod
    def step(index, ref, group):
        return dict(step=index, event=ref, segment=1, action=[1, -1, -1], group=group,
                    states={"52": "frozen", "54": "risk_requested"})

    def select(self, invalid=(), **kwargs):
        return choose(dict(self.ticket, **kwargs), self.job, self.reader.labels, self.law, self.groups,
                      self.reader.earlier, set(invalid))

    def apply(self, ref, group, label, change=None):
        index = len(self.steps)+1
        choice = self.select()
        ticket = dict(self.ticket, response_choice=choice)
        ticket["digest"] = digest(ticket)
        event = dict(event_id=ref)
        row = dict(step=index, event=ref, problem="frame-"+ref, model="m", scope="s", version="version", revision=None,
                   forecast=ticket["digest"], targets=ticket["targets"], observed=[label], law=self.law,
                   baseline=ticket["baseline"], fit=["a", "b"], declared=True, settled=True, history=[],
                   route=dict(offers=0, readers=[], changed=None),
                   **score(ticket["targets"], [label], self.law, ticket["baseline"]))
        trial = settle(ticket, self.job, choice, event, group, [label], row, self.groups, self.reader.earlier, set())
        prediction = dict(event_reads=[choice["source"]] if choice["source"] else [])
        if change:
            change(prediction, choice, trial)
        with patch.object(self.reader, "invalid", return_value=set()):
            self.reader.consume(ticket, self.job, self.duty, event, prediction, dict(event=ref, response_trial=trial),
                                self.groups, row, lambda: {}, group)
        self.groups[ref] = group
        self.steps.append(self.step(index, ref, group))
        self.rows.append(row)
        return row

    def test_reversal_has_a_signed_parent_and_independent_cost(self):
        first = self.apply("c", "c", 1)
        self.assertEqual(first["trial"]["next"], "reference")
        second = self.apply("d", "d", 0)
        self.assertEqual(second["choice"]["arm"], "reference")
        self.assertEqual(second["trial"]["next"], "mixture")
        third = self.apply("e", "e", 1)
        self.assertEqual(third["choice"]["source"], "d")
        self.assertEqual(third["trial"]["parent"], second["trial"]["revision"])
        audit = summarize("52", self.rows, self.steps, 1)
        self.assertEqual(audit["counts"]["fallback"], 1)
        self.assertEqual(audit["counts"]["independent_worse"], 1)
        self.assertEqual(audit["counts"]["independent_better"], 0)
        self.assertEqual(audit["independent_brier"]["events"], 2)
        self.assertEqual(audit["response_strata"][0]["steps"], [3, 4, 5])
        self.assertEqual(len(audit["response_reads"]), audit["counts"]["response_read"])
        self.assertLess(audit["selected_brier"]["gain_over_original"], 0)
        self.assertIsNone(audit["control_gain"])
        text = probability_report(calibration(dict(tasks={"52": audit}, steps=self.steps, width=1)))
        self.assertIn("独立复用 2 次", text)
        self.assertIn("采用分布", text)
        self.reader.reset()
        self.assertEqual(self.select()["status"], "untried")

    def test_unchanged_design_is_required_before_reuse(self):
        first = self.apply("c", "c", 1)
        for change in (dict(model_ref="other"), dict(role="role"), dict(weight_version="new"),
                       dict(schema_digest="other"), dict(action=dict(id=2)), dict(conditions=[1])):
            self.assertEqual(self.select(**change)["status"], "untried")
        self.assertEqual(self.select(["c"])["status"], "withdrawn_source")
        self.assertEqual(self.select([first["trial"]["revision"]])["status"], "withdrawn_source")
        self.assertIsNone(self.select(["a"])["law"])
        self.assertEqual(self.select(reads=["unread"])["status"], "dependent_source")
        self.groups["alternative"] = "c"
        self.assertEqual(self.select(reads=["alternative"])["status"], "dependent_source")
        self.assertEqual(self.select(random=[1])["status"], "unresolved_design")
        self.assertIsNone(self.select(unresolved=["missing"])["law"])
        self.assertIsNone(self.select(targets=[dict(kind="effect")])["law"])
        self.assertEqual(next_arm(.1, .1), "mixture")
        self.assertEqual(next_arm(.1, .1+1e-16), "mixture")
        with self.assertRaises(ValueError):
            self.select(baseline=[.25]*4)
        self.job["samples"][0]["values"] = [0]
        with self.assertRaises(ValueError):
            self.select()

    def test_future_or_repeated_groups_cannot_improve_the_estimate(self):
        first = self.apply("c", "c", 1)
        for ref, group, reason in (("d", "c", "overlap"), ("e", None, "unknown"), ("f", "x", "repeat")):
            later = self.apply(ref, group, 1)
            self.assertEqual(later["trial"]["status"], reason)
            self.assertIsNone(later["trial"]["revision"])
            self.assertEqual(later["choice"]["revision"], first["trial"]["revision"])
        audit = summarize("52", self.rows, self.steps, 2)
        self.assertEqual(audit["counts"]["selected_paired"], 4)
        self.assertNotIn("independent_brier", audit)
        self.assertIsNone(audit["rates"]["special_circuit_independent_gain"]["rate"])
        self.apply("g", "g", 1)
        audit = summarize("52", self.rows, self.steps, 2)
        self.assertEqual(audit["counts"]["independent_better"], 1)
        self.assertEqual(audit["independent_brier"]["events"], 1)

    def test_changed_readout_is_rejected_both_times(self):
        self.apply("c", "c", 1)
        for change in (lambda p, x, y: p.update(event_reads=[]),
                       lambda p, x, y: x.update(law=[.25]*4),
                       lambda p, x, y: x.update(control=True),
                       lambda p, x, y: y.update(revision="foreign"),
                       lambda p, x, y: y.update(loss=0)):
            with self.assertRaises(ValueError):
                self.apply("d", "d", 1, change=change)
        self.apply("d", "d", 1)
        for key, value in (("parent", "unknown"), ("loss", .4), ("next", "mixture"), ("revision", None)):
            altered = deepcopy(self.rows)
            altered[-1]["trial"][key] = value
            with self.assertRaises(ValueError):
                summarize("52", altered, self.steps, 1)
        self.steps[-1]["segment"] = 2
        with self.assertRaises(ValueError):
            summarize("52", self.rows, self.steps, 1)
        with self.assertRaises(ValueError):
            verify_record(dict(law=[True]), dict(law=[1.]))

    def test_old_receipts_stay_uncredited(self):
        self.reader.consume(self.ticket, self.job, dict(special_circuit_duty=dict(version=1)), {}, {}, {},
                            self.groups, {}, lambda: {}, None)
        with self.assertRaises(ValueError):
            self.reader.consume(self.ticket, self.job, self.duty, {}, {}, {}, self.groups, {}, lambda: {}, None)
        with self.assertRaises(ValueError):
            self.reader.consume(dict(self.ticket, response_choice=self.select()), self.job, {}, {}, {}, {},
                                self.groups, {}, lambda: {}, None)

    def test_goal_denominator_requires_independent_successor(self):
        samples = [dict(group=letter, sequence=i+1, outcome=1+i%2) for i, letter in enumerate("abcd")]
        steps = [self.step(i+1, c, c) for i, c in enumerate("abcde")]
        steps.append(self.step(6, "f", "b"))
        row = dict(problem="parent", version="v", step=5, event="e", reason="settled", samples=samples,
                   fit=[1, 1], check=[1, 1], hits=[1], threshold=[1, 2], admitted=True, paid=True, actual=False,
                   risk_sources=list("abcd"), risk_scope="scope", outcomes="classes", risk_origin="separate",
                   **risk_test([1, 1], [1, 1], [1], Fraction(1, 2)))
        repeated = dict(row, step=6, event="f", actual=True, risk_origin="overlap")
        audit = summarize("54", [row, repeated], steps, 1)
        self.assertEqual(audit["counts"]["comparable"], 2)
        self.assertEqual(audit["counts"]["independent_due"], 1)
        self.assertEqual(audit["counts"]["independent_failed"], 1)
        self.assertEqual(audit["independent_risk"], dict(events=1, predicted=.5, actual=1.))
        self.assertEqual(audit["risk"], dict(events=2, predicted=.5, actual=.5))
        self.assertIsNone(audit["risk_followups"][0]["checked"])
        with self.assertRaises(ValueError):
            summarize("54", [dict(row, risk_sources=["missing"])], steps, 1)
        separate = summarize("54", [dict(row, risk_sources=["missing"], risk_origin="unknown")], steps, 1)
        self.assertIsNone(separate["rates"]["special_risk_independent_failure"]["rate"])
