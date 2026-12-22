"""Settlement affects exactly one later ranking read, without retracting a grant."""
import json
import os
import unittest
from copy import deepcopy
from pathlib import Path

from scripts.v21_control_service import REVISIT
from scripts.v21_metered_motion import MASK, PRIORITY_MASK
from scripts.v21_motion_priority import MotionPriorities, check_session, priority_read, priority_view
from scripts.v21_scoped_claims import ScopedAudit, digest
from tests.bench.v14_program_process import Fairness


class MotionPriorityTests(unittest.TestCase):
    def setUp(self):
        self.session = dict(motion_priority_version=1, motion_application_version=1, source_route_version=1,
                            frozen=False)
        self.payment = dict(grant="g", request="p", resolution="r")
        self.offer = dict(source="spatial", reason=REVISIT, question="q", control=True, metered_offer={},
                          return_receipt=self.payment, control_use=dict(scope="s", mode="adopt", grant="g"))
        self.ledger = ScopedAudit()
        self.scope = digest(["control-service", "q", "s"])
        self.fact = dict(id="f", question="q", reader="q", scope=self.scope, purpose="control", event="e",
                         sequence=8, eligible=True, outcome="supported", group="root", proof="proof")
        self.application = dict(**self.payment, control="f", control_eligible=True,
                                control_outcome="supported", event="e", scope="s", question="q")

    def test_one_diagnostic_only(self):
        e = {PRIORITY_MASK: 8, "max_ordinary_actions": 9}
        s = dict(self.session, **{PRIORITY_MASK: 8})
        check_session({}, {})
        check_session(e, s)
        for key, v in [(MASK, 7), (PRIORITY_MASK, True), (PRIORITY_MASK, 9), ("max_ordinary_actions", 0),
                       ("frozen_evaluation", True)]:
            with self.assertRaises(ValueError):
                check_session({**e, key: v}, s)
        for field in (PRIORITY_MASK, "source_route_version", "motion_priority_version", "motion_application_version"):
            broken = s.copy()
            del broken[field]
            with self.assertRaises(ValueError):
                check_session(e, broken)

    def test_require_prior_service_same_payment_and_actual_application(self):
        def read():
            return priority_read(self.offer, self.ledger, 8)

        self.assertEqual(read()["status"], "fresh")
        self.ledger.history[self.scope]["f"] = self.fact
        self.assertFalse(read()["first"])
        for k in self.application:
            self.ledger.motion_applications["e"] = {**self.application, k: None}
            self.assertFalse(read()["withheld"], k)
        self.ledger.motion_applications["e"] = self.application
        self.assertTrue(read()["withheld"])
        for k, v in (("eligible", False), ("outcome", "refuted"), ("sequence", 9)):
            original, self.fact[k] = self.fact[k], v
            self.assertFalse(read()["withheld"])
            self.fact[k] = original
        self.ledger.history[self.scope]["other"] = dict(self.fact, id="other", sequence=9, event="next")
        self.assertFalse(read()["withheld"])
        self.ledger.removed.add("f")
        self.assertFalse(read()["withheld"])
        self.ledger.removed.add("other")
        self.assertEqual(read()["status"], "unresolved")
        self.assertFalse(read()["first"])
        self.offer["control_use"]["grant"] = "foreign"
        with self.assertRaises(ValueError):
            read()

    def test_mask_is_ephemeral(self):
        state = Fairness()
        state.metered_dispatches.update({("q", "s"), ("q", "other")})
        decision = dict(motion_priority=[dict(reader="q", target="s", withheld=True)])
        self.assertEqual(priority_view(state, decision).metered_dispatches, {("q", "other")})
        self.assertEqual(state.metered_dispatches, {("q", "s"), ("q", "other")})
        decision["motion_priority"].append(dict(reader="q", target="other", withheld=True))
        with self.assertRaises(ValueError):
            priority_view(state, decision)

    @unittest.skipUnless(os.getenv("TDDE_MOTION_PRIORITY"), "native paid application")
    def test_cross_language(self):
        x = json.loads(Path(os.environ["TDDE_MOTION_PRIORITY"]).read_bytes())
        q, applied = x["offer"], x["applied"]
        self.assertEqual(priority_read(q, self.ledger, 8), x["fresh"])
        for fact in applied["facts"]:
            self.ledger.history[fact["scope"]][fact["id"]] = fact
        a = applied["motion_application"]
        self.ledger.motion_applications[a["event"]] = a
        self.assertEqual(priority_read(q, self.ledger, None), x["prior"])
        self.assertEqual(priority_read(q, self.ledger, 8), x["cut"])
        self.ledger.removed.add(x["blocked"])
        self.assertEqual(priority_read(q, self.ledger, 8), x["left"])

    @unittest.skipUnless(os.getenv("TDDE_MOTION_ROUND"), "original arbitration and preceding settlements")
    def test_actual_ranking_and_independent_rebuild(self):
        records = json.loads(Path(os.environ["TDDE_MOTION_ROUND"]).read_bytes())
        original = MotionPriorities({}, self.ledger)
        checked = MotionPriorities(self.session, self.ledger)
        for t in records:
            state = Fairness()
            state.remaining = dict.fromkeys(t["remaining"])
            state.endpoint_pending = dict.fromkeys(t["endpoint_pending"])
            state.history_pending = set(t["history_pending"])
            state.blocked = set(t["blocked"])
            state.metered_dispatches = set(map(tuple, t["dispatches"]))
            for fact in t["facts"]:
                self.ledger.history[fact["scope"]][fact["id"]] = fact
            self.ledger.motion_applications.update(t["applications"])
            decision = dict(task_arbitration=t["arb"])
            original.observe(t["event"], decision, {}, state, set(t["continued"]))
            fields = set(original.receipts[-1]) - {"event", "sequence", "primary", "continued", "comparison"}
            row = {k: original.receipts[-1][k] for k in fields}
            prediction = dict(event_reads=[f["event"] for f in row["issued"]])

            def observe(new, **extra):
                checked.observe({**t["event"], **extra}, new, prediction, state, set(t["continued"]))

            with self.assertRaises(ValueError):
                observe(decision)
            sealed = deepcopy(row)
            decision["motion_priority"] = [sealed]
            observe(decision)
            if row["issued"]:
                with self.assertRaisesRegex(ValueError, "future"):
                    observe(decision, sequence=row["issued"][0]["sequence"])
                prediction["event_reads"].clear()
                with self.assertRaisesRegex(ValueError, "roots"):
                    observe(decision)
            sealed["first"] = not sealed["first"]
            with self.assertRaisesRegex(ValueError, "changed motion priority"):
                observe(decision)
        self.assertEqual(original.receipts, checked.receipts)
        counts = checked.report()["counts"]
        self.assertEqual((counts["fresh"], counts["supported"], counts["changed_command"]), (1, 1, 1))
        self.assertEqual(counts["unknown_alternative"], 0)
