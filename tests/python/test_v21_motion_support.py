from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v21_motion_applications import motion_supports, valid_motion_supports
from scripts.v21_motion_priority import priority_read
from scripts.v21_scoped_claims import ScopedAudit, dispatch_uses
from tests.bench.v21_motion_support import expected_motion_proof, verify_motion_proof


class AlternativeMotionProofs(unittest.TestCase):
    def test_session_selects_only_a_confirmed_pair(self):
        from scripts.v21_scoped_claims import check_scoped_withdrawal, parse_withdrawal, withdrawal_effect
        key = "23/motion-selected"
        fields = dict(withdraw_scoped_use=key)
        active = dict(fields, max_ordinary_actions=32)
        session = dict(fields, frozen=False, motion_application_version=2, motion_priority_version=1,
                       scoped_use_version=4)
        check_scoped_withdrawal(active, session)
        for breakage in (dict(withhold_motion_priority_sequence=5), dict(withdraw_click_sequence=5),
                         dict(withhold_motion_grant_sequence=2), dict(withhold_regulation_sequence=3),
                         dict(max_ordinary_actions=True), dict(frozen_evaluation=True)):
            with self.assertRaises(ValueError):
                check_scoped_withdrawal(dict(active, **breakage), session)
        for fail in (dict(motion_application_version=1), dict(motion_priority_version=0),
                     dict(scoped_use_version=3), dict(frozen=True)):
            with self.assertRaises(ValueError):
                check_scoped_withdrawal(active, dict(session, **fail))
        for wrong in ("0/motion-both", "23/motion-all", "23/motion-selected ", "23/motion-selected/2"):
            with self.assertRaises(ValueError):
                parse_withdrawal(wrong)
        self.assertEqual(withdrawal_effect(session, 22, "e", [], {}), (None, set()))
        with self.assertRaises(ValueError):
            withdrawal_effect(session, 23, "e", [], {})

    def test_both_forecasts_need_complete_independent_support(self):
        rows = [dict(prior=dict(status=s)) for s in ("new", "supported")]
        application = dict(separate=True, rows=rows)
        service = dict(eligible=True, outcome="supported")
        results = [dict(id=x, status="supported", eligible=True) for x in ("a", "b")]

        def read(a=application, r=results, selected="a", s=service):
            return motion_supports(a, r, selected, s)

        self.assertEqual(read(), ["a", "b"])
        self.assertEqual(read(selected="b"), ["b", "a"])
        self.assertFalse(read(selected=None))
        self.assertFalse(read(a=dict(application, separate=False)))
        for broken in (dict(eligible=False), dict(outcome="refuted"), dict(outcome="unread")):
            self.assertFalse(read(s=dict(service, **broken)))
        for i in range(2):
            for delta in (dict(eligible=False), dict(status="refuted"), dict(status="unread")):
                changed = deepcopy(results)
                changed[i].update(delta)
                self.assertFalse(read(r=changed))
            for verdict in ("unresolved", "refuted", "conflict"):
                changed = deepcopy(application)
                changed["rows"][i]["prior"]["status"] = verdict
                self.assertFalse(read(a=changed))
        with self.assertRaises(ValueError):
            read(r=results[:1] * 2)
        with self.assertRaises(ValueError):
            read(selected="other")

    def test_overlap_excludes_member_from_the_disjoint_pair(self):
        from scripts.v21_scoped_claims import digest, withdrawal_effect

        prior = dict(status="new")
        same = dict(origins=["a", "b"], prior=prior)
        raw = dict(origins=["c", "d"], sources=["f", "g"], prior=prior)
        assisted = dict(raw, member=dict(origins=["a", "d"]))
        packet = dict(separate=False, rows=[same, assisted], repaint=raw)
        service = dict(eligible=True, outcome="supported")
        healthy = dict(status="supported", eligible=True)
        first = dict(healthy, id="1", method="same_site", scope="x")
        used = dict(healthy, id="2", method="displacement", scope="y")
        plain = dict(used, id="3", scope=digest(["metered-frame", "displacement", "t"]))
        results = [first, used, plain]
        paths = motion_supports(packet, results, "2", service)
        self.assertEqual(paths, ["2", "3", "1"])
        self.assertEqual(motion_supports(packet, results, "1", service), ["1", "3", "2"])
        item = dict(selected="2", supports=paths, scope="t", results=results[:2], repaint=plain,
                    disjoint=["1", "3"], control_eligible=True, control_outcome="supported",
                    control="c", event="e", separate=False)
        self.assertTrue(valid_motion_supports(item))
        for broken in (dict(disjoint=["2", "3"]), dict(repaint=used), dict(supports=paths[::-1]),
                       dict(selected="3"), dict(separate=True), dict(control_eligible=False),
                       dict(repaint=dict(plain, scope="unpaid"))):
            self.assertFalse(valid_motion_supports(dict(item, **broken)))
        for broken in (dict(origins=["a", "c"]), dict(sources=["g", "f"]), dict(member={}),
                       dict(origins=["c", None])):
            with self.assertRaises(ValueError):
                motion_supports(dict(packet, repaint=dict(raw, **broken)), results, "2", service)
        self.assertFalse(motion_supports(dict(packet, repaint=dict(raw, prior=dict(status="refuted"))),
                                         results, "2", service))
        with self.assertRaises(ValueError):
            motion_supports(packet, results, "3", service)
        for role, keys in (("selected", paths[:1]), ("alternate", paths[1:]), ("both", paths)):
            session = dict(frozen=False, scoped_use_version=4, motion_application_version=3,
                           withdraw_scoped_use="23/motion-" + role)
            removed, invalid = withdrawal_effect(session, 23, "e", [], dict(motion_application=item))
            self.assertEqual(removed, keys)
            self.assertEqual(invalid, set(keys) | ({"c"} if role == "both" else set()))

    @unittest.skipUnless(os.getenv("TDDE_MOTION_SUPPORT") and os.getenv("TDDE_MOTION_EXPERIMENT"),
                         "Requires real solver serialization of the grant, return, and new scoped reading")
    def test_payment_and_replacement_are_different_readers(self):
        from tests.python.test_v21_motion_experiments import PaidReversal

        source = json.loads(Path(os.environ["TDDE_MOTION_SUPPORT"]).read_bytes())
        trial = PaidReversal()
        trial.setUp()
        stage = source["stage"]

        def replay(item, key=None):
            audit = ScopedAudit()
            for n in (0, 1):
                trial.settle(audit, n)
            d, c = item["decision"], item["check"]
            e, after = trial.receipt("r8")
            _, before = trial.receipt("r7")
            rows = {a["question"]: dict(receipt=a, verified=True) for a in c["control_qualifications"]}
            questions = {q["question"]: (q["status"], q["reason"]) for q in c["question_settlement"]["questions"]}
            session = dict(frozen=False, scoped_use_version=4, motion_experiment_version=2,
                           motion_application_version=2, motion_priority_version=1)
            if key is not None:
                session["withdraw_scoped_use"] = key
            audit.observe(session, dispatch_uses(d), d, c, e, trial.data["groups"], {}, questions, rows,
                          registry=trial.registry, frames=(before, after), receipt=trial.receipt)
            return audit

        ledger = replay(stage)
        app = ledger.motion_applications["r8"]
        a, b = app["supports"]
        self.assertEqual(app["selected"], a)

        def read():
            return priority_read(source["offer"], ledger, None)

        self.assertEqual(read(), source["priority"])
        for intervention in source["cuts"]:
            key = intervention["key"]
            original = intervention["settled"]
            cut = replay(original, key)
            scope = cut.motion_applications["r8"]
            self.assertEqual(scope, app)
            expected = {"8/motion-selected": {a}, "8/motion-alternate": {b},
                        "8/motion-both": {a, b, app["control"]}}
            self.assertEqual(cut.removed, expected[key])
            actual = priority_read(source["offer"], cut, None)
            self.assertEqual(actual, intervention["priority"])
            self.assertFalse(actual["first"])
            for swapped in [None, "7/motion-both", *set(expected) - {key}]:
                with self.assertRaises(ValueError):
                    replay(original, swapped)
            forged = deepcopy(original)
            forged["check"]["scoped_settlement"]["withdraw"] = [app["control"]]
            with self.assertRaises(ValueError):
                replay(forged, key)
        self.assertEqual(len(source["cuts"]), 3)
        ledger.removed.add(a)
        self.assertEqual(read()["issued"][0]["read"], b)
        self.assertEqual(read()["issued"][0]["available"], [b])
        self.assertEqual(read()["status"], "supported")
        self.assertEqual(app["selected"], a)
        ledger.removed.add(b)
        with self.assertRaises(ValueError):
            read()
        ledger.removed.add(app["control"])
        self.assertFalse(read()["first"])
        self.assertIsNone(read()["issued"][0]["read"])
        self.assertEqual(read()["status"], "unresolved")
        for wrong in ([a, a], [], [b, a], [a, "unknown"]):
            data = deepcopy(stage)
            data["check"]["scoped_settlement"]["motion_application"]["supports"] = wrong
            with self.assertRaises(ValueError):
                replay(data)

    @unittest.skipUnless(os.getenv("TDDE_REAL_MOTION_SUPPORT"), "Requires the original settled public prefix")
    def test_real_first_priority_and_all_retractions(self):
        public, result = map(Path, os.environ["TDDE_REAL_MOTION_SUPPORT"].split(os.pathsep))
        self.assert_motion_report(public, result)

    @unittest.skipUnless(os.getenv("TDDE_MEMBER_MOTION_SUPPORT"), "Requires a paid application using a member forecast")
    def test_disjoint_projection_without_changing_historical_adoption(self):
        public, result = map(Path, os.environ["TDDE_MEMBER_MOTION_SUPPORT"].split(os.pathsep))
        self.assert_motion_report(public, result)
        report = json.loads(result.read_bytes())
        self.assertEqual(report["version"], 3)
        self.assertTrue(valid_motion_supports(report["application"]))
        self.assertNotIn(report["application"]["selected"], report["application"]["disjoint"])
        cases = {row["reason"]: row["first_read"] for row in report["cases"]}
        self.assertEqual(cases["member"], cases["preferred"])
        self.assertEqual(cases["member"]["retained"], report["application"]["disjoint"])
        self.assertFalse(cases["displaced_source"]["grant"])
        self.assertEqual(cases["displaced_source"]["retained"], [report["application"]["disjoint"][0]])

    def assert_motion_report(self, public, result):
        expected, later = expected_motion_proof(public)
        original = json.loads(result.read_bytes())
        verify_motion_proof(expected, original)
        self.assertGreater(later, original["baseline"]["priority"]["issued"][0]["sequence"])
        self.assertEqual(original["dispatches"], 0)
        for key in ("manifest", "seal", "original_version", "dispatches", "before"):
            with self.assertRaises(ValueError):
                verify_motion_proof(expected, dict(original, **{key: "different"}))
        for i in range(len(original["cases"])):
            changed = deepcopy(original)
            changed["cases"][i]["first_read"]["state"]["support"].append("unpaid")
            with self.assertRaises(ValueError):
                verify_motion_proof(expected, changed)
        changed = deepcopy(original)
        changed["cases"][0]["first_read"]["priority"]["issued"][0]["read"] = original["application"]["selected"]
        with self.assertRaises(ValueError):
            verify_motion_proof(expected, changed)
