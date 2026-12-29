"""Reopen stored method trials independently of the native process."""
from collections import Counter
from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/"python/src"), str(ROOT/"scripts"), str(ROOT)]

from scripts.v22_generated_methods import MethodReview
from scripts.v22_operational import digest


class TrialReview(unittest.TestCase):
    def test_the_trace_cannot_drop_an_issued_result_or_change_metered_work(self):
        from tests.bench.v22_revision_review import audit_case
        visible = dict(frame=[[[0]]], state="NOT_FINISHED", available_actions=[7], win_levels=1,
                       levels_completed=0, full_reset=False, action_input=dict(id=7, data={}))
        source = "opaque"
        rows = [dict(action=cmd, response=visible) for cmd in ([0, -1, -1], [7, -1, -1])]
        before, event = (digest([source, i]) for i in range(2))
        args = (1, before, event, event, [7, -1, -1], [[0]], [[[0]]], False)
        plan, paid = MethodReview().simulate(*args)
        bill = MethodReview().verify(*args, plan, paid)
        ticket = dict(action=dict(id=7), before_ref=before, scoped_use_version=6)
        timing = {k: 10 for k in ("clients_ns", "clients_bytes", "schedule_ns", "schedule_bytes",
                                 "freeze_ns", "freeze_bytes", "withdrawal_ns")}
        charge = {k: 10 for k in ("settle_ns", "settle_bytes", "client_payment_ns", "client_payment_bytes",
                                 "recovery_ns", "recovery_bytes", "requests", "bridge_ns")}
        issue = dict(ticket=ticket, plan=plan, schedules=[], initial=None, withdrawal=None, other=None, **timing)
        answer = dict(boundary="isolated", check={}, receipt=paid, paid=charge, alternative=None,
                      retained=dict(snapshots=0, pixels=0, pending=0))
        sample = dict(event=event, issue=issue, closed=answer, checked=bill)
        with patch("tests.bench.v22_revision_review.archive", return_value=rows):
            _, work, _ = audit_case("demo", source, iter([sample]), 2)
            self.assertEqual((work["windows"], work["settle_ns"]), (1, 10))
            for key, changes in (("", {"event": before}), ("", {"checked": {}}),
                    ("closed", {"alternative": paid}), ("closed", {"retained": {}}),
                    ("closed", {"paid": dict(charge, requests=-1)}),
                    ("issue", {"plan": dict(plan, command=[1, -1, -1])}),
                    ("issue", {"other": plan}), ("issue", {"clients_ns": False})):
                modified = deepcopy(sample)
                (modified[key] if key else modified).update(changes)
                with self.subTest(field=key), self.assertRaises(ValueError):
                    audit_case("demo", source, iter([modified]), 2)

    def test_costs_are_from_the_published_program_and_clock_samples(self):
        from tests.bench.v22_method_review import audit_cost
        work = {}
        for k, n in (("parent", 6), ("candidate", 3)):
            work[k] = Counter(reads=n, visits=4*n, nodes=2*n)
        samples = {k: [dict(c, execution_ns=c["reads"], generation_ns=1, wall_ns=7,
                            elapsed_ns=4*c["reads"], sent=33, received=15) for _ in range(8)]
                   for k, c in work.items()}
        medians = {k: {field: float(value) for field, value in rows[0].items()} for k, rows in samples.items()}
        cost = dict(samples=samples, medians=medians, fewer_visits=True, faster_service=True, faster_compute=True)
        self.assertTrue(audit_cost(cost, work))
        for defect in ("changed", "omitted", "published", "reordered"):
            altered = deepcopy(cost)
            if defect == "changed":
                altered["samples"]["candidate"][0]["visits"] += 1
            if defect == "omitted":
                altered["samples"]["parent"].pop()
            if defect == "published":
                altered["medians"]["candidate"]["execution_ns"] += 1
            if defect == "reordered":
                altered["faster_service"] = False
            with self.subTest(defect=defect), self.assertRaises(ValueError):
                audit_cost(altered, work)
