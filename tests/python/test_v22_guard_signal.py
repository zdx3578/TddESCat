"""A causal comparison must preserve the caller, the event order, and every substitute."""
from copy import deepcopy
from unittest import TestCase

from scripts.v22_blind_reads import Measurements, review
from scripts.v22_guard_signal import validate_arm, validate_later


def option(value, support):
    return dict(value=value, status="known", path=[[0, 7, 8]] if value == 2 else [], support=support)


def example():
    receipt = dict(event="published", step=2, before="failure", command=[1, -1, -1], seal="p2")
    earlier = dict(program="read", port=[0, 7], publication=None, conflict=["earlier", "failure"],
                   at_issue={"with": option(2, ["failure"]), "without": option(1, ["earlier"]), "kept_port": False})
    earlier["at_use"] = deepcopy(earlier["at_issue"])
    record = dict(failure="failure", old_step=1, old_seal="p1", old=1, kind="split", sites=[8],
                  status="different", variants=[earlier], fixed=[8], failed=[8], observed=[2], role="r")
    now = dict(event="used", step=3, before="published", command=[1, -1, -1], seal="p3")
    after = dict(**now, registration=dict(**receipt, prior=0, activation=record),
                 programs=["read"], same_command=True, same_prior=True, status="same", continued=[8],
                 strict=True, observed=[2], without_registration=option(2, ["failure"]),
                 without_both=option(1, ["earlier"]), actual_reader={
                     "with": option(2, ["failure", "published"]), "without": option(2, ["published"]),
                     "kept_port": True})
    history = {"failure": dict(event="failure", step=1, before="earlier", seal="p1"),
               "published": receipt, "used": now, "earlier": dict(step=0)}
    return history, after


class MaskEvidence(TestCase):
    def test_activation_only_is_not_later_use(self):
        ledger = Measurements()
        ledger.evidence.guard_observations(dict(examples={"split_gain": {"event": "e1"}}, counts={}))
        self.assertEqual(ledger.feedback["实际结果", "转移语义"]["status"], "partial")
        ledger.evidence.guard_feedback(dict(examples={"later_split_restored": {"event": "e2"}}, counts={}))
        self.assertEqual(ledger.feedback["实际结果", "转移语义"]["status"], "equivalent")
        self.assertEqual(ledger.feedback["实际结果", "证据来源"]["status"], "equivalent")
        self.assertRaises(ValueError, review, None, None, None, signals="changed", signal_sha256="fake")
        self.assertRaises(ValueError, review, None, None, None, later="changed", later_sha256="fake")

    def test_both_labels_must_actually_be_removed(self):
        history, row = example()
        self.assertEqual(validate_later(row, history), "restored")
        for changes in (dict(without_both=option(1, ["failure"])), dict(continued=[]),
                        dict(programs=["different"]), dict(before="earlier"), dict(strict=False)):
            self.assertRaises(ValueError, validate_later, dict(row, **changes), history)

    def test_old_outcome_and_future_receipt_cannot_support_the_negative_arm(self):
        history, row = example()
        for support in (["failure"], ["used"], ["missing"]):
            self.assertRaises(ValueError, validate_arm, option(1, support), history, 3, {"failure"})
        other = deepcopy(row)
        other["registration"]["activation"]["variants"][0]["at_issue"]["without"]["support"] = ["published"]
        self.assertRaises(ValueError, validate_later, other, history)
