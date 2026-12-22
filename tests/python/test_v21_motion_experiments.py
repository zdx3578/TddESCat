"""The second leg must derive from a fresh, actually issued motion validation."""
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v14_control_qualification import control_context
from scripts.v21_control_service import checked_spatial_service
from scripts.v21_metered_motion import check_metered_offer
from scripts.v21_motion_experiments import (
    check_experiment, experiment_questions, register_experiment, request_of,
)


@unittest.skipUnless(os.getenv("TDDE_MOTION_EXPERIMENT"), "Julia reversible input exercise")
class PaidReversal(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(Path(os.environ["TDDE_MOTION_EXPERIMENT"]).read_bytes())
        self.version = request_of(self.data["choices"][0])["version"]
        self.first, self.second, self.adopt = self.data["choices"]
        self.use = self.data["payments"][0]
        self.grant = self.data["admitted"]["admitted"]
        self.record = dict(grant=self.grant, definition=self.use["definition"], withdrawn=False,
                           control_training=self.use["training"])
        register_experiment(self.record, self.use)
        self.registry = {self.grant["scope"]: self.record}

    def receipt(self, ref):
        return self.data["rows"][ref], self.data["raw"][ref]

    def validate(self, offer, n, *, budget=None, registry=None, drop=None):
        previous, prior = self.receipt("r"+str(n))
        row, _ = self.receipt("r"+str(n+1))
        decision = dict(metered_motion_version=1, motion_experiment_version=self.version,
                        task_arbitration=dict(remaining_actions=8-n if budget is None else budget))
        reads = {"r"+str(k) for k in range(1, n+1)} - {drop}
        if registry is None:
            registry = self.registry if n > 5 else {}
        d = offer["spatial_service"]["definition"]
        context = control_context(d, decision, row, previous, prior, self.receipt)
        checked_spatial_service(offer, registry, reads, prior, context, n, self.receipt)
        if "metered_offer" in offer:
            check_metered_offer(offer, previous, reads, context, self.receipt)
        check_experiment(offer, decision, registry, reads, previous, prior, self.receipt)

    def test_three_actual_services_and_distinct_scopes(self):
        self.validate(self.first, 5)
        self.validate(self.second, 6)
        self.validate(self.adopt, 7)
        self.assertIsNone(self.first["control_use"]["grant"])
        self.assertEqual(self.adopt["control_use"]["grant"], self.grant["id"])
        self.assertNotEqual(self.second["control_use"]["scope"], self.grant["scope"])

    def test_missing_or_shared_first_dispatch(self):
        for row in ({}, dict(self.record, withdrawn=True), dict(self.record, grant=None)):
            with self.assertRaises(ValueError):
                self.validate(self.second, 6, registry={self.grant["scope"]: row})
        del self.record["motion_experiment"]
        register_experiment(self.record, dict(self.use, participation="shared"))
        with self.assertRaises(ValueError):
            self.validate(self.second, 6)

    def test_no_detached_or_rewritten_inverse(self):
        for p, n in ((self.first, 5), (self.second, 6)):
            for field in request_of(p):
                with self.subTest(n=n, field=field):
                    copy = deepcopy(p)
                    request_of(copy)[field] = "wrong"
                    with self.assertRaises((ValueError, KeyError, TypeError)):
                        self.validate(copy, n)
            with self.assertRaises(ValueError):
                self.validate(p, n, budget=7-n)
            with self.assertRaises(ValueError):
                self.validate(p, n, drop="r4")
        with self.assertRaises(ValueError):
            self.validate(self.first, 5, registry={"old": self.record})
        self.data["raw"]["r6"]["frame"][0][7][15] = 9
        with self.assertRaises(ValueError):
            self.validate(self.second, 6)

    def test_no_double_vote_or_displacement_of_obligations(self):
        for p in (self.first, self.second):
            q = p["question"]
            self.assertEqual(experiment_questions([p], True, set(), set(), set(), []), {q})
            for args in (([p, p], True, set(), set(), set(), []), ([p], False, set(), set(), set(), []),
                         ([p], True, set(), {"plan"}, set(), []), ([p], True, set(), set(), set(), ["waiting"]),
                         ([p, self.adopt], True, {self.adopt["question"]}, set(), set(), [])):
                self.assertEqual(experiment_questions(*args), set())

    def settle(self, audit, step):
        from scripts.v21_scoped_claims import dispatch_uses
        stage = self.data["stages"][step]
        block, check = stage["decision"], stage["check"]
        event, after = self.receipt("r"+str(step+6))
        _, prior = self.receipt(event["before_ref"])
        rows = {a["question"]: dict(receipt=a, verified=True) for a in check["control_qualifications"]}
        questions = {q["question"]: (q["status"], q["reason"]) for q in check["question_settlement"]["questions"]}
        session = dict(frozen=False, scoped_use_version=4, motion_experiment_version=2)
        audit.observe(session, dispatch_uses(block), block, check, event, self.data["groups"],
                      {}, questions, rows, registry=self.registry, frames=(prior, after))

    def test_external_restoration_is_required_for_an_adoption(self):
        from scripts.v21_motion_settlements import check_activation
        from scripts.v21_scoped_claims import ScopedAudit
        audit = ScopedAudit()
        reads = set(self.data["rows"])
        self.settle(audit, 0)
        self.assertEqual(len(audit.report()["pending_motions"]), 1)
        with self.assertRaises(ValueError):
            check_activation(self.adopt, self.record, reads)
        self.settle(audit, 1)
        self.assertEqual(len(audit.report()["pending_motions"]), 0)
        self.assertEqual(audit.motion_paid["r6"]["result"], "supported")
        check_activation(self.adopt, self.record, reads)
        check_activation(self.data["masked"][0], self.record, reads)
        with self.assertRaises(ValueError):
            check_activation(self.adopt, self.record, reads-{"r7"})
        self.settle(audit, 2)
        self.assertEqual(audit.report()["interventions"], 3)
        self.assertEqual(len(audit.motion_paid), 1)
        with self.assertRaises(ValueError):
            self.settle(audit, 2)

    def test_wrong_meter_or_rewritten_history_invalidates_paid_restoration(self):
        from scripts.v21_scoped_claims import ScopedAudit
        audit = ScopedAudit()
        self.settle(audit, 0)
        cases = [
            lambda: self.data["raw"]["r7"]["frame"][0][7].__setitem__(15, 9),
            lambda: self.data["groups"].update(r7=self.data["groups"]["r6"]),
            lambda: self.data["stages"][1]["check"]["scoped_settlement"]["motion_payment"].update(result="refuted"),
            lambda: self.data["stages"][1]["decision"]["question_contracts"][0]["control_use"].update(participation="shared"),
        ]
        source = deepcopy(self.data)
        for i, mutate in enumerate(cases):
            with self.subTest(case=i):
                self.data = deepcopy(source)
                mutate()
                with self.assertRaises(ValueError):
                    self.settle(deepcopy(audit), 1)

    def test_reset_is_a_terminal_interruption(self):
        from scripts.v21_scoped_claims import ScopedAudit
        audit = ScopedAudit()
        self.settle(audit, 0)
        event, interruption = self.data["reset_event"], self.data["interrupted"]
        with self.assertRaises(ValueError):
            audit.reset(event, None, dict(interruption, updates=[]))
        audit.reset(event, None, interruption)
        self.assertEqual(audit.motion_paid["r6"]["outcome"], "interrupted")
        self.assertIsNone(interruption["fact"]["group"])
        with self.assertRaises(ValueError):
            self.settle(audit, 1)
