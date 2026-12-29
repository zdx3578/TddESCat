import json
import os
from copy import deepcopy
from pathlib import Path
import unittest

from scripts.v14_public_diagnosis_audit import checked_observation_window
from scripts.v21_unclaimed import ObservationAudit, omissions, partition_read
from scripts.v21_scoped_claims import digest


def input_frame(frames):
    return dict(game_id="reading", guid="audit", frame=frames, state="NOT_FINISHED", levels_completed=0,
                available_actions=[1, 2])


def received(n):
    return dict(event_id=f"e{n}", before_ref=f"e{n-1}", sequence=n, completion="confirmed",
                action={"id": 1}, response_blob=f"B{n}")


class FirstObservationTests(unittest.TestCase):
    def setUp(self):
        self.prior = input_frame([[[0, 0, 2], [4, 1, 0]]])
        self.after = input_frame([[[1, 0, 2], [4, 1, 0]], [[0, 2, 2], [4, 1, 0]]])
        claim = dict(event="e2", action={"id": 1}, id="old", window="final", points=[[1, 0]])
        self.check = dict(evidence=dict(residual=[[1, 0]], alternatives=[], public_delta={}), coverage=dict(confirmation_group="g2"),
                          public_relation_feedback=dict(residual_questions=[claim]))
        self.decision = dict(unclaimed_version=1)
        self.session = dict(unclaimed_version=1, frozen=False)
        self.audit = ObservationAudit()
        self.case = json.loads(Path(os.environ["TDDE_OBSERVATION_CASE"]).read_bytes()) if os.environ.get(
            "TDDE_OBSERVATION_CASE") else None

    def test_boundary_or_covered_single_window(self):
        decision = dict(response_operator=dict(status="forecast", parts=[dict(writes=[[0, 1, 4, 3]])]))
        gaps = omissions(self.prior, self.after, received(2), decision, self.check)
        self.assertEqual(gaps["reused"], ["old"])
        self.assertEqual({q["spec"]["kind"] for q in gaps["rows"]}, {"held", "reversal"})
        if self.case:
            self.assertEqual(gaps, self.case["open"])
        after = dict(self.after, levels_completed=1)
        self.assertEqual(omissions(self.prior, after, received(2), decision, self.check)["unknown"], ["missing_successor"])
        self.assertEqual(omissions(self.prior, self.after, received(2), {"isolated_probe": {}}, self.check)["rows"], [])

    def test_first_offer_absence_and_rehashed_tampering(self):
        source = received(2)
        result = ObservationAudit().settle(self.prior, self.after, source, self.decision, self.check, [])
        self.audit.verify(self.session, self.decision, None, dict(self.check, unclaimed=result),
                          source, self.prior, self.after)
        candidate, = self.audit.pending(self.prior, "e3")
        key = digest(["effect_discrimination", ["unclaimed", candidate["scope"], candidate["facts"]]])
        probe = dict(action={"id": 1}, question=key, observation_probe=candidate, queries=[],
                     reason="test_unclaimed_observation", source="effect_discrimination", subject=[candidate["scope"]])
        if self.case:
            self.assertEqual([candidate], self.case["pending"])
            self.assertEqual(probe, {k: self.case["probe"][k] for k in probe})
        check = dict(self.check, public_relation_feedback={}, coverage=dict(confirmation_group="g4"))
        later = received(4)
        check["unclaimed"] = deepcopy(self.audit).settle(self.prior, self.after, later, self.decision, check,
                                                         [(key, candidate)])
        decision = dict(self.decision, task_arbitration=dict(candidates=[probe]), question_contracts=[probe])
        prediction = dict(predicted_values={"question-" + key: probe}, event_reads=["e2"])
        for corrupt in ("offered", "evidence", "outcome", "source", "prefix", "provenance"):
            d, p, c = deepcopy((decision, prediction, check))
            if corrupt == "offered":
                d["task_arbitration"]["candidates"].clear()
            elif corrupt == "evidence":
                p["event_reads"].clear()
            elif corrupt == "outcome":
                c["unclaimed"]["answers"][0]["answer"] = 0
            elif corrupt == "source":
                d["question_contracts"][0]["observation_probe"]["events"].clear()
            elif corrupt == "prefix":
                d["question_contracts"][0]["observation_probe"]["before"] = "other"
            else:
                c["unclaimed"]["fresh"] = []
            with self.subTest(corrupt=corrupt), self.assertRaises(ValueError):
                deepcopy(self.audit).verify(self.session, d, p, c, later, self.prior, self.after)
        arb = dict(candidates=[dict(probe, ready=True, control=False)], choice=dict(question="primary"),
                   ranking_ready=["primary"], served=["primary", key], ready=["primary", key],
                   observation_companions=[key])
        new = dict(decision, task_arbitration=arb, unclaimed_version=3)
        session = dict(self.session, unclaimed_version=3)
        audit = deepcopy(self.audit)
        audit.verify(session, new, prediction, check, later, self.prior, self.after)
        self.assertEqual(audit.stats["companion_reads"], 1)
        self.assertEqual(audit.stats["ranked_reads"], 0)
        for change in (dict(observation_companions=[]), dict(ranking_ready=["primary", key]),
                       dict(served=["primary"]), dict(ready=["primary"]), dict(choice=dict(question=key)),
                       dict(candidates=[dict(probe, ready=True, control=True)])):
            with self.assertRaises(ValueError):
                deepcopy(self.audit).verify(session, dict(new, task_arbitration=dict(arb, **change)),
                                            prediction, check, later, self.prior, self.after)
        with self.assertRaises(ValueError):
            deepcopy(self.audit).verify(session, dict(new, question_contracts=[]),
                                        prediction, check, later, self.prior, self.after)
        self.audit.verify(self.session, decision, prediction, check, later, self.prior, self.after)
        active, future = self.audit.pending(self.prior, "e5")
        self.assertEqual(active["mode"], "repeat")
        self.assertNotEqual(future["scope"], active["scope"])
        self.assertEqual(future["mode"], "subsequent")
        if self.case:
            self.assertEqual(future, self.case["next"])
        offer = dict(probe, question=digest(["effect_discrimination", ["unclaimed", active["scope"], active["facts"]]]),
                     observation_probe=active, subject=[active["scope"]])
        missing = dict(self.decision, task_arbitration=dict(candidates=[offer]))
        with self.assertRaisesRegex(ValueError, "subsequent"):
            self.audit.verify(self.session, missing, None, check, received(6), self.prior, self.after)

    def test_paid_audience_reconstructed_without_additional_votes(self):
        source = dict(self.decision, response_operator=dict(status="forecast", parts=[dict(writes=[[0, 1, 4, 3]])]))
        previous = dict(self.check, public_relation_feedback={})
        result = self.audit.settle(self.prior, self.after, received(2), source, previous, [])
        self.assertEqual(len(result["missed"]["rows"]), 4)
        event = received(4)
        deliveries = []
        active, = self.audit.pending(self.prior, "e3", rebind=True, command={"id": 1}, deliveries=deliveries)
        self.assertEqual(len(deliveries), 3)
        if self.case:
            self.assertEqual(self.case["batch"], dict(missed=result["missed"], active=active,
                                                     deliveries=deliveries))
        self.assertEqual([active], self.audit.pending(self.prior, "e3", rebind=True))
        other = []
        self.audit.pending(self.prior, "e3", rebind=True, command={"id": 2}, deliveries=other)
        self.assertFalse(other)
        key = digest(["effect_discrimination", ["unclaimed", active["scope"], active["facts"]]])
        probe = dict(action={"id": 1}, question=key, observation_probe=active, queries=[],
                     reason="test_unclaimed_observation", source="effect_discrimination", subject=[active["scope"]])
        arb = dict(candidates=[dict(probe, ready=True, control=False)], choice=dict(question="primary"),
                   ranking_ready=["primary"], served=["primary", key], ready=["primary", key],
                   observation_companions=[key])
        selectors = dict(unclaimed_version=4, observation_service_version=1)
        session = dict(self.session, **selectors)
        decision = dict(selectors, task_arbitration=arb, question_contracts=[probe], observation_forecast=deliveries)
        prediction = dict(predicted_values={"question-" + key: probe, "observation_forecast": deliveries},
                          event_reads=["e2"])
        check = dict(previous, coverage=dict(confirmation_group="g4"))
        uses = [(key, active)] + [(None, p) for p in deliveries]
        check["unclaimed"] = deepcopy(self.audit).settle(self.prior, self.after, event, decision, check, uses)
        replay = deepcopy(self.audit)
        replay.verify(session, decision, prediction, check, event, self.prior, self.after)
        self.assertEqual([replay.stats[s] for s in ("offers", "companion_reads", "passive_reads", "actual_read")],
                         [1, 1, 3, 4])
        later = []
        ranked = replay.pending(self.prior, "e5", command={"id": 1}, deliveries=later)
        self.assertEqual(len(ranked), 1)
        self.assertTrue(all(p["mode"] == "subsequent" for p in later))
        self.assertEqual(len(later), 4)
        for change in (deliveries[:-1], deliveries[::-1], deliveries + [active], deliveries + deliveries,
                       [dict(deliveries[0], events=["e4"]), *deliveries[1:]], [], deliveries[0]):
            with self.subTest(change=change), self.assertRaises(ValueError):
                altered = dict(decision, observation_forecast=change)
                forged = dict(prediction, predicted_values=dict(prediction["predicted_values"], observation_forecast=change))
                deepcopy(self.audit).verify(session, altered, forged, check, event, self.prior, self.after)
        for field in (dict(observation_service_version=0), dict(observation_service_version=True),
                      dict(observation_service_version=2), dict(isolated_probe={})):
            with self.subTest(field=field), self.assertRaises(ValueError):
                deepcopy(self.audit).verify(session, dict(decision, **field), prediction, check, event,
                                            self.prior, self.after)
        with self.assertRaises(ValueError):
            self.audit.verify(session, decision, dict(prediction, event_reads=[]), check, event, self.prior, self.after)

    def test_window_reports_unanswered_and_read_separately(self):
        result = self.audit.settle(self.prior, self.after, received(2), self.decision, self.check, [])
        gap, = result["missed"]["rows"]
        window = dict(open=[dict(scope=gap["scope"], cause="no_joint_window")], unknown=[], read=[], reused=1)
        checked_observation_window(dict(observations=window), dict(unclaimed=result))
        for changed in (dict(window, reused=0), dict(window, open=[]), dict(window, unknown=["missing_successor"])):
            with self.assertRaisesRegex(ValueError, "Window changed"):
                checked_observation_window(dict(observations=changed), dict(unclaimed=result))

    def test_actual_window_projection_preserves_confirmed_reviews(self):
        from scripts.v14_public_windows import audited_action

        event = received(2)
        result = self.audit.settle(self.prior, self.after, event, self.decision, self.check, [])
        gap, = result["missed"]["rows"]
        settlement = dict(updates=[dict(fact=gap["scope"], purpose="test")])
        report = dict(observations=dict(open=[dict(scope=gap["scope"], cause=gap["cause"])],
                                        unknown=[], read=[], reused=1), scoped_settlement=settlement)

        def project(check):
            return audited_action(event, self.prior, dict(before_ref=event["before_ref"]), {}, check,
                                  [], {}, [], [], [], {}, None, {}, None, [])

        checked = project(dict(unclaimed=result, scoped_settlement=settlement))
        checked_observation_window(report, checked)
        for changed in (dict(report, scoped_settlement={}), dict(report, observations={}),
                        dict(scoped_settlement=settlement), dict(observations=report["observations"])):
            with self.assertRaises(ValueError):
                checked_observation_window(changed, checked)
        checked_observation_window({}, project({}))
        with self.assertRaises(ValueError):
            checked_observation_window(report, project({}))

    def test_incompatible_same_colour_roles_are_not_combined(self):
        rows = [dict(readings=[0, 1, 0, 0, 0], answer=1), dict(readings=[0, 0, 0, 0, 0], answer=0)]
        self.assertEqual(partition_read(rows, rows[0]["readings"]), ([[1]], 1))
        self.assertIsNone(partition_read(rows, [0, 4, 0, 0, 0]))
        self.assertIsNone(partition_read(rows + [dict(rows[0], answer=0)], rows[0]["readings"]))
