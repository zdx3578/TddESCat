"""Check endpoint questions against the declared frame of each public reading."""

import unittest
from hashlib import sha256

from scripts.v14_public_validation import checked_question_outcomes
from tests.bench.v14_numeric_process import checked_endpoint_windows, digest


class EndpointOutcomes(unittest.TestCase):
    def verify(self, forecasts, result, *, mutate=None):
        action = {"id": 4}
        event = dict(action=action, before_ref="before", event_id="after")
        prior = dict(game_id="test", guid="session", available_actions=[4], frame=[[[1]]],
                     levels_completed=0, state="NOT_FINISHED")
        response = dict(prior, frame=[[[9]], [[5]], [[10]]])
        context = digest([0, [1, 1], sha256(bytes([1])).hexdigest(), [4]])
        operand = ["pixel", 0, 0, 1, 10]
        trials, checks, refs = [], [], []
        for index, (phase, expected) in enumerate(forecasts):
            window = "final" if phase == -1 else "indexed"
            key = f"trial-{index}"
            binding = dict(definition_version=key, before_ref="before", context=context, window=window, phase=phase)
            ref = digest(dict(binding, obligation=[key, operand, expected], binding=[key, operand], action=action))
            refs.append(ref)
            query = dict(binding, semantic_digest=key, query_ref=ref, operand=operand,
                         independent=True, expected=expected)
            claim = dict(kind="support_transform", known=1, query_color=10, cells=[[0, 0, 1, expected]],
                         frame_index=phase)
            trials.append(dict(key=key, version=key, reads=["before"], expected=claim, signature=key,
                               query_refs=[query]))
            if phase >= len(response["frame"]):
                reading = dict(query, observable=False, event="after", applicability="unknown",
                               independent=False, raw_value=None, raw_effect=None, observation_reason="missing_phase",
                               agreement="unresolved", status="unresolved", joint_status="unresolved")
            else:
                raw = response["frame"][phase][0][0]
                reading = dict(query, observable=True, event="after", applicability="applicable",
                               raw_value=raw, raw_effect=raw == expected,
                               agreement="established" if raw == expected else "refuted")
            if mutate:
                reading.update(mutate)
            checks.append(dict(key=key, version=key, queries=[reading]))
        reason = "test_endpoint_transform"
        subject = [reason, [4, -1, -1], [trial["key"] for trial in trials]]
        contract = dict(question="q", source="endpoint", before_ref="before", action=action,
                        queries=refs, reason=reason, subject=subject)
        decision = dict(action=action, before_ref="before", question_contracts=[contract],
                        public_relation_task=dict(transitions=trials))
        answer = dict(contract, attempted=True, event="after", status=result[0], reason=result[1])
        check = dict(event_ref="after", question_settlement=dict(questions=[answer]),
                     public_relation_feedback=dict(feedback=dict(transition_checks=checks)))
        prediction = {"predicted_values": {"endpoint-" + t["key"]: t["expected"] for t in trials}}
        windows = checked_endpoint_windows(decision, check, prediction, event, prior, response, {"before"},
                                           support_questions=True)
        self.assertEqual(checked_question_outcomes(decision, check, event, prior, response, windows, ()),
                         {"q": result})

    def test_contrasting_frames_cannot_resolve_identical_predictions(self):
        for phases in ((0, 2), (1, -1)):
            with self.subTest(phases=phases):
                forecasts = [(phase, 10) for phase in phases]
                self.verify(forecasts, ("pending", "requires_further_evidence"))
                with self.assertRaisesRegex(ValueError, "contradicts its own public observations"):
                    self.verify(forecasts, ("resolved", "distinguished_predictions"))

    def test_missing_frame_requires_explicit_unresolved_evidence(self):
        pending = ("pending", "requires_further_evidence")
        resolved = ("resolved", "distinguished_predictions")
        self.verify([(0, 9), (3, 10)], pending)
        self.verify([(3, 9), (3, 10)], pending)
        self.verify([(0, 9), (0, 10), (3, 10)], resolved)
        with self.assertRaisesRegex(ValueError, "contradicts its own public observations"):
            self.verify([(3, 9), (3, 10)], resolved)
        for field, value in (("observable", True), ("independent", True), ("raw_effect", False), ("raw_value", 10),
                             ("applicability", "applicable"), ("observation_reason", "observed"),
                             ("status", "established"), ("joint_status", "resolved"), ("agreement", "refuted")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.verify([(3, 10)], pending, mutate={field: value})
        with self.assertRaisesRegex(ValueError, "reported missing"):
            self.verify([(2, 10)], pending, mutate=dict(observation_reason="missing_phase"))

    def test_opposing_forecasts_for_one_frame_do_resolve(self):
        forecasts = [(0, 9), (0, 10)]
        self.verify(forecasts, ("resolved", "distinguished_predictions"))
        with self.assertRaisesRegex(ValueError, "contradicts its own public observations"):
            self.verify(forecasts, ("pending", "requires_further_evidence"))


class JointEndpointOutcomes(unittest.TestCase):
    def setUp(self):
        from scripts.v21_question_readings import established_joint_ports

        first = dict(kind="support_transform", source_color=5, query_color=9, unbound=False,
                     cells=[[0, 0, 1, 9]], missing=[], known=1, total=1)
        other = dict(first, cells=[[1, 0, 0, 9]])
        claim = dict(kind="joint_support", claims=[first, first.copy(), other],
                     pending=[], conflicts=[], conflict=False, overlap=[[0, 0]],
                     write_set=[[0, 0], [1, 0]], known=2, total=2)
        self.shared = dict(operand=["part", 1, ["pixel", 0, 0, 1, 9]], expected=9,
                           query_ref="shared", aliases=[1, 2], independent=False, phase=-1, window="final")
        private = dict(self.shared, operand=["part", 3, ["pixel", 1, 0, 0, 9]],
                       query_ref="other", aliases=[3], independent=True)
        self.trial = dict(expected=claim, query_refs=[self.shared, private])
        self.readings = {q["query_ref"]: dict(q, observable=True, agreement="established",
                                              joint_status="established", raw_value=color, raw_effect=True,
                                              applicability="applicable")
                         for q, color in ((self.shared, 9), (private, 4))}
        self.run_check = lambda: established_joint_ports(self.trial, self.readings, [[5, 5]], [[9, 4]])

    def test_alias_conjunction_preserves_physical_vote_and_dependence(self):
        self.assertEqual(self.run_check(), {"shared", "other"})
        self.assertIs(self.shared["independent"], False)
        self.assertIs(self.readings["shared"]["independent"], False)

    def test_shared_vote_cannot_be_split_or_transfer_across_frames(self):
        for target, key, value in (
            (self.shared, "aliases", [2]), (self.shared, "independent", True),
            (self.shared, "phase", 0), (self.readings["shared"], "aliases", [1]),
            (self.trial["expected"], "overlap", []), (self.trial["expected"], "pending", [1]),
            (self.trial, "query_refs", [self.shared, self.shared]),
            (self.readings["other"], "joint_status", "unresolved"),
            (self.readings["other"], "raw_value", 8),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                old, target[key] = target[key], value
                try:
                    self.run_check()
                finally:
                    target[key] = old

    def test_one_unknown_or_refuted_part_invalidates_entire_joint_vote(self):
        self.trial["expected"]["claims"][2]["cells"][0][2] = 1
        with self.assertRaisesRegex(ValueError, "required pixel"):
            self.run_check()
        self.trial["expected"]["claims"][2]["cells"][0][2] = 0
        self.trial["query_refs"].pop()
        with self.assertRaisesRegex(ValueError, "omitted"):
            self.run_check()
