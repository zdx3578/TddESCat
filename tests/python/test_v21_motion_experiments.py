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
        stage = self.data["stages"][step] if step < 3 else self.data["applied"]
        block, check = stage["decision"], stage["check"]
        event, after = self.receipt("r"+str(min(step, 2)+6))
        _, prior = self.receipt(event["before_ref"])
        rows = {a["question"]: dict(receipt=a, verified=True) for a in check["control_qualifications"]}
        questions = {q["question"]: (q["status"], q["reason"]) for q in check["question_settlement"]["questions"]}
        session = dict(frozen=False, scoped_use_version=4, motion_experiment_version=2)
        if step == 3:
            session.update(motion_application_version=1)
        audit.observe(session, dispatch_uses(block), block, check, event, self.data["groups"],
                      {}, questions, rows, registry=self.registry, frames=(prior, after), receipt=self.receipt)

    def test_primary_application_preserves_two_readers_and_one_command(self):
        from scripts.v21_scoped_claims import ScopedAudit, scoped_verdict
        audit = ScopedAudit()
        for step in (0, 1, 3):
            self.settle(audit, step)
        paid, = audit.report()["motion_applications"]
        self.assertEqual(audit.report()["interventions"], 3)
        self.assertTrue(paid["control_eligible"] and paid["separate"])
        self.assertEqual(paid["control_outcome"], "supported")
        self.assertEqual(paid["resolution"], audit.motion_paid["r6"]["id"])
        self.assertEqual([r["method"] for r in paid["results"]], ["same_site", "displacement"])
        for row in paid["results"]:
            self.assertEqual(row["status"], "supported")
            self.assertTrue(row["eligible"])
        verdict = scoped_verdict(self.data["applied"]["check"], self.receipt("r8")[0])
        self.assertEqual(verdict["application"]["selected"], paid["selected"])
        with self.assertRaises(ValueError):
            self.settle(audit, 3)

    def test_join_checks_origin_terminal_application_and_selected_method(self):
        from scripts.v21_scoped_claims import ScopedAudit
        from tests.python.control_link_cases import reviewed

        audit = ScopedAudit()
        steps = []
        for i, step in enumerate((0, 1, 3)):
            self.settle(audit, step)
            stage = self.data["stages"][i] if i < 2 else self.data["applied"]
            steps.append(dict(stage, event=self.receipt(f"r{i+6}")[0]))
            result = reviewed(audit, steps)
            self.assertEqual(result["uses"], 1)
            self.assertEqual(result["applications"], int(i == 2))
            self.assertEqual(result["results"], {"pending" if i == 0 else "supported": 1})
        row, = result["rows"]
        applied, = row["applications"]
        self.assertEqual((row["original"], row["edge_status"]), ("unresolved", "supported"))
        self.assertEqual(applied["dispatch"]["ordinary"], 3)
        self.assertEqual(result["verified_applications"], 1)
        changed = deepcopy(steps)
        changed[0]["decision"]["task_arbitration"]["choice"]["question"] = "other"
        with self.assertRaises(ValueError):
            reviewed(audit, changed)
        payment = dict(audit.motion_applications["r8"])
        with self.assertRaisesRegex(ValueError, "earlier control"):
            reviewed(audit, steps, priority=[dict(
                reader=payment["question"], event="r8", target=payment["scope"], primary=True,
                scope=next(scope for scope, facts in audit.history.items() if payment["control"] in facts),
                issued=[dict(id=payment["control"], sequence=8, event="r8")])])
        self.assertEqual([q["selected"] for q in applied["predictions"]], [True, False])
        for key in ("resolution", "grant", "request", "before_ref", "scope", "control", "selected"):
            tampered = deepcopy(audit)
            tampered.motion_applications["r8"][key] = "other"
            with self.assertRaises(ValueError):
                reviewed(tampered, steps)
        self.assertEqual(reviewed(audit, steps), result)
        revoked = deepcopy(audit)
        revoked.removed.add(row["resolution"]["fact"])
        withdrawn, = reviewed(revoked, steps)["rows"]
        self.assertFalse(withdrawn["currently_retained"])
        self.assertEqual(withdrawn["current_scope_status"], "unresolved")
        self.assertEqual(withdrawn["applications"], row["applications"])

    def test_changed_or_repeated_successor_is_settled_per_forecast(self):
        from scripts.v21_scoped_claims import ScopedAudit
        from scripts.v21_motion_applications import method_read

        for case in ("rejected", "shared"):
            with self.subTest(case=case):
                self.setUp()
                audit = ScopedAudit()
                for step in (0, 1):
                    self.settle(audit, step)
                self.data["applied"] = self.data[case]
                if case == "rejected":
                    self.data["raw"]["r8"]["frame"][0][7][11] = 6
                else:
                    self.data["groups"]["r8"] = self.data["groups"]["r3"]
                self.settle(audit, 3)
                row, = audit.report()["motion_applications"]
                expected = ["refuted", "refuted"] if case == "rejected" else ["supported", "unresolved"]
                self.assertEqual(row["control_outcome"], "refuted" if case == "rejected" else "dependent")
                for forecast, status in zip(row["results"], expected, strict=True):
                    self.assertEqual(method_read(audit, forecast["scope"], 7)["status"], "new")
                    self.assertEqual(method_read(audit, forecast["scope"], 8)["status"], status)

    def test_application_rejects_substitution_and_post_selection(self):
        from scripts.v21_scoped_claims import ScopedAudit
        mutations = [
            lambda u, a, p: u.update(participation="shared"),
            lambda u, a, p: u.pop("application"),
            lambda u, a, p: a.update(preferred="displacement"),
            lambda u, a, p: a["rows"][0].update(prediction="0"*64),
            lambda u, a, p: a["rows"][1].update(sources=["r3", "r4"]),
            lambda u, a, p: a["rows"][1]["prior"].update(groups=7),
            lambda u, a, p: p.update(resolution=p["request"]),
            lambda u, a, p: p["results"][0].update(eligible=False),
            lambda u, a, p: self.data["raw"]["r8"]["frame"][0][1].__setitem__(11, 7),
        ]
        for i, change in enumerate(mutations):
            with self.subTest(change=i):
                self.setUp()
                audit = ScopedAudit()
                self.settle(audit, 0)
                self.settle(audit, 1)
                stage = self.data["applied"]
                use = stage["decision"]["question_contracts"][0]["control_use"]
                change(use, use["application"], stage["check"]["scoped_settlement"]["motion_application"])
                with self.assertRaises(ValueError):
                    self.settle(audit, 3)
                self.assertFalse(audit.motion_applications)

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
        from tests.python.control_link_cases import reviewed

        head = dict(self.data["stages"][0], event=self.receipt("r6")[0])
        links = reviewed(audit, [head], reset=event)
        self.assertEqual(links["results"], {"interrupted": 1})
        self.assertEqual(links["verified_applications"], 0)
        self.assertTrue(links["rows"][0]["resolution"]["dispatch"]["reset"])
        with self.assertRaises(ValueError):
            self.settle(audit, 1)
