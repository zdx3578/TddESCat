"""Replay confirmed public commands and independently check change-triggered experiments."""

import argparse
from collections import Counter
from hashlib import sha256
import json
import tomllib
from pathlib import Path

from scripts.check_v13_process import (
    check_command_binding,
    load,
    public_response,
    require,
)
from tests.bench.public_coverage import parameter_key
from tests.bench.replay_competing_pointer import components, translated
from tests.bench.replay_endpoint_predictions import check_endpoint_pixels


def pixel_response(before, after):
    previous = before["frame"][-1]
    added = sorted(set(after["available_actions"]) - set(before["available_actions"]))
    removed = sorted(set(before["available_actions"]) - set(after["available_actions"]))
    stream = bytearray()
    origin = None
    for frame in after["frame"]:
        if (len(frame), len(frame[0])) != (len(previous), len(previous[0])):
            return dict(
                changed=True, pattern=None, origin=None, gained=added, lost=removed
            )
        phase = bytearray()
        for x in range(len(frame[0])):
            for y in range(len(frame)):
                left, right = previous[y][x], frame[y][x]
                if left == right:
                    continue
                if origin is None:
                    origin = [x, y]
                phase.extend((x - origin[0] + 64, y - origin[1] + 64, left, right))
        if phase:
            stream.append(0)
            stream.extend(phase)
        previous = frame
    return dict(
        changed=bool(stream or added or removed),
        pattern=sha256(stream).hexdigest(),
        origin=origin or [0, 0],
        gained=added,
        lost=removed,
    )


def judge(expected, actual):
    if not actual["changed"]:
        return "no_change" if expected["changed"] else "same_no_change"
    if None in (actual["pattern"], expected["pattern"]):
        return "unresolved"
    if any(expected[k] != actual[k] for k in ("pattern", "gained", "lost")):
        return "different"
    if "rebound_origin" in expected:
        if expected["rebound_origin"] == actual["origin"]:
            return "matches_rebound"
        return (
            "same_fixed_response"
            if expected["origin"] == actual["origin"]
            else "other_displacement"
        )
    return (
        "same_at_origin" if expected["origin"] == actual["origin"] else "same_displaced"
    )


def verify_operand(trial, source, before):
    prior_action, origin_frame, available = source
    frame = before["frame"][-1]
    stage = trial["stage"]
    key = parameter_key(trial["action"])
    require(
        parameter_key(trial["source_action"]) == prior_action, "Wrong source binding"
    )
    if stage == "repeat":
        require(key == prior_action, "Repeat changed action or coordinates")
        return
    require(
        set(available) == set(before["available_actions"]),
        "Action domain changed in controlled probe",
    )
    if stage == "one_condition":
        require(
            key == prior_action
            and len(frame) == len(origin_frame)
            and len(frame[0]) == len(origin_frame[0]),
            "Condition probe changed binding or domain",
        )
        changed = {
            (x, y)
            for y, row in enumerate(frame)
            for x, v in enumerate(row)
            if v != origin_frame[y][x]
        }
        condition = trial["condition"]
        point = tuple(condition["point"])
        require(
            point in changed and len(changed) == condition["pixels"],
            "Wrong size of external change",
        )
        require(
            all(
                [origin_frame[y][x], frame[y][x]] == condition["pigments"]
                for x, y in changed
            ),
            "External change has multiple pigment pairs",
        )
        if len(changed) > 1:
            require(
                all(
                    any(cells == changed for _, cells in components(f))
                    for f in (frame, origin_frame)
                ),
                "Multiple changed regions",
            )
        if key[0] == 6:
            bound = [
                next((c for c in components(f) if key[1:] in c[1]), None)
                for f in (origin_frame, frame)
            ]
            require(
                bound[0] is not None and bound[0] == bound[1], "Clicked role changed"
            )
    elif stage == "other_binding":
        require(
            key[0] == prior_action[0] == 6
            and key != prior_action
            and frame == origin_frame,
            "Transfer changed both scene and binding",
        )
        groups = components(frame)
        color, cells = next(g for g in groups if prior_action[1:] in g[1])
        delta = key[1] - prior_action[1], key[2] - prior_action[2]
        require(
            (color, translated(cells, delta)) in groups,
            "Transfer used a different relative click or appearance",
        )
    else:
        raise ValueError(f"Unknown comparison stage {stage}")


def audit(public):
    previous = pending = None
    processed = set()
    responses, sources = {}, {}
    local_matches = set()
    execution = tomllib.loads((public / "agent.toml").read_text())["execution"]
    frozen = execution.get("frozen_evaluation", False)
    resets = 0
    counters = Counter()
    for path in sorted(
        (public / "events").glob("*.json"), key=lambda p: int(p.stem.rsplit("-c", 1)[1])
    ):
        event = load(path)
        ref = event["event_id"]
        action = parameter_key(event["action"])
        obs = public_response(public, event)
        check_command_binding(public, event, obs["game_id"])
        require(
            event["before_ref"] == (previous[0] if previous else None),
            f"Broken history {ref}",
        )
        if action == (0,):
            resets += 1
            require(pending is None, f"Unexpected RESET during repeats {ref}")
            processed.add(ref)
            previous = ref, obs
            continue
        name = event["command_ref"] + ".json"
        before = previous[1]
        decision = load(public / "decisions" / name)
        checks = load(public / "checks" / name)
        trial = decision.get("effect_comparison")
        result = checks["effect_comparison"]
        require(
            checks["event_ref"] == ref
            and decision["before_ref"] == previous[0]
            and decision["action"] == checks["action"] == event["action"],
            f"Action mismatch {ref}",
        )
        stage = trial["stage"] if trial else "seed"
        counters["actions"] += 1
        if result is None:
            require(pending is None and trial is None and
                    (frozen or decision.get("repeat_confirmation") is not None),
                    f"Missing response comparison {ref}")
            counters["without_response_comparison"] += 1
            processed.add(ref)
            previous = ref, obs
            continue
        counters[stage] += 1
        require(
            (stage == "repeat") == (pending is not None),
            f"Unexpected/missing repeat {ref}",
        )
        if pending is not None:
            seed, key, ordinal = pending
            require(
                (trial["seed"], action, trial["ordinal"]) == (seed, key, ordinal),
                f"Wrong repeat {ref}",
            )
        if trial:
            verify_operand(trial, sources[trial["seed"]], before)
            require(
                trial["seed"] in processed and set(trial["reads"]) <= processed,
                f"Future read {ref}",
            )
            prediction = load(public / "predictions" / name)
            require(
                prediction["created_before_command"]
                == {"sequence": event["sequence"], "command_id": event["command_ref"]}
                and prediction["action"] == event["action"]
                and set(trial["reads"]) <= set(prediction["event_reads"])
                and prediction["predicted_values"]["repeat-response"]
                == trial["expected"],
                f"Unbound forecast {ref}",
            )
            if stage == "repeat":
                relation = (checks.get("public_relation_feedback") or {}).get(
                    "feedback"
                ) or {}
                supported = set()
                for test in relation.get("transition_checks", []):
                    if (
                        test["key"] not in trial["local_candidates"]
                        or test["status"] != "established"
                    ):
                        continue
                    claim = prediction["predicted_values"].get(
                        "endpoint-" + test["key"]
                    )
                    if (
                        claim
                        and claim["known"] == claim["total"]
                        and check_endpoint_pixels(
                            before["frame"][-1], obs["frame"], claim, test
                        )
                    ):
                        supported.add(test["key"])
                local_matches = supported if ordinal == 1 else local_matches & supported
            source = responses[trial["seed"]]
            require(
                all(source[k] == trial["expected"][k] for k in source),
                f"Source response differs {ref}",
            )
            counters["changed_arbitration"] += trial["baseline"] != trial["action"]
        terminal = (
            before["game_id"] != obs["game_id"]
            or before["guid"] != obs["guid"]
            or any((len(frame), len(frame[0])) != (len(before["frame"][-1]), len(before["frame"][-1][0]))
                   for frame in obs["frame"])
            or before["levels_completed"] != obs["levels_completed"]
            or before["state"] != "NOT_FINISHED"
            or obs["state"] != "NOT_FINISHED"
            or obs.get("full_reset") is True
        )
        if terminal:
            require(
                result["status"] == "scene_boundary", f"Crossed a scene boundary {ref}"
            )
            pending = None
        else:
            actual = pixel_response(before, obs)
            responses[ref] = actual
            sources[ref] = action, before["frame"][-1], before["available_actions"]
            if controlled := decision.get("controlled_response"):
                prediction = load(public / "predictions" / name)
                require(
                    prediction["action"] == event["action"]
                    and prediction["created_before_command"]
                    == {
                        "sequence": event["sequence"],
                        "command_id": event["command_ref"],
                    }
                    and prediction["predicted_values"]["controlled-response"]
                    == controlled["expected"]
                    and set(controlled["reads"]) <= processed
                    and set(controlled["reads"]) <= set(prediction["event_reads"]),
                    f"Controlled forecast differs {ref}",
                )
                check = result["conditional_result"]
                require(
                    check["pairs"] == controlled["pairs"]
                    and check["verdict"] == judge(controlled["expected"], actual),
                    f"Controlled feedback differs {ref}",
                )
                counters["controlled_response/" + check["verdict"]] += 1
            verdict = judge(trial["expected"], actual) if trial else "unjudged"
            require(
                result["verdict"] == verdict and result.get("actual", actual) == actual,
                f"Effect mismatch {ref}",
            )
            counters[f"{stage}/{verdict}"] += 1
            if pending and ordinal == 2:
                require(result["status"] == "completed", f"Incomplete series {ref}")
                require(
                    set(result["twice_supported_local"]) == local_matches,
                    f"Local confirmations differ {ref}",
                )
                counters["complete_series"] += 1
                counters["series_with_twice_supported_local_effect"] += bool(
                    result.get("twice_supported_local")
                )
                pending = None
            elif pending or actual["changed"] or stage == "one_condition":
                if result["status"] == "budget_exhausted":
                    require(
                        counters["actions"] == execution.get("max_ordinary_actions")
                        or counters["actions"] + resets
                        == execution["max_public_commands"],
                        f"Premature cutoff {ref}",
                    )
                    counters["budget_truncations"] += 1
                    pending = None
                elif action[0] not in obs["available_actions"]:
                    require(
                        result["status"] == "action_unavailable",
                        f"Unavailable repeat {ref}",
                    )
                    pending = None
                else:
                    require(
                        result["status"] == "pending",
                        f"Changed effect was discarded {ref}",
                    )
                    pending = (seed, key, 2) if pending else (ref, action, 1)
            else:
                require(
                    result["status"] == "no_change",
                    f"Unchanged seed started repeats {ref}",
                )
        processed.add(ref)
        previous = ref, obs
    return {
        "counts": dict(counters),
        "open_repeat": pending,
        "through": previous[0] if previous else None,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    print(json.dumps(audit(parser.parse_args().public), ensure_ascii=False))
