"""Exercise the independent public-receipt auditor without the solver runtime."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.bench.check_effect_confirmation import audit, audit_rows, changed, dispatch_confirmation_window, projected_response


CLICK = {"id": 6, "x": 1, "y": 1}


def observation(color=0, **changes):
    return dict(
        frame=[[[color] * 4 for _ in range(4)]],
        state="NOT_FINISHED", levels_completed=0, win_levels=1,
        available_actions=[1, 6], game_id="fixture", guid="session",
        full_reset=False, **changes,
    )


class Trace:
    def __init__(self):
        self.rows = []
        self.commands = []
        self.add({"id": 0}, observation())

    def add(self, action, response, *, repeat=None):
        sequence = len(self.commands) + 1
        event_id, command_id = f"e{sequence}", f"c{sequence}"
        before_ref = self.rows[-1]["event"]["event_id"] if self.rows else None
        route = "RESET" if action["id"] == 0 else f'ACTION{action["id"]}'
        self.commands.append(dict(
            command_id=command_id, sequence=sequence,
            kind="reset" if action["id"] == 0 else "action",
            completion="confirmed", before_ref=before_ref,
            path="/api/cmd/" + route,
            request_body=json.dumps({key: value for key, value in action.items() if key != "id"}),
        ))
        decision = dict(command_id=command_id, before_ref=before_ref, action=action,
            task_arbitration={"choice": {"action": action, "source": "exploration"}})
        if repeat is not None:
            origin, ordinal = repeat
            decision["repeat_confirmation"] = dict(
                group=origin, origin=origin, ordinal=ordinal, action=action,
                before_ref=before_ref, required_repeats=2,
            )
            decision["task_arbitration"]["choice"]["source"] = "confirmation"
        self.rows.append(dict(
            event=dict(event_id=event_id, command_ref=command_id,
                sequence=sequence, before_ref=before_ref, action=action,
                completion="confirmed"),
            response=response, decision=decision,
        ))
        return event_id

    def audit(self, **kwargs):
        return audit_rows(self.rows, self.commands, **kwargs)


class ConfirmationAudit(unittest.TestCase):
    def test_original_endpoint_window_controls_actual_repeat_comparison(self):
        trace = Trace()
        transient = observation()
        transient["frame"] = [observation(2)["frame"][0], observation(1)["frame"][0]]
        origin = trace.add(CLICK,transient)
        source = trace.rows[-1]["decision"]
        source["public_relation_task"] = dict(intent="test_endpoint_transform",transitions=[
            dict(contrast=True,query_refs=[dict(window="final"),dict(window="recovery")])])
        followup = observation(1)
        followup["frame"] = [observation(1)["frame"][0],observation(2)["frame"][0]]
        trace.add(CLICK,followup,repeat=(origin,1))
        planned = trace.rows[-1]["decision"]["repeat_confirmation"]
        planned.update(mode="sequential",question="reproduce_response")
        self.assertEqual(trace.audit(policy_version=2)["groups"][0]["status"],"pending")
        traced = trace.rows[0]["response"]
        self.assertEqual(dispatch_confirmation_window(source,traced,transient),"final")
        self.assertNotEqual(projected_response(traced,transient,"final"),projected_response(traced,transient,"ordered"))
        no_change = observation(1)
        indexed_hold = observation(1)
        indexed_hold["frame"] = no_change["frame"]*2
        self.assertEqual(projected_response(no_change,indexed_hold,"ordered")["pattern"],sha256(b"").hexdigest())
        self.assertEqual(projected_response(no_change,indexed_hold,"indexed")["pattern"],sha256(b"\0\0").hexdigest())
        changed = dict(no_change,available_actions=[6])
        self.assertEqual(dispatch_confirmation_window({},no_change,changed),"public_result")
        self.assertEqual(projected_response(no_change,changed,"public_result")["lost"],[1])

    def test_confirming_absence_requires_a_dispatched_contrast_and_its_policy(self):
        trace = Trace()
        origin = trace.add(CLICK, observation())
        trace.rows[-1]["decision"]["effect_comparison"] = {"stage": "one_condition"}
        self.assertEqual(trace.audit()["groups"], [])
        for n in (1, 2):
            trace.add(CLICK, observation(), repeat=(origin, n))
        result = trace.audit(confirm_absence=True, require_complete=True)
        self.assertEqual(result["groups"][0]["changed"], [False, False, False])
        self.assertEqual(result["completed_groups"], 1)

    def test_same_coordinates_and_two_unchanged_confirmations(self):
        trace = Trace()
        origin = trace.add(CLICK, observation(1))
        trace.add(CLICK, observation(1), repeat=(origin, 1))
        trace.add(CLICK, observation(1), repeat=(origin, 2))
        result = trace.audit(require_complete=True)
        self.assertEqual(result["completed_groups"], 1)
        self.assertEqual(result["groups"][0]["changed"], [True, False, False])
        self.assertEqual(result["groups"][0]["before_events"], ["e1", "e2", "e3"])

    def test_changes_inside_confirmations_do_not_seed_more_confirmations(self):
        trace = Trace()
        origin = trace.add(CLICK, observation(1))
        trace.add(CLICK, observation(2), repeat=(origin, 1))
        trace.add(CLICK, observation(3), repeat=(origin, 2))
        trace.add({"id": 1}, observation(3))
        self.assertEqual(trace.audit(require_complete=True)["completed_groups"], 1)
        trace.rows[-1]["decision"]["repeat_confirmation"] = dict(
            origin="e4", ordinal=1, action={"id": 1}, before_ref="e4", required_repeats=2,
        )
        with self.assertRaisesRegex(AssertionError, "without an outstanding"):
            trace.audit()

    def test_interleaving_or_rebinding_is_rejected(self):
        for bad_action in ({"id": 1}, {"id": 6, "x": 2, "y": 1}):
            with self.subTest(action=bad_action):
                trace = Trace()
                origin = trace.add(CLICK, observation(1))
                trace.add(bad_action, observation(1), repeat=(origin, 1))
                with self.assertRaisesRegex(AssertionError, "interleaved"):
                    trace.audit()

    def test_wrong_origin_and_stale_before_are_rejected(self):
        for field, value in (("origin", "wrong"), ("before_ref", "e1"), ("required_repeats", 3)):
            with self.subTest(field=field):
                trace = Trace()
                origin = trace.add(CLICK, observation(1))
                trace.add(CLICK, observation(2), repeat=(origin, 1))
                trace.rows[-1]["decision"]["repeat_confirmation"][field] = value
                with self.assertRaises(AssertionError):
                    trace.audit()

    def test_first_unchanged_action_does_not_start_a_group(self):
        trace = Trace()
        trace.add(CLICK, observation())
        trace.add({"id": 1}, observation())
        self.assertEqual(trace.audit(require_complete=True)["groups"], [])

    def test_intermediate_change_with_final_restore_is_visible(self):
        trace = Trace()
        response = observation()
        response["frame"] = [observation()["frame"][0], observation(4)["frame"][0], observation()["frame"][0]]
        self.assertTrue(changed(observation(), response))
        origin = trace.add(CLICK, response)
        trace.add(CLICK, observation(), repeat=(origin, 1))
        trace.add(CLICK, observation(), repeat=(origin, 2))
        self.assertEqual(trace.audit(require_complete=True)["completed_groups"], 1)

    def test_intermediate_shape_change_interrupts_even_if_final_shape_restores(self):
        trace = Trace()
        response = observation()
        response["frame"] = [observation()["frame"][0], [[7, 7], [7, 7]], observation()["frame"][0]]
        trace.add(CLICK, response)
        group = trace.audit(require_complete=True)["groups"][0]
        self.assertEqual(group["reason"], "frame_shape_changed")
        self.assertEqual(group["confirmations"], [])

    def test_off_frame_coordinates_still_use_the_official_64_by_64_protocol(self):
        trace = Trace()
        action = {"id": 6, "x": 63, "y": 63}
        origin = trace.add(action, observation(1))
        trace.add(action, observation(1), repeat=(origin, 1))
        trace.add(action, observation(1), repeat=(origin, 2))
        self.assertEqual(trace.audit(require_complete=True)["completed_groups"], 1)
        for action in ({"id": 6, "x": 64, "y": 1}, {"id": 6, "x": -1, "y": 1},
                {"id": 6, "x": True, "y": 1}, {"id": 6, "x": 1, "y": 64}):
            with self.subTest(action=action):
                bad = Trace()
                bad.add(action, observation(1))
                with self.assertRaisesRegex(AssertionError, "illegal action"):
                    bad.audit()

    def test_several_changed_objects_in_one_receipt_make_only_one_group(self):
        trace = Trace()
        response = observation()
        response["frame"][0][0][0] = 2
        response["frame"][0][3][3] = 3
        origin = trace.add(CLICK, response)
        trace.add(CLICK, deepcopy(response), repeat=(origin, 1))
        trace.add(CLICK, deepcopy(response), repeat=(origin, 2))
        result = trace.audit(require_complete=True)
        self.assertEqual(len(result["groups"]), 1)
        self.assertEqual(result["groups"][0]["origin"], origin)

    def test_missing_pre_action_decision_and_wrong_ordinal_are_rejected(self):
        for position in (1, 2):
            with self.subTest(missing_position=position):
                trace = Trace()
                origin = trace.add(CLICK, observation(1))
                trace.add(CLICK, observation(2), repeat=(origin, 1))
                trace.rows[position]["decision"] = {}
                with self.assertRaisesRegex(AssertionError, "missing pre-action decision"):
                    trace.audit()
        trace = Trace()
        origin = trace.add(CLICK, observation(1))
        trace.add(CLICK, observation(2), repeat=(origin, 2))
        with self.assertRaisesRegex(AssertionError, "wrong confirmation ordinal"):
            trace.audit()

    def test_terminal_level_guid_reset_and_shape_interrupt(self):
        variants = (
            ("terminal", {"state": "WIN"}),
            ("terminal", {"state": "GAME_OVER"}),
            ("level_changed", {"levels_completed": 1}),
            ("guid_changed", {"guid": "new-session"}),
            ("game_changed", {"game_id": "new-game"}),
            ("full_reset", {"full_reset": True}),
            ("frame_shape_changed", {"frame": [[[1, 1], [1, 1]]]}),
            ("action_unavailable", {"available_actions": [1]}),
        )
        for expected, updates in variants:
            with self.subTest(expected=expected, updates=updates):
                trace = Trace()
                response = observation(1)
                response.update(updates)
                trace.add(CLICK, response)
                group = trace.audit(require_complete=True)["groups"][0]
                self.assertEqual(group["reason"], expected)
                self.assertEqual(group["confirmations"], [])

    def test_terminal_during_first_confirmation_stops(self):
        trace = Trace()
        origin = trace.add(CLICK, observation(1))
        response = observation(2)
        response["state"] = "WIN"
        trace.add(CLICK, response, repeat=(origin, 1))
        group = trace.audit(require_complete=True)["groups"][0]
        self.assertEqual(group["reason"], "terminal")
        self.assertEqual(len(group["confirmations"]), 1)

    def test_reset_does_not_continue_old_group(self):
        trace = Trace()
        trace.add(CLICK, observation(1))
        trace.add({"id": 0}, observation())
        trace.add({"id": 1}, observation())
        self.assertEqual(trace.audit(require_complete=True)["groups"][0]["reason"], "reset")

    def test_unknown_outcome_does_not_count_as_confirmation_or_retry(self):
        trace = Trace()
        trace.add(CLICK, observation(1))
        unknown = deepcopy(trace.commands[-1])
        unknown.update(command_id="c3", sequence=3, before_ref="e2", completion="outcome_unknown")
        trace.commands.append(unknown)
        result = trace.audit()
        self.assertEqual(result["unfinished_groups"], 1)
        self.assertEqual(result["groups"][0]["confirmations"], [])
        with self.assertRaisesRegex(AssertionError, "before confirmation completes"):
            trace.audit(require_complete=True)
        retry = deepcopy(unknown)
        retry.update(command_id="c4", sequence=4, completion="sent")
        trace.commands.append(retry)
        with self.assertRaisesRegex(AssertionError, "resubmitted"):
            trace.audit()

    def test_unfinished_prefix_is_not_a_completed_confirmation(self):
        trace = Trace()
        trace.add(CLICK, observation(1))
        self.assertEqual(trace.audit()["completed_groups"], 0)
        with self.assertRaisesRegex(AssertionError, "before confirmation completes"):
            trace.audit(require_complete=True)

    def test_disk_audit_checks_real_blob_hash_and_request_coordinates(self):
        trace = Trace()
        origin = trace.add(CLICK, observation(1))
        trace.add(CLICK, observation(1), repeat=(origin, 1))
        trace.add(CLICK, observation(1), repeat=(origin, 2))
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("events", "commands", "blobs", "decisions"):
                (root / name).mkdir()
            for row, command in zip(trace.rows, trace.commands, strict=True):
                event = row["event"]
                raw = json.dumps(row["response"]).encode()
                event["response_blob"] = sha256(raw).hexdigest()
                (root / "blobs" / event["response_blob"]).write_bytes(raw)
                (root / "events" / (event["event_id"] + ".json")).write_text(json.dumps(event))
                (root / "commands" / (command["command_id"] + ".json")).write_text(json.dumps(command))
                (root / "decisions" / (command["command_id"] + ".json")).write_text(json.dumps(row["decision"]))
            self.assertEqual(audit(root, require_complete=True)["completed_groups"], 1)
            trace.commands[2]["request_body"] = json.dumps({"x": 0, "y": 1})
            (root / "commands/c3.json").write_text(json.dumps(trace.commands[2]))
            with self.assertRaisesRegex(AssertionError, "request/event"):
                audit(root)


if __name__ == "__main__":
    unittest.main()

