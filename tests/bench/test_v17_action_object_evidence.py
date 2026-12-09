import copy
import unittest

from scripts.v14_public_validation import (
    action_object_observation, checked_action_object_unit, semantic_digest,
)


class ActionObjectEvidenceTest(unittest.TestCase):
    def packet(self, sequence, action, frames):
        event = dict(event_id=f"event-{sequence}", before_ref=f"event-{sequence-1}", sequence=sequence,
                     command_ref=f"command-{sequence}", action={"id": action}, response_blob=f"blob-{sequence}")
        response = dict(game_id="synthetic", guid="session", frame=frames, state="NOT_FINISHED",
                        levels_completed=0, win_levels=2, available_actions=[1, 2], full_reset=False)
        return event, response

    def test_immutable_observation_and_prospectively_separated_revisions(self):
        initial = [[0, 0], [0, 0]]
        changed = [[0, 0], [3, 0]]
        reset = self.packet(1, 0, [initial])
        first, before = self.packet(2, 1, [changed, initial])
        second, response = self.packet(3, 2, [changed, initial])

        observation = action_object_observation(first, reset, before, "decision-2")
        self.assertEqual([p["adjacent"]["changed"] for p in observation["phases"]], [1, 1])
        self.assertEqual([p["from_before"]["changed"] for p in observation["phases"]], [1, 0])
        first_check = {"action_object_unit": dict(observation, contract_version=1, revisions=[])}
        units = {}
        self.assertEqual(checked_action_object_unit(first_check, {}, reset, first, before, "decision-2", {}, units),
                         {"observations": 1})

        next_observation = action_object_observation(second, (first, before), response, "decision-3")
        check = {"action_object_unit": dict(next_observation, contract_version=1, revisions=[])}
        outcome = ("resolved", "phase_predictions_distinguished")
        source, trigger, question, scope = first["event_id"], second["event_id"], "phase-question", "scope"
        resolved = dict(values=["03", "00"],
                        verdicts=[{"kind": "scene_invariant", "version": "scene", "result": "supported"},
                                  {"kind": "current_command", "version": "command", "result": "refuted"}])
        decision = {"question_contracts": [dict(question=question, public_query={
            "kind": "phase_response_contrast", "scope": scope, "sources": [{"event": source}],
        })]}
        check["question_settlement"] = {"questions": [dict(question=question, observed=resolved)]}

        for target, original in [(first, observation), (second, next_observation)]:
            ref = target["event_id"]
            evidence = dict(kind="phase_response_distinction", source=ref, work=semantic_digest([trigger, question, scope, ref]),
                            scope=scope, question=question, reference_events=[source], observed_values=resolved["values"],
                            verdicts=resolved["verdicts"], dependencies=[question, "scene", "command", source])
            body = dict(unit=original["initial"]["unit"], previous=original["initial"]["version"], source=ref,
                        issued_at=trigger, issued_sequence=3, pre_action_cutoff=target["sequence"]-1,
                        source_reads=sorted([target["before_ref"], ref]), evidence=evidence)
            check["action_object_unit"]["revisions"].append(dict(body, version=semantic_digest(body)))

        self.assertEqual(checked_action_object_unit(check, decision, (first,before), second, response, "decision-3",
                                                   {question: outcome}, copy.deepcopy(units)),
                         {"observations": 1, "phase_response_distinction": 2})
        self.assertEqual(first_check["action_object_unit"]["revisions"], [])
        for corrupt in ("removed_unit", "future_precondition", "removed_historical_version"):
            modified = copy.deepcopy(check)
            if corrupt == "removed_unit":
                del modified["action_object_unit"]
            elif corrupt == "future_precondition":
                modified["action_object_unit"]["revisions"][0]["source_reads"].append(trigger)
            else:
                del modified["action_object_unit"]["revisions"][0]
            with self.assertRaisesRegex(ValueError, "independently rechecked versions"):
                checked_action_object_unit(modified, decision, (first,before), second, response, "decision-3",
                                           {question: outcome}, copy.deepcopy(units))


if __name__ == "__main__":
    unittest.main()
