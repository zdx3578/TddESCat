"""Exercise both audits against generated public-ledger files and corruptions.

These are file/algorithm tests, not an HTTP or game benchmark. Every request and
response is serialized and hashed, and the production command-binding checker
is used. Only its unrelated campaign imports are isolated from the test runtime.
"""

import ast
from copy import deepcopy
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import ModuleType
import unittest
from unittest.mock import patch

from tests.bench.public_coverage import parameter_key


def load_auditor():
    root = Path(__file__).resolve().parents[2]
    helper_path = root / "scripts/check_v13_process.py"
    tree = ast.parse(helper_path.read_text())
    names = {"load", "require", "public_response", "check_receipt_command", "check_dispatch_seal", "check_command_binding"}
    functions = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
    assert {node.name for node in functions} == names
    helpers = ModuleType("scripts.check_v13_process")
    helpers.__dict__.update(json=json, sha256=sha256, parameter_key=parameter_key, Path=Path)
    exec(compile(ast.Module(body=functions, type_ignores=[]), str(helper_path), "exec"), helpers.__dict__)
    source = root / "tests/bench/check_effect_comparisons.py"
    spec = importlib.util.spec_from_file_location("comparison_audit_under_test", source)
    subject = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"scripts.check_v13_process": helpers}):
        spec.loader.exec_module(subject)
    return subject


SUBJECT = load_auditor()
ACTION = {"id": 1}


def observation(*, win_levels=1, frames=None):
    return dict(game_id="audit-fixture", guid="public-session", state="NOT_FINISHED",
        levels_completed=0, win_levels=win_levels, available_actions=[1, 2, 6],
        full_reset=False, frame=deepcopy(frames) if frames is not None else [[[0] * 8 for _ in range(8)]])


class Ledger:
    def __init__(self, root):
        self.root = Path(root)
        self.sequence = 0
        self.previous = None
        self.response = None
        for name in ("events", "commands", "blobs", "decisions", "predictions", "checks"):
            (self.root / name).mkdir()
        (self.root / "agent.toml").write_text('[execution]\nmax_public_commands = "unlimited"\n')
        self.append({"id": 0}, observation())

    def write(self, folder, ref, value):
        (self.root / folder / (ref + ".json")).write_text(json.dumps(value))

    def append(self, action, response, *, result=None, repeat=None, trial=None):
        self.sequence += 1
        command_id = f"c{self.sequence:09d}"
        event_id = "e-fixture-" + command_id
        response = deepcopy(response)
        response["action_input"] = {"id": action["id"]}
        if action["id"] == 6:
            response["action_input"]["data"] = {key: action[key] for key in ("x", "y")}
        raw = json.dumps(response).encode()
        response_blob = sha256(raw).hexdigest()
        (self.root / "blobs" / response_blob).write_bytes(raw)
        body = {"game_id": response["game_id"]}
        if action["id"]:
            body["guid"] = response["guid"]
        else:
            body["card_id"] = "fixture-card"
        if action["id"] == 6:
            body.update(x=action["x"], y=action["y"])
        request_body = json.dumps(body)
        request_sha256 = sha256(request_body.encode()).hexdigest()
        route = "RESET" if not action["id"] else f'ACTION{action["id"]}'
        command = dict(command_id=command_id, event_id=event_id, sequence=self.sequence,
            completion="confirmed", kind="action" if action["id"] else "reset",
            path="/api/cmd/" + route, before_ref=self.previous,
            request_body=request_body, request_sha256=request_sha256,
            response_blob=response_blob, expected_game_id=response["game_id"])
        event = dict(event_id=event_id, command_ref=command_id, sequence=self.sequence,
            completion="confirmed", before_ref=self.previous, action=deepcopy(action),
            response_blob=response_blob, request_sha256=request_sha256,
            frame_count=len(response["frame"]),
            frame_shapes=[[len(frame), len(frame[0])] for frame in response["frame"]])
        self.write("commands", command_id, command)
        self.write("events", event_id, event)
        if action["id"]:
            decision = dict(command_id=command_id, before_ref=self.previous, action=deepcopy(action),
                task_arbitration={"choice": {"action": deepcopy(action), "source": "repeat_confirmation" if repeat else "ordinary"}})
            if repeat is not None:
                origin, ordinal = repeat
                decision["repeat_confirmation"] = dict(group=origin, origin=origin,
                    ordinal=ordinal, action=deepcopy(action), before_ref=self.previous,
                    required_repeats=2)
            if trial is not None:
                decision["effect_comparison"] = deepcopy(trial)
                self.write("predictions", command_id, dict(
                    created_before_command=dict(sequence=self.sequence, command_id=command_id),
                    action=deepcopy(action), event_reads=trial["reads"],
                    predicted_values={"repeat-response": trial["expected"]}))
            self.write("decisions", command_id, decision)
            self.write("checks", command_id, dict(event_ref=event_id, action=deepcopy(action),
                effect_comparison=result, public_relation_feedback=None))
        self.previous, self.response = event_id, response
        return event_id, command_id

    def change(self, folder, command_id, edit):
        path = self.root / folder / (command_id + ".json")
        value = json.loads(path.read_text())
        edit(value)
        path.write_text(json.dumps(value))


def metadata_only(ledger):
    source = observation(win_levels=2)
    origin, initial = ledger.append(ACTION, source,
        result=dict(status="no_change", stage="seed", verdict="unjudged"))
    ids = [initial]
    for ordinal in (1, 2):
        after = deepcopy(source)
        after["frame"][0][ordinal][ordinal] = ordinal + 2
        _, command = ledger.append(ACTION, after, result=None, repeat=(origin, ordinal))
        ids.append(command)
        source = after
    return origin, ids


def ordinary_study(ledger, *, interrupt_first_repeat=False):
    before = ledger.response
    source = deepcopy(before)
    source["frame"][0][1][1] = 3
    expected = SUBJECT.pixel_response(before, source)
    reset = ledger.previous
    origin, initial = ledger.append(ACTION, source,
        result=dict(status="pending", verdict="unjudged", actual=expected))
    reads = [reset, origin]
    ids = [initial]
    for ordinal in (1, 2):
        trial = dict(stage="repeat", ordinal=ordinal, seed=origin,
            action=deepcopy(ACTION), source_action=deepcopy(ACTION), reads=reads[:],
            expected=expected, local_candidates=[], baseline={"id": 2}, condition=None)
        after = deepcopy(source)
        after["frame"][0][1][1 + ordinal] = 3
        if interrupt_first_repeat:
            after["frame"] = [source["frame"][0], [[7, 7], [7, 7]], source["frame"][0]]
            result = dict(status="scene_boundary", seed=origin)
        else:
            actual = SUBJECT.pixel_response(source, after)
            result = dict(status="pending" if ordinal == 1 else "completed",
                verdict=SUBJECT.judge(expected, actual), actual=actual, twice_supported_local=[])
        ref, command = ledger.append(ACTION, after, result=result,
            repeat=(origin, ordinal), trial=trial)
        ids.append(command)
        reads.append(ref)
        source = after
        if interrupt_first_repeat:
            break
    return origin, ids


def response_series(ledger, action, outcomes, first_trial=None):
    """Write three requests with separate prospective comparison records."""
    reads = [ledger.previous]
    expected = None
    origin = None
    commands = []
    for ordinal, after in enumerate(outcomes):
        actual = SUBJECT.pixel_response(ledger.response, after)
        trial = first_trial if ordinal == 0 else dict(stage="repeat", ordinal=ordinal,
            seed=origin, action=action, source_action=action, reads=reads[:],
            expected=expected, local_candidates=[], baseline={"id": 2}, condition=None)
        result = dict(status="completed" if ordinal == 2 else "pending", actual=actual,
            verdict=SUBJECT.judge(trial["expected"], actual) if trial else "unjudged",
            twice_supported_local=[])
        ref, command = ledger.append(action, after, result=result, trial=trial,
            repeat=(origin, ordinal) if ordinal else None)
        if ordinal == 0:
            origin, expected = ref, actual
        reads.append(ref)
        commands.append(command)
    return origin, expected, reads, commands


def controlled_absence(ledger):
    normal = observation()
    pulse = deepcopy(normal)
    middle = deepcopy(normal["frame"][0])
    middle[1][1] = 3
    pulse["frame"] = [normal["frame"][0], middle, normal["frame"][0]]
    origin, expected, reads, _ = response_series(ledger, ACTION, [pulse] * 3)
    variant = observation()
    variant["frame"][0][7][7] = 7
    response_series(ledger, {"id": 2}, [variant] * 3)
    policy = ledger.root / "effect-confirmations/policy.json"
    policy.parent.mkdir()
    policy.write_text(json.dumps(dict(required_repeats=2, confirm_controlled_absence=True)))
    trial = dict(stage="one_condition", ordinal=0, seed=origin, action=ACTION,
        source_action=ACTION, reads=reads, expected=expected, local_candidates=[],
        baseline={"id": 2}, condition=dict(point=[7, 7], pigments=[0, 7], pixels=1))
    return response_series(ledger, ACTION, [variant] * 3, trial)


def record_unmodeled_feedback(ledger, origin, commands, *, predict_second=False):
    initial_event = SUBJECT.load(ledger.root / "events" / (origin + ".json"))
    initial = SUBJECT.public_response(ledger.root, initial_event)
    earlier_event = SUBJECT.load(ledger.root / "events" / (initial_event["before_ref"] + ".json"))
    expected = SUBJECT.pixel_response(SUBJECT.public_response(ledger.root, earlier_event), initial)
    for ordinal, command in enumerate(commands[1:], 1):
        record = SUBJECT.load(ledger.root / "commands" / (command + ".json"))
        event = SUBJECT.load(ledger.root / "events" / (record["event_id"] + ".json"))
        before_event = SUBJECT.load(ledger.root / "events" / (event["before_ref"] + ".json"))
        actual = SUBJECT.pixel_response(SUBJECT.public_response(ledger.root, before_event),
            SUBJECT.public_response(ledger.root, event))
        result = dict(status="confirmation_without_study", event=event["event_id"],
            actual=actual, conditional_result=None)
        if ordinal == 1 or predict_second:
            controlled = dict(branch="variant", condition=dict(point=[7, 7]),
                expected=expected, pairs=[origin], reads=[origin], distinct=True)
            ledger.change("decisions", command, lambda row: row.update(controlled_response=controlled))
            ledger.write("predictions", command, dict(action=ACTION, event_reads=[origin],
                created_before_command=dict(sequence=event["sequence"], command_id=command),
                predicted_values={"controlled-response": expected}))
            result["conditional_result"] = dict(pairs=[origin], verdict=SUBJECT.judge(expected, actual))
        ledger.change("checks", command, lambda row: row.update(effect_comparison=result))


class ComparisonAuditBoundary(unittest.TestCase):
    def test_confidence_is_replayed_and_future_support_cannot_enter_dispatch(self):
        with TemporaryDirectory() as directory:
            ledger = Ledger(directory)
            origin, commands = ordinary_study(ledger)
            (ledger.root / "effect-confirmations").mkdir()
            ledger.write("effect-confirmations", "policy", {"repeat_confidence_version": 1})
            events, patterns = [], []
            for n, command in enumerate(commands):
                prior = SUBJECT.confidence_record(origin, events, patterns, [{}] * len(events))
                if n:
                    ledger.change("decisions", command,
                        lambda d: d["effect_comparison"].update(source_confidence=prior))
                    events.append("e-fixture-" + command)
                    patterns.append("supported")
                after = SUBJECT.confidence_record(origin, events, patterns, [{}] * n)
                ledger.change("checks", command, lambda c: c["effect_comparison"].update(confidence=after))
            self.assertEqual(SUBJECT.audit(ledger.root)["counts"]["response_confidence/supported_twice"], 1)
            ledger.change("decisions", commands[1],
                lambda d: d["effect_comparison"]["source_confidence"]["response"].update(matches=2))
            with self.assertRaisesRegex(ValueError, "before dispatch"):
                SUBJECT.audit(ledger.root)


    def test_only_a_bound_version_and_matching_pixels_raise_local_support(self):
        before = [[0, 0, 0, 0], [0, 3, 0, 0], [0, 0, 0, 0]]
        after = deepcopy(before)
        after[1][2] = 3
        claim = dict(kind="edge_displacement", known=1, total=1,
                     source=[1, 1, 1, 1], box=[1, 1, 2, 1], color=3)
        bound = dict(key="edge", version="v1", expected=claim)
        decision = {"public_relation_task": {"transitions": [bound]}}
        prediction = {"predicted_values": {"endpoint-edge": claim}}
        check = dict(key="edge", version="v1", status="established", query_status="established")
        def replay(check, frame):
            return SUBJECT.checked_local_contracts({"edge"}, decision, prediction, [check], before, [frame])
        self.assertEqual(replay(check, after), {("edge","v1"): "supported"})
        with self.assertRaisesRegex(ValueError, "prospective rule version"):
            replay(dict(check, version="v2"), after)
        with self.assertRaisesRegex(ValueError, "pixel evaluation"):
            replay(check, before)
        self.assertEqual(replay(dict(check, status="refuted", query_status="refuted"), before),
                         {("edge","v1"): "refuted"})
        self.assertEqual(replay(dict(check, status="unresolved"), before), {("edge","v1"): "unresolved"})


    def test_frozen_mode_explicitly_disables_response_studies_but_keeps_core_confirmations(self):
        with TemporaryDirectory() as directory:
            ledger = Ledger(directory)
            _, commands = ordinary_study(ledger)
            for command in commands:
                ledger.change("checks", command, lambda row: row.update(effect_comparison=None))
                ledger.change("decisions", command, lambda row: row.pop("effect_comparison", None))
            agent = ledger.root / "agent.toml"
            agent.write_text('[execution]\nmax_public_commands = "unlimited"\nfrozen_evaluation = true\n')
            result = SUBJECT.audit(ledger.root, require_complete=True)
            self.assertEqual(result["counts"]["frozen_without_response_study"], 3)
            self.assertEqual(result["action_confirmations"]["completed_groups"], 1)
            agent.write_text('[execution]\nmax_public_commands = "unlimited"\nfrozen_evaluation = false\n')
            with self.assertRaisesRegex(ValueError, "Unexplained missing response study"):
                SUBJECT.audit(ledger.root)

    def test_controlled_absence_requires_the_declared_policy_and_two_confirmations(self):
        with TemporaryDirectory() as directory:
            ledger = Ledger(directory)
            origin, _, _, commands = controlled_absence(ledger)
            result = SUBJECT.audit(ledger.root, require_complete=True)
            group = next(row for row in result["action_confirmations"]["groups"] if row["origin"] == origin)
            self.assertEqual(group["changed"], [False, False, False])
            self.assertEqual(result["counts"]["repeat/same_no_change"], 2)
            policy = ledger.root / "effect-confirmations/policy.json"
            contents = policy.read_text()
            policy.unlink()
            with self.assertRaises(AssertionError):
                SUBJECT.audit(ledger.root)
            policy.write_text(contents)
            last_command = SUBJECT.load(ledger.root / "commands" / (commands[-1] + ".json"))
            (ledger.root / "events" / (last_command["event_id"] + ".json")).unlink()
            (ledger.root / "commands" / (commands[-1] + ".json")).unlink()
            with self.assertRaisesRegex(AssertionError, "before confirmation completes"):
                SUBJECT.audit(ledger.root, require_complete=True)

    def test_unmodeled_confirmation_still_checks_a_controlled_counterexample(self):
        with TemporaryDirectory() as directory:
            ledger = Ledger(directory)
            origin, commands = metadata_only(ledger)
            record_unmodeled_feedback(ledger, origin, commands)
            result = SUBJECT.audit(ledger.root, require_complete=True)
            self.assertEqual(result["counts"]["recorded_confirmations_without_study"], 2)
            self.assertEqual(result["counts"]["controlled_response/different"], 1)
            self.assertEqual(result["counts"]["legacy_null_confirmations"], 0)

    def test_forged_controlled_forecast_and_missing_feedback_are_rejected(self):
        for mode in ("forecast", "feedback", "actual", "legacy-null"):
            with self.subTest(mode=mode), TemporaryDirectory() as directory:
                ledger = Ledger(directory)
                origin, commands = metadata_only(ledger)
                record_unmodeled_feedback(ledger, origin, commands)
                command = commands[1]
                if mode == "forecast":
                    ledger.change("predictions", command,
                        lambda row: row["predicted_values"]["controlled-response"].update(pattern="forged"))
                elif mode == "feedback":
                    ledger.change("checks", command,
                        lambda row: row["effect_comparison"].pop("conditional_result"))
                elif mode == "actual":
                    ledger.change("checks", command,
                        lambda row: row["effect_comparison"]["actual"].update(pattern="forged"))
                else:
                    ledger.change("checks", command, lambda row: row.update(effect_comparison=None))
                with self.assertRaises(ValueError):
                    SUBJECT.audit(ledger.root)

    def test_counterexample_pair_cannot_be_used_by_the_next_forecast(self):
        with TemporaryDirectory() as directory:
            ledger = Ledger(directory)
            origin, commands = metadata_only(ledger)
            record_unmodeled_feedback(ledger, origin, commands, predict_second=True)
            with self.assertRaisesRegex(ValueError, "Controlled forecast differs"):
                SUBJECT.audit(ledger.root)

    def test_metadata_only_origin_allows_exactly_two_explicit_unmodeled_confirmations(self):
        with TemporaryDirectory() as directory:
            ledger = Ledger(directory)
            metadata_only(ledger)
            result = SUBJECT.audit(ledger.root)
            self.assertEqual(result["action_confirmations"]["completed_groups"], 1)
            self.assertEqual(result["counts"]["confirmations_without_response_study"], 2)
            self.assertEqual(result["counts"]["metadata_only_confirmation_groups"], 1)
            self.assertEqual(result["counts"]["unmodeled_changed_confirmations"], 2)
            self.assertIsNone(result["open_repeat"])

    def test_missing_field_and_null_seed_are_not_silently_skipped(self):
        for mode in ("missing-field", "null-seed", "missing-repeat-decision"):
            with self.subTest(mode=mode), TemporaryDirectory() as directory:
                ledger = Ledger(directory)
                _, ids = metadata_only(ledger)
                if mode == "missing-field":
                    ledger.change("checks", ids[1], lambda row: row.pop("effect_comparison"))
                elif mode == "null-seed":
                    ledger.change("checks", ids[0], lambda row: row.update(effect_comparison=None))
                else:
                    ledger.change("decisions", ids[1], lambda row: row.pop("repeat_confirmation"))
                with self.assertRaises((ValueError, AssertionError)):
                    SUBJECT.audit(ledger.root)

    def test_null_cannot_replace_an_existing_pixel_response_study(self):
        with TemporaryDirectory() as directory:
            ledger = Ledger(directory)
            _, ids = ordinary_study(ledger)
            ledger.change("checks", ids[1], lambda row: row.update(effect_comparison=None))
            ledger.change("decisions", ids[1], lambda row: row.pop("effect_comparison"))
            with self.assertRaisesRegex(ValueError, "Unexplained missing response study"):
                SUBJECT.audit(ledger.root)

    def test_null_after_the_two_confirmations_is_not_a_new_implicit_seed(self):
        with TemporaryDirectory() as directory:
            ledger = Ledger(directory)
            metadata_only(ledger)
            ledger.append(ACTION, deepcopy(ledger.response), result=None)
            with self.assertRaisesRegex(ValueError, "Unexplained missing response study"):
                SUBJECT.audit(ledger.root)

    def test_core_ordinal_failure_is_detected_before_response_study_processing(self):
        with TemporaryDirectory() as directory:
            ledger = Ledger(directory)
            _, ids = metadata_only(ledger)
            ledger.change("decisions", ids[1], lambda row: row["repeat_confirmation"].update(ordinal=2))
            with self.assertRaisesRegex(AssertionError, "wrong confirmation ordinal"):
                SUBJECT.audit(ledger.root)

    def test_ordinary_pixel_study_still_checks_both_signatures(self):
        with TemporaryDirectory() as directory:
            ledger = Ledger(directory)
            _, ids = ordinary_study(ledger)
            result = SUBJECT.audit(ledger.root)
            self.assertEqual(result["counts"]["complete_series"], 1)
            self.assertEqual(result["counts"]["confirmations_without_response_study"], 0)
            ledger.change("checks", ids[2], lambda row: row["effect_comparison"]["actual"].update(pattern="forged"))
            with self.assertRaisesRegex(ValueError, "Effect mismatch"):
                SUBJECT.audit(ledger.root)

    def test_intermediate_domain_change_interrupts_an_existing_study(self):
        with TemporaryDirectory() as directory:
            ledger = Ledger(directory)
            _, ids = ordinary_study(ledger, interrupt_first_repeat=True)
            result = SUBJECT.audit(ledger.root)
            self.assertIsNone(result["open_repeat"])
            self.assertEqual(result["action_confirmations"]["groups"][0]["reason"], "frame_shape_changed")
            ledger.change("checks", ids[1], lambda row: row["effect_comparison"].update(status="pending"))
            with self.assertRaisesRegex(ValueError, "Crossed a scene boundary"):
                SUBJECT.audit(ledger.root)

    def test_transient_domain_change_on_the_seed_cannot_claim_pending(self):
        with TemporaryDirectory() as directory:
            ledger = Ledger(directory)
            before = ledger.response
            after = deepcopy(before)
            after["frame"] = [before["frame"][0], [[9, 9], [9, 9]], before["frame"][0]]
            _, command = ledger.append(ACTION, after, result=dict(status="scene_boundary"))
            result = SUBJECT.audit(ledger.root)
            self.assertIsNone(result["open_repeat"])
            ledger.change("checks", command, lambda row: row["effect_comparison"].update(status="pending"))
            with self.assertRaisesRegex(ValueError, "Crossed a scene boundary"):
                SUBJECT.audit(ledger.root)

    def test_game_identity_change_is_a_response_study_boundary(self):
        with TemporaryDirectory() as directory:
            ledger = Ledger(directory)
            after = observation()
            after["game_id"] = "different-game"
            after["frame"][0][1][1] = 3
            _, command = ledger.append(ACTION, after, result=dict(status="scene_boundary"))
            result = SUBJECT.audit(ledger.root)
            self.assertIsNone(result["open_repeat"])
            self.assertEqual(result["action_confirmations"]["groups"][0]["reason"], "game_changed")
            ledger.change("checks", command, lambda row: row["effect_comparison"].update(status="pending"))
            with self.assertRaisesRegex(ValueError, "Crossed a scene boundary"):
                SUBJECT.audit(ledger.root)


if __name__ == "__main__":
    unittest.main()
