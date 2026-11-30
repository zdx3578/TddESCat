"""Audit versioned repeat obligations from public requests and raw receipts.

The audit is independent of the solver's group counters.  It reconstructs groups
from confirmed events, compares actual requests, and treats an unfinished capture
as pending rather than as a passed confirmation.  The module uses the standard
library so a captured run can be checked without Julia or the game toolkit.
"""

import argparse
import json
from hashlib import sha256
from pathlib import Path


TERMINAL = {"WIN", "GAME_OVER"}


def read(path):
    return json.loads(Path(path).read_bytes())


def changed(before, after):
    """Include transient frames, not just the final image."""
    previous = before["frame"][-1]
    for frame in after["frame"]:
        if frame != previous:
            return True
        previous = frame
    return (
        any(before[key] != after[key] for key in ("state", "levels_completed", "win_levels"))
        or set(before["available_actions"]) != set(after["available_actions"])
    )


def boundary(before, after):
    if after["state"] in TERMINAL:
        return "terminal"
    if before["guid"] != after["guid"]:
        return "guid_changed"
    if before["game_id"] != after["game_id"]:
        return "game_changed"
    if before["levels_completed"] != after["levels_completed"]:
        return "level_changed"
    if after.get("full_reset", False):
        return "full_reset"
    shape = lambda frame: (len(frame), len(frame[0]))
    if any(shape(frame) != shape(before["frame"][-1]) for frame in after["frame"]):
        return "frame_shape_changed"
    return None


def legal(action, observation):
    if action["id"] not in observation["available_actions"]:
        return False
    if action["id"] != 6:
        return True
    return (
        type(action.get("x")) is int
        and type(action.get("y")) is int
        and 0 <= action["y"] < 64
        and 0 <= action["x"] < 64
    )


def request_action(command):
    route = command["path"].rsplit("/", 1)[-1]
    if route == "RESET":
        return {"id": 0}
    if not route.startswith("ACTION"):
        return None
    action = {"id": int(route.removeprefix("ACTION"))}
    if action["id"] == 6:
        body = json.loads(command["request_body"])
        action.update(x=body["x"], y=body["y"])
    return action


def independent_observation(before, after):
    origin = before["frame"][-1]
    source = (json.dumps(origin), before["state"], before["levels_completed"], tuple(sorted(before["available_actions"])))
    phases = []
    old = origin
    gained = tuple(sorted(set(after["available_actions"]) - set(before["available_actions"])))
    lost = tuple(sorted(set(before["available_actions"]) - set(after["available_actions"])))
    for frame in after["frame"]:
        if len(frame) != len(old) or any(len(row) != len(prior) for row, prior in zip(frame, old)):
            return source, (None, gained, lost, after["state"])
        cells = sorted((x,y,a,b) for y,(prior,row) in enumerate(zip(old,frame))
                       for x,(a,b) in enumerate(zip(prior,row)) if a != b)
        if cells:
            phases.append(cells)
        old = frame
    x0, y0 = phases[0][0][:2] if phases else (0, 0)
    encoded = bytearray()
    for phase in phases:
        encoded.append(0)
        for x,y,a,b in phase:
            encoded.extend((x-x0+64, y-y0+64, a, b))
    return source, (sha256(encoded).hexdigest(), gained, lost, after["state"])


def response_key(response):
    return sha256(json.dumps(response, separators=(",", ":")).encode()).hexdigest()


def settle_returns(groups, before, action, event_id, observation, selected, by_event):
    returning = selected if selected and selected.get("mode") == "revisit" else None
    matched = False
    for group in groups:
        if not group.get("return_question") or group["action"] != action:
            continue
        original = by_event[group["before_events"][0]]["response"]
        if (original["guid"], original["game_id"]) != (before["guid"], before["game_id"]):
            continue
        if original["levels_completed"] != before["levels_completed"] or before.get("full_reset"):
            continue
        if group["observations"][0][0] != observation[0]:
            continue
        is_selected = returning is not None and returning["origin"] == group["origin"]
        prior = group.setdefault("revisits", [])
        if is_selected:
            assert returning["group"] == group["origin"] and returning["action"] == action
            assert returning["ordinal"] == len(prior) + 1, "wrong revisit ordinal"
            matched = True
        prior.append(event_id)
        group.setdefault("revisit_observations", []).append(observation)
        history = group.get("history_test")
        if history is None:
            responses = {v for k,v in group["observations"] + group["revisit_observations"] if k == observation[0]}
            group["return_question"] = len(responses) > 1
        elif is_selected and returning.get("forecast"):
            forecast = returning["forecast"]
            values = history["values"]
            assert forecast["definition"] == history["definition"] and values[forecast["cell"]] == forecast["expected"]
            if response_key(observation[1]) == forecast["expected"]:
                history["heldout"].add(forecast["cell"])
                group["return_question"] = history["heldout"] != values.keys()
            else:
                group.pop("history_test")
    assert returning is None or matched, "revisit without an open comparable group"
    return matched


def bind_observed_history(groups, feedback, observations):
    for proof in (feedback or {}).get("confirmation_history", []):
        group = next(g for g in groups if g["origin"] == proof["origin"])
        sources = {group["origin"], *group["confirmations"], *group.get("revisits", [])}
        assert group.get("return_question") and all(s["event"] in sources for s in proof["samples"])
        values = {s["cell"]: response_key(observations[s["event"]][1]) for s in proof["samples"]}
        assert len(values) == len(proof["samples"]) and len(set(values.values())) > 1
        group["history_test"] = {"values": values, "definition": proof["definition"], "heldout": set()}


def next_question(observations):
    if len(observations) == 1:
        return "reproduce_response"
    source, response = observations[-1]
    prior = observations[:-1]
    if any(seen == source for seen,_ in prior):
        return None
    previous = [effect for _,effect in prior]
    if response == previous[0]:
        return None if response in previous[1:] else "test_response_transfer"
    return None if response in previous else "distinguish_history_response"


def audit_rows(rows, commands=(), *, require_complete=False, confirm_absence=False, policy_version=1):
    """Reconstruct confirmation groups from public event/receipt/decision rows."""
    rows = sorted(rows, key=lambda row: row["event"]["sequence"])
    by_event = {row["event"]["event_id"]: row for row in rows}
    if len(by_event) != len(rows):
        raise AssertionError("duplicate public event")
    command_by_id = {command["command_id"]: command for command in commands}
    groups = []
    observations = {}
    pending = None
    last_event = None
    for row in rows:
        event, after = row["event"], row["response"]
        event_id = event["event_id"]
        action = event["action"]
        assert event["completion"] == "confirmed", event_id
        command = command_by_id.get(event["command_ref"])
        if command is not None:
            assert command["completion"] == "confirmed", event_id
            assert request_action(command) == action, "request/event action mismatch"
        if action["id"] == 0:
            if pending is not None:
                pending["status"] = "interrupted"
                pending["reason"] = "reset"
                if policy_version == 2:
                    pending["return_question"] = next_question(pending["observations"])
                pending = None
            last_event = event_id
            continue
        before_ref = event["before_ref"]
        assert before_ref in by_event, "missing action-before receipt"
        assert before_ref == last_event, "non-consecutive public event chain"
        before = by_event[before_ref]["response"]
        assert before["state"] not in TERMINAL, "ordinary action after terminal receipt"
        assert legal(action, before), "illegal action or coordinate dispatched"
        decision = row.get("decision", {})
        assert decision, "missing pre-action decision"
        assert decision.get("command_id") == event["command_ref"], "wrong pre-action command identity"
        assert decision.get("before_ref") == before_ref, "stale pre-action decision"
        assert decision.get("action") == action, "pre-action decision/request mismatch"
        choice = decision.get("task_arbitration", {}).get("choice")
        if choice is not None:
            assert choice["action"] == action, "decision/request action mismatch"
        selected = decision.get("repeat_confirmation")
        stop = boundary(before, after)
        visible_change = changed(before, after)
        observation = independent_observation(before, after) if policy_version == 2 else None
        if policy_version == 2:
            observations[event_id] = observation
        if policy_version == 2 and pending is not None and not selected:
            offers = decision.get("task_arbitration", {}).get("candidates", [])
            repeat = [p for p in offers if p["source"] == "repeat_confirmation" and p["action"] == pending["action"]]
            assert repeat and action != pending["action"], "lost or ignored ready confirmation"
            pending["status"] = "interrupted"
            pending["reason"] = "intervening_public_event"
            pending["return_question"] = next_question(pending["observations"])
            pending = None
        if policy_version == 2 and settle_returns(groups, before, action, event_id, observation, selected, by_event):
            assert selected["before_ref"] == before_ref
            bind_observed_history(groups, row.get("relation_feedback"), observations)
            last_event = event_id
            continue
        if pending is not None:
            # The group may have become inapplicable at its previous receipt.
            assert legal(pending["action"], before), "unclosed illegal confirmation"
            assert action == pending["action"], "interleaved action during confirmation"
            ordinal = len(pending["confirmations"]) + 1
            assert selected is not None, "confirmation missing its recorded obligation"
            assert selected["origin"] == pending["origin"], "recursive group origin"
            assert selected["group"] == pending["origin"], "different confirmation group"
            assert selected["ordinal"] == ordinal, "wrong confirmation ordinal"
            assert selected["action"] == action, "changed confirmation parameters"
            assert selected["before_ref"] == before_ref, "stale confirmation observation"
            if policy_version == 1:
                assert selected["required_repeats"] == 2, "archived fixed policy changed"
            else:
                assert selected["question"] == next_question(pending["observations"]), "unfounded repeat question"
                pending["observations"].append(observation)
            pending["confirmations"].append(event_id)
            pending["changed"].append(visible_change)
            pending["before_events"].append(before_ref)
            # Even an unchanged first confirmation consumes exactly one receipt.
            if (len(pending["confirmations"]) == 2 if policy_version == 1 else
                    next_question(pending["observations"]) is None):
                if policy_version == 2:
                    pending["return_question"] = any(k == observation[0] and v != observation[1]
                                                     for k,v in pending["observations"][:-1])
                pending["status"] = "completed"
                pending = None
            elif stop is not None or not legal(action, after):
                pending["status"] = "interrupted"
                pending["reason"] = stop or "action_unavailable"
                if policy_version == 2:
                    pending["return_question"] = next_question(pending["observations"])
                pending = None
        else:
            assert selected is None, "confirmation without an outstanding group"
            if choice is not None:
                assert choice.get("source") not in ("effect_confirmation", "confirmation", "repeat_confirmation"), "recursive confirmation"
            controlled_contrast = confirm_absence and (decision.get("effect_comparison") or {}).get("stage") == "one_condition"
            if visible_change or controlled_contrast:
                group = {
                    "origin": event_id,
                    "action": action.copy(),
                    "confirmations": [],
                    "before_events": [before_ref],
                    "changed": [visible_change],
                    "status": "pending",
                }
                if policy_version == 2:
                    group["observations"] = [observation]
                groups.append(group)
                if stop is not None or not legal(action, after):
                    group["status"] = "interrupted"
                    group["reason"] = stop or "action_unavailable"
                    if policy_version == 2:
                        group["return_question"] = next_question(group["observations"])
                else:
                    pending = group
        if policy_version == 2:
            bind_observed_history(groups, row.get("relation_feedback"), observations)
        last_event = event_id

    unknown = sorted(
        (command for command in commands if command["completion"] == "outcome_unknown"),
        key=lambda command: command["sequence"],
    )
    for command in unknown:
        later = [
            other
            for other in commands
            if other["sequence"] > command["sequence"]
            and other["kind"] in ("action", "reset")
        ]
        assert all(
            other["completion"] == "explicit_rejection"
            and other.get("reason") == "session_quarantined"
            for other in later
        ), "action resubmitted after unknown outcome"
        if pending is not None and command.get("before_ref") == last_event:
            assert request_action(command) == pending["action"], "wrong unknown confirmation"
            pending["status"] = "outcome_unknown"
            pending["unknown_command"] = command["command_id"]
            pending = None
    if require_complete:
        assert not any(group["status"] in ("pending", "outcome_unknown") for group in groups), "capture ends before confirmation completes"
    for group in groups:
        for key in ("observations", "revisit_observations", "return_question", "history_test"):
            group.pop(key, None)
    return {
        "groups": groups,
        "ordinary_events": sum(row["event"]["action"]["id"] != 0 for row in rows),
        "completed_groups": sum(group["status"] == "completed" for group in groups),
        "unfinished_groups": sum(group["status"] in ("pending", "outcome_unknown") for group in groups),
    }


def audit(public, *, require_complete=False):
    public = Path(public)
    rows = []
    for path in (public / "events").glob("*.json"):
        event = read(path)
        raw = (public / "blobs" / event["response_blob"]).read_bytes()
        assert sha256(raw).hexdigest() == event["response_blob"], "receipt hash mismatch"
        decision_path = public / "decisions" / (event["command_ref"] + ".json")
        checks = public / "checks" / (event["command_ref"] + ".json")
        rows.append({
            "relation_feedback": read(checks).get("public_relation_feedback") if checks.is_file() else None,
            "event": event,
            "response": json.loads(raw),
            "decision": read(decision_path) if decision_path.exists() else {},
        })
    commands = [read(path) for path in (public / "commands").glob("*.json")]
    policy = public / "effect-confirmations/policy.json"
    confirm_absence = policy.is_file() and read(policy).get("confirm_controlled_absence", False)
    version = read(policy).get("schema_version", 1) if policy.is_file() else 1
    if version not in (1, 2):
        raise ValueError("Unknown public confirmation policy")
    return audit_rows(rows, commands, require_complete=require_complete, confirm_absence=confirm_absence,
                      policy_version=version)


# This fixture is private to the environment server.  The production solver only
# receives the official public HTTP responses generated from it.
FIXTURE = '''
import numpy as np
from arcengine import ARCBaseGame, Camera, Level, Sprite

class Fixture(ARCBaseGame):
    def __init__(self, seed=0):
        frame = np.zeros((64, 64), dtype=np.int8)
        frame[10:13, 8:11] = 4
        frame[40:43, 44:47] = 2
        self.count = 0
        super().__init__(GAME, [Level(sprites=[Sprite(frame, name="board")])],
            camera=Camera(width=64, height=64), available_actions=[6], seed=seed)

    def step(self):
        if self.action.id.value == 0:
            self.complete_action()
            return
        self.count += 1
        pixels = self.current_level.get_sprites_by_name("board")[0].pixels
        if self.count == 1 or MODE == "confirmation-always":
            pixels[40:43, 44:47] = 2 + self.count
        if MODE == "confirmation-terminal" or self.count == 4:
            self.next_level()
        self.complete_action()
'''


def capture_fixture(root, runtime, environment_config, run, mode):
    from tests.bench.check_unified_relations import capture, observed_steps

    public = capture(
        root, runtime, environment_config, run, mode, 901,
        fixture=FIXTURE, budget="unlimited", background_search=False,
    )
    # observed_steps verifies the solver's public grounding and actual arbitration.
    list(observed_steps(public))
    result = audit(public, require_complete=True)
    if mode == "confirmation-terminal":
        assert result["ordinary_events"] == 1
        assert result["groups"][0]["reason"] == "terminal"
    else:
        assert result["ordinary_events"] == 4
        first = result["groups"][0]
        assert first["changed"][0] and first["status"] in ("interrupted","completed")
        # Other producers can pre-empt the repeat. Each selected repeat must
        # have the same public command and the independently derived question.
        rows = {row[0]["event_id"]: row for row in observed_steps(public)}
        assert any(p["source"]=="repeat_confirmation" for event,before,after,task,checks in rows.values()
                   for p in read(public/"decisions"/(event["command_ref"]+".json"))["task_arbitration"]["candidates"])
        for ref in first["confirmations"]:
            assert rows[ref][0]["action"]==first["action"]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("--require-complete", action="store_true")
    parser.add_argument("--fixture", choices=("confirmation-once", "confirmation-always", "confirmation-terminal"))
    parser.add_argument("--environment-config", type=Path, default=Path("config/bench_server.toml"))
    args = parser.parse_args()
    if args.fixture is None:
        result = audit(args.public, require_complete=args.require_complete)
    else:
        from tddesc_tools.run import runtime_paths

        root = Path.cwd()
        result = capture_fixture(root, runtime_paths(root), args.environment_config,
            args.public.resolve(), args.fixture)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

