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


def frame_response(before, frames, *, indexed=False):
    stream = bytearray()
    origin = None
    previous = before
    for frame in frames:
        if len(frame) != len(previous) or any(len(row) != len(prior) for row, prior in zip(frame, previous)):
            return dict(changed=None, pattern=None, origin=None)
        phase = bytearray()
        for x in range(len(frame[0])):
            for y in range(len(frame)):
                left, right = previous[y][x], frame[y][x]
                if left == right:
                    continue
                if origin is None:
                    origin = [x,y]
                phase.extend((x-origin[0]+64,y-origin[1]+64,left,right))
        if phase or indexed:
            stream.append(0)
            stream.extend(phase)
        previous = frame
    return dict(changed=origin is not None,pattern=sha256(stream).hexdigest(),origin=origin or [0,0])


def aligned_response(before, after):
    return (before["state"]=="NOT_FINISHED" and not after.get("full_reset") and
            all(before[k]==after[k] for k in ("game_id","guid","levels_completed")))


def projected_response(before, after, window):
    if window=="public_result":
        return dict(advanced=after["levels_completed"]>before["levels_completed"],state=after["state"],
                    gained=sorted(set(after["available_actions"])-set(before["available_actions"])),
                    lost=sorted(set(before["available_actions"])-set(after["available_actions"])),
                    win_levels=after["win_levels"])
    if window not in ("final","ordered","indexed"):
        raise ValueError("Unknown public repeat projection")
    if not aligned_response(before,after):
        return dict(changed=None,pattern=None,origin=None)
    frames=after["frame"][-1:] if window=="final" else after["frame"]
    return frame_response(before["frame"][-1],frames,indexed=window=="indexed")


def dispatch_confirmation_window(decision, before, after):
    task=decision.get("public_relation_task") or {}
    read_windows = set()
    if task.get("intent")=="test_endpoint_transform":
        read_windows = {q.get("window","final") for trial in task.get("transitions",()) if trial.get("contrast")
                        for q in trial.get("query_refs",()) if q.get("window")!="recovery"}
    window=next(iter(read_windows)) if len(read_windows)==1 else "ordered"
    source=before["frame"][-1]
    changed_frame=aligned_response(before,after) and any(frame!=source and len(frame)==len(source) and
        all(len(a)==len(b) for a,b in zip(frame,source)) for frame in after["frame"])
    if window=="ordered" and not changed_frame and (any(before[k]!=after[k] for k in ("state","levels_completed","win_levels"))
            or set(before["available_actions"])!=set(after["available_actions"])):
        return "public_result"
    return window


def independent_observation(before, after, window):
    origin = before["frame"][-1]
    source = (json.dumps(origin), before["state"], before["levels_completed"], tuple(sorted(before["available_actions"])))
    projection=projected_response(before,after,window)
    return source, projection if window=="public_result" else projection["pattern"]


def next_question(observations):
    if len(observations) == 1:
        return "reproduce_response"
    source, response = observations[-1]
    if response is None:
        return "observe_readable_response"
    prior = [r for r in observations[:-1] if r[1] is not None]
    if any(seen == source for seen,_ in prior):
        return None
    if observations[0][1] is None:
        return "observe_readable_response"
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
        if policy_version == 2 and pending is not None and not selected:
            offers = decision.get("task_arbitration", {}).get("candidates", [])
            repeat = [p for p in offers if p["source"] == "repeat_confirmation" and p["action"] == pending["action"]]
            assert repeat and action != pending["action"], "lost or ignored ready confirmation"
            pending["status"] = "interrupted"
            pending["reason"] = "intervening_public_event"
            pending = None
        if policy_version == 2 and selected and selected.get("mode") == "revisit":
            group = next(g for g in groups if g["origin"] == selected["origin"])
            observation = independent_observation(before, after, group["window"])
            assert selected["action"] == action == group["action"] and selected["before_ref"] == before_ref
            assert observation[0] == group["observations"][0][0], "non-comparable revisit"
            assert selected["ordinal"] == 1 + len(group.setdefault("revisits", []))
            group["revisits"].append(event_id)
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
                pending["observations"].append(independent_observation(before, after, pending["window"]))
            pending["confirmations"].append(event_id)
            pending["changed"].append(visible_change)
            pending["before_events"].append(before_ref)
            # Even an unchanged first confirmation consumes exactly one receipt.
            if (len(pending["confirmations"]) == 2 if policy_version == 1 else
                    next_question(pending["observations"]) is None):
                pending["status"] = "completed"
                pending = None
            elif stop is not None or not legal(action, after):
                pending["status"] = "interrupted"
                pending["reason"] = stop or "action_unavailable"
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
                    window=dispatch_confirmation_window(decision,before,after)
                    group.update(window=window,observations=[independent_observation(before,after,window)])
                groups.append(group)
                if stop is not None or not legal(action, after):
                    group["status"] = "interrupted"
                    group["reason"] = stop or "action_unavailable"
                else:
                    pending = group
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
        group.pop("observations", None)
        group.pop("window", None)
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
        rows.append({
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

