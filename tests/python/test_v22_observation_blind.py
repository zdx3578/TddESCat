"""Independent order and feedback reconstruction under a sealed notification study."""
from copy import deepcopy
from unittest import TestCase

import numpy as np

from scripts.v22_generated_reads import Prefix
from scripts.v22_observation_blind import Effects
from scripts.v22_phase_availability import settle_availability
from tests.python.test_v22_phase_availability import B, CMD, history, payment, plan


def settlements():
    prefix, notices = history()
    record = Effects("tiny", {})
    record.register(notices[0], prefix.samples[-1], notices[0]["origin"])
    before = plan(prefix, notices)
    first = payment("e2", "e3", B, [B, B, B])
    a, second = settle_availability(before, notices, "e3", first)
    reopened = Prefix([*prefix.samples, first], np.array([B], dtype=np.uint8), CMD)
    ready = plan(reopened, second)
    last = payment("e3", "e4", B, [B, [5, 5, 1], B])
    b, _ = settle_availability(ready, second, "e4", last)
    return record, (prefix, before, first, a), (reopened, ready, last, b)


def take(report, data):
    prefix, offer, sample, result = data
    pre = report.issue(prefix, offer["phase_availability"])
    report.settle(dict(step=len(prefix.samples)+1, event=sample.event, seal=offer["seal"]),
                  prefix, pre, result, sample)


class Blind(TestCase):
    def test_original_failure_later_erasure_and_repaired_eligibility(self):
        report, old, new = settlements()
        take(report, old)
        take(report, new)
        self.assertEqual(report.counts["broken"], 1)
        self.assertEqual(report.counts["split_lag"], 1)
        self.assertEqual(report.counts["split_lag_received"], 2)
        self.assertEqual(report.counts["split_lag_recovered"], 1)
        self.assertEqual(report.examples["split_lag"]["link"]["difference"], [1, 3])
        self.assertGreaterEqual(report.counts["cut_lost"], 1)
        self.assertEqual(report.counts["paid"], 2)

    def test_renewal_cannot_skip_the_payer_or_claim_an_old_correct_answer(self):
        report, old, new = settlements()
        self.assertRaises(ValueError, take, report, new)
        for part in ("parent", "source", "failure", "generation"):
            report, old, new = settlements()
            old[-1]["received"][0][part] = 7
            self.assertRaises(ValueError, take, report, old)
        report, old, new = settlements()
        take(report, old)
        new[-1]["uses"][0]["event"] = "e3"
        self.assertRaises(ValueError, take, report, new)

    def test_unknown_and_missing_do_not_count_as_permissions(self):
        report, old, _ = settlements()
        for key in ("phase", "issuer", "prior", "source", "origin"):
            original = next(iter(report.pending.values()))
            self.assertRaises(ValueError, report.register, dict(deepcopy(original), **{key: "-"}),
                              old[0].samples[-1], original["origin"])
        forged = deepcopy(old)
        forged[-1]["uses"][0]["status"] = "supported"
        self.assertRaises(ValueError, take, report, forged)
        report, old, _ = settlements()
        old[1]["phase_availability"]["programs"][0]["path"] = [[0, 1, 1]]
        self.assertRaises(ValueError, take, report, old)

    def test_reissued_caller_cannot_reuse_an_unsealed_study(self):
        import tempfile
        from pathlib import Path
        from scripts.v22_guard_blind import stamp
        from scripts.v22_observation_blind import SealedObservations
        from scripts.v22_blind_reads import review
        with tempfile.TemporaryDirectory() as home:
            path = Path(home)
            summary = path/"summary.json"
            summary.write_text("{}")
            self.assertRaisesRegex(ValueError, "stamp", SealedObservations, path, "0"*64)
            self.assertRaisesRegex(ValueError, "manifest", SealedObservations, path, stamp(summary))
            self.assertRaisesRegex(ValueError, "observation", review, path, path, path, observations=path)

    def test_a_deleted_real_notification_does_not_grant_action_authority(self):
        from scripts.v22_observation_blind import align
        from scripts.v22_blind_reads import Measurements
        report, old, new = settlements()
        root = next(iter(report.pending))
        report.branches = {root: dict(offers={})}
        take(report, old)
        take(report, new)
        data = Measurements()
        align(data, report.examples)
        self.assertEqual(data.feedback["修订对象", "学习规则"]["status"], "equivalent")
        self.assertIn("反馈闭合", data.dimensions)
        self.assertNotIn("决定权限", data.dimensions)
        self.assertNotIn("目标来源", data.dimensions)
        self.assertEqual(report.counts["paid_revision_slots"], 2)
        # A role-level change which another reader physically fills at
        # the same sites is not an extra paid read.
        report, old, new = settlements()
        report.branches = {root: dict(offers={(2, 1): True, (2, 2): True})}
        take(report, old)
        take(report, new)
        self.assertEqual(report.counts["paid_revision"], 0)
        self.assertNotIn("paid_revision", report.examples)

    def test_mask_with_no_effect_or_noncausal_history_reopens_closure(self):
        from scripts.v22_observation_blind import align
        from scripts.v22_blind_reads import Measurements
        record, old, new = settlements()
        root = next(iter(record.pending))
        record.branches = {root: dict(offers={})}
        take(record, old)
        take(record, new)
        self.assertEqual(record.counts["isolated"], 1)
        item = record.examples["isolated"]
        self.assertEqual(item["link"]["without_payment"]["effect"], "reversed")
        for link in (dict(item["link"], reactivated=False), dict(item["link"], without_payment={"effect": "same"})):
            self.assertRaises(ValueError, align, Measurements(), {"isolated": dict(item, link=link)})
        bad = dict(item, counterfactual=dict(item["counterfactual"], changed=[2]))
        self.assertRaises(ValueError, align, Measurements(), {"isolated": bad})
