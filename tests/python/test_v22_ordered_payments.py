"""Check phase declarations against separately paid members, not their reported counters."""
from copy import deepcopy
import unittest

from scripts.v22_operational import digest
from scripts.v22_ordered_payments import OrderedPayments
from tests.python.test_v22_phase_regions import fixture, trial
from scripts.v22_phase_regions import projection, settle_region


def frames(sample):
    return {"frame": [f.reshape(5, 6).tolist() for f in sample.windows]}


def row(sample, i):
    return dict(step=i, event=sample.event, before=sample.before, action=sample.command, boundary="continuous")


def played(*, color=2, old=False, disputed=False, unknown=False):
    prefix, plan = fixture()
    if old or disputed:
        plan["phases"] = [dict(id="p", phase=2, value=9 if disputed else 2, members=[[2, 1]])]
        plan["region"] = projection(prefix, plan)
    prior = dict(frame=[prefix.current.reshape(5, 6).tolist()])
    history = OrderedPayments()
    for i, event in enumerate(prefix.samples, 1):
        history.observe(row(event, i), {}, {}, prior, frames(event))
    current = trial((6, 2, 2), 3, color)
    item = row(current, 3)
    if unknown:
        item["boundary"] = "segment"
    plan["reads"] = ["e0", "e1", "e2"]
    plan["seal"] = digest(plan)
    result = dict(event="e3", status="segment" if unknown else "settled", source=plan["seal"],
                  region=settle_region(plan["region"], None if unknown else current))
    item["generated_reads"] = dict(seal=plan["seal"], region=dict(issue=plan["region"], settlement=result["region"]))
    return history, (item, dict(generated_reads=plan), dict(generated_reads=result), prior, frames(current))


def reseal(args):
    item, decision, check, _, _ = args
    plan = decision["generated_reads"]
    claim = plan["region"]
    del claim["id"]
    claim["id"] = "generated-read/phase/" + digest([plan[k] for k in ("before", "command", "extent", "image")] + [claim])
    del plan["seal"]
    plan["seal"] = digest(plan)
    item["generated_reads"]["seal"] = check["generated_reads"]["source"] = plan["seal"]
    check["generated_reads"]["region"]["id"] = claim["id"]


class OrderedPaymentsTests(unittest.TestCase):
    def test_removed_observations_are_unique_phase_site_pairs(self):
        for old in (False, True):
            history, args = played(old=old)
            history.observe(*args)
            report = history.report()
            counts = report["counts"]
            self.assertEqual((counts["supported"], counts["covered_edits"], counts["additional_edits"]),
                             (1, int(old), 2-int(old)))
            self.assertEqual((counts["returning_members"], counts["unseen_commands"]), (1, 1))
            self.assertEqual(counts["frame_positions"], 90)
            self.assertEqual(report["cases"][0]["first_return"], dict(site=9, start=0, phase=2, value=2, end=0))
            self.assertFalse(report["control"])
            self.assertRaises(ValueError, history.observe, *args)

    def test_unsettled_dispute_and_failure_never_earn_a_completed_response(self):
        for kw, kind in ((dict(color=3), "refuted"), (dict(unknown=True), "unknown"),
                         (dict(disputed=True), "disputed")):
            history, args = played(**kw)
            history.observe(*args)
            report = history.report()
            self.assertEqual(report["counts"][kind], 1)
            self.assertEqual(report["counts"].get("additional_edits", 0), 0)
            self.assertEqual(report["counts"].get("supported", 0), 0)

    def test_unchanged_end_frame_alone_cannot_pay_for_the_word(self):
        for phase, y, x in ((0, 0, 0), (1, 1, 2), (2, 4, 5)):
            history, args = played()
            args[-1]["frame"][phase][y][x] = 8
            self.assertRaises(ValueError, history.observe, *args)

    def test_resealing_an_incomplete_word_or_source_cannot_restore_it(self):
        for key, value in (("added", 0), ("added", True), ("phases", 4), ("proof", ["e2"]),
                           ("proof", ["e3", "e2"]), ("proof", ["e1", "e1"]),
                           ("bounds", [1, 1, 4, 4]), ("kind", "product"),
                           ("words", [[9, [[2, 1, 2], [3, 2, 0]]]]), ("words", [[9, [[2, 0, 2]]]])):
            history, args = played()
            args[1]["generated_reads"]["region"]["options"][0][key] = value
            reseal(args)
            with self.subTest(key=key, value=value):
                self.assertRaises(ValueError, history.observe, *args)

    def test_only_reviewed_payments_enter_windows_and_blind_evidence(self):
        from scripts.v22_lifecycle import attach_ordered
        from scripts.v22_blind_reads import Measurements
        history, args = played()
        history.observe(*args)
        report = history.report()
        names = Measurements()
        self.assertRaises(ValueError, names.evidence.paid_windows, "sample", report)
        names.evidence.generated(args[0]["generated_reads"], dict(game="sample", event="e3", step=3))
        names.evidence.paid_windows("sample", report)
        self.assertEqual(names.dependencies["时序与相位", "转移语义"]["status"], "equivalent")
        self.assertEqual(names.dependencies["适用范围", "迁移与泛化"]["status"], "partial")
        self.assertNotIn(("参照系", "动作落实"), names.dependencies)
        game = dict(windows=[dict(first=1, last=2), dict(first=3, last=3)], m2={})
        attach_ordered(game, report)
        self.assertEqual(game["windows"][0]["ordered"], {})
        self.assertEqual(game["windows"][1]["ordered"], report["counts"])
        for inconsistent in (dict(report, cases=[]), dict(report, counts={}),
                             dict(report, cases=[dict(report["cases"][0], step=4)])):
            self.assertRaises(ValueError, attach_ordered, game, inconsistent)

    def test_reject_lost_record_and_foreign_result(self):
        for mutate in ("source", "result", "unissued", "ticket", "prefix"):
            history, args = played()
            row, issue, result, previous, _ = deepcopy(args)
            if mutate == "source":
                result["generated_reads"]["source"] = "another"
            if mutate == "result":
                result["generated_reads"]["region"]["status"] = "refuted"
            if mutate == "unissued":
                del issue["generated_reads"]["region"]
            if mutate == "ticket":
                del row["generated_reads"]["region"]
            if mutate == "prefix":
                previous["frame"][0][1][1] = 5
            with self.subTest(mutate=mutate):
                self.assertRaises(ValueError, history.observe, row, issue, result, previous, args[-1])

    def test_only_measured_coordinates_and_exact_disagreements(self):
        for key, value in (("site", 2), ("phase", 1), ("id", "changed"),
                           ("legacy", 3), ("expected", 3)):
            history, args = played(disputed=True)
            args[1]["generated_reads"]["region"]["options"][0]["conflicts"][0][key] = value
            reseal(args)
            with self.subTest(key=key):
                self.assertRaises(ValueError, history.observe, *args)
            self.assertFalse(history.report()["cases"])

    def test_expansion_must_be_bounded_by_a_paid_frame_count(self):
        from unittest.mock import patch
        history, args = played()
        args[1]["generated_reads"]["region"]["options"][0]["phases"] = 10**40
        reseal(args)
        with patch("scripts.v22_ordered_payments.measure", side_effect=AssertionError("unbounded expansion")):
            self.assertRaises(ValueError, history.observe, *args)
        self.assertFalse(history.report()["cases"])

    def test_a_matching_alternative_never_upgrades_a_disputed_declaration(self):
        prefix, plan = fixture()
        prefix.samples = (trial((6, 2, 1), 1), trial((6, 2, 3), 2),
                          trial((6, 0, 2), 3, 3), trial((6, 4, 2), 4, 3))
        plan.update(before="e4", reads=["e0", "e1", "e2", "e3", "e4"])
        plan["region"] = projection(prefix, plan)
        plan["seal"] = digest(plan)
        history = OrderedPayments()
        prior = dict(frame=[prefix.current.reshape(5, 6).tolist()])
        for i, event in enumerate(prefix.samples, 1):
            history.observe(row(event, i), {}, {}, prior, frames(event))
        current = trial((6, 2, 2), 5)
        actual = settle_region(plan["region"], current)
        result = dict(event="e5", status="settled", source=plan["seal"], region=actual)
        item = row(current, 5)
        item["generated_reads"] = dict(seal=plan["seal"], region=dict(issue=plan["region"], settlement=actual))
        history.observe(item, dict(generated_reads=plan), dict(generated_reads=result), prior, frames(current))
        out = history.report()
        self.assertEqual(out["counts"], dict(alternatives=2, disputed=1, unseen_commands=1))
        self.assertEqual([r["complete"] for r in out["cases"][0]["outcomes"]], [True, False])
