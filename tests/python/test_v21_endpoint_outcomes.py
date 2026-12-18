"""Check endpoint questions against the declared frame of each public reading."""

import unittest
from hashlib import sha256

from scripts.v14_public_validation import checked_question_outcomes
from tests.bench.v14_numeric_process import checked_endpoint_windows, digest


class EndpointOutcomes(unittest.TestCase):
    def verify(self, forecasts, result):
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
            raw = response["frame"][phase][0][0]
            reading = dict(query, observable=True, event="after", applicability="applicable",
                           raw_value=raw, raw_effect=raw == expected,
                           agreement="established" if raw == expected else "refuted")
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

    def test_opposing_forecasts_for_one_frame_do_resolve(self):
        forecasts = [(0, 9), (0, 10)]
        self.verify(forecasts, ("resolved", "distinguished_predictions"))
        with self.assertRaisesRegex(ValueError, "contradicts its own public observations"):
            self.verify(forecasts, ("pending", "requires_further_evidence"))
