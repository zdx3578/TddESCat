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
from tests.bench.check_effect_confirmation import audit as audit_action_confirmations, frame_response


def pixel_response(before, after):
    added = sorted(set(after["available_actions"]) - set(before["available_actions"]))
    removed = sorted(set(before["available_actions"]) - set(after["available_actions"]))
    measured=frame_response(before["frame"][-1],after["frame"])
    return dict(
        changed=measured["changed"] is not False or bool(added or removed),
        pattern=measured["pattern"],
        origin=measured["origin"],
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


def repeat_support(outcomes):
    matches, misses = outcomes.count("supported"), outcomes.count("refuted")
    if misses:
        grade = "mixed" if matches else "refuted"
    elif matches:
        grade = "supported_twice" if matches >= 2 else "supported_once"
    else:
        grade = "unresolved" if outcomes else "seed_only"
    return dict(grade=grade, matches=matches, refutations=misses,
                unresolved=len(outcomes) - matches - misses)


def confidence_record(origin, events, patterns, contracts):
    keys = sorted(set().union(*(row.keys() for row in contracts)))
    return dict(origin=origin, repeat_events=list(events), scope="sequential_same_action",
                response=repeat_support(patterns), contracts=[
                    dict(key=key, version=version, **repeat_support([
                        row.get((key, version), "unresolved") for row in contracts
                    ])) for key, version in keys
                ])


def checked_local_contracts(seed_keys, decision, prediction, checks, before, frames):
    frozen = {t["key"]: t for t in (decision.get("public_relation_task") or {}).get("transitions", [])}
    outcomes = {}
    for check in checks:
        key, version = check["key"], check["version"]
        if key not in seed_keys:
            continue
        trial = frozen.get(key)
        claim = prediction["predicted_values"].get("endpoint-" + key)
        if not claim or not claim["known"] or claim["known"] != claim["total"]:
            continue
        require(trial and trial["version"] == version and trial["expected"] == claim,
                f"Local confidence lacks its prospective rule version {key}")
        outcome = "unresolved"
        if check_endpoint_pixels(before, frames, claim, check):
            if check["status"] == "established" and check["query_status"] == "established":
                outcome = "supported"
            elif check["status"] == "refuted" and check["query_status"] == "refuted":
                outcome = "refuted"
        outcomes[key, version] = outcome
    return outcomes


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


def metadata_confirmation(ref, action, decision, trial, pending, processed, core_groups, responses):
    confirmation = decision.get("repeat_confirmation")
    require(confirmation is not None and trial is None and pending is None,
        f"Unexplained missing response study {ref}")
    origin = confirmation["origin"]
    group = core_groups.get(origin)
    source = responses.get(origin)
    require(
        origin in processed and group is not None and source is not None
        and source["changed"] is False and group["changed"][0] is True
        and action == parameter_key(group["action"]) and ref in group["confirmations"],
        f"Missing study is not a confirmed metadata-only experiment {ref}",
    )
    return origin


def controlled_forecast(public, event, decision, processed, withdrawn_pairs):
    controlled = decision.get("controlled_response")
    if controlled is None:
        return None
    prediction = load(public / "predictions" / (event["command_ref"] + ".json"))
    require(
        prediction["action"] == event["action"]
        and prediction["created_before_command"]
        == {"sequence": event["sequence"], "command_id": event["command_ref"]}
        and prediction["predicted_values"]["controlled-response"] == controlled["expected"]
        and set(controlled["reads"]) <= processed
        and set(controlled["reads"]) <= set(prediction["event_reads"])
        and bool(controlled["pairs"])
        and set(controlled["pairs"]) <= set(controlled["reads"])
        and not set(controlled["pairs"]) & withdrawn_pairs,
        f"Controlled forecast differs {event['event_id']}",
    )
    return controlled


def check_conditional_result(controlled, result, actual, ref, counters, withdrawn_pairs):
    conditional = result.get("conditional_result")
    if controlled is None:
        require(conditional is None, f"Controlled feedback lacks a prior forecast {ref}")
        return
    require(
        isinstance(conditional, dict)
        and conditional["pairs"] == controlled["pairs"]
        and conditional["verdict"] == judge(controlled["expected"], actual),
        f"Controlled feedback differs {ref}",
    )
    counters["controlled_response/" + conditional["verdict"]] += 1
    if conditional["verdict"] not in ("same_at_origin", "same_no_change", "unresolved"):
        withdrawn_pairs.update(controlled["pairs"])


def audit(public, *, require_complete=False, reconstruct_confidence=False):
    public = Path(public)
    # Reconstruct the applicable repeat obligations from public wire traffic.
    core = audit_action_confirmations(public, require_complete=require_complete)
    core_groups = {group["origin"]: group for group in core["groups"]}
    previous = pending = None
    processed = set()
    responses, sources = {}, {}
    local_matches = set()
    snapshots = {}
    seed_keys = set()
    events, patterns, contracts = [], [], []
    execution = tomllib.loads((public / "agent.toml").read_text())["execution"]
    frozen = execution.get("frozen_evaluation", False) is True
    policy_file = public / "effect-confirmations/policy.json"
    policy = load(policy_file) if policy_file.is_file() else {}
    confirm_absence = policy.get("confirm_controlled_absence") is True
    dynamic = policy.get("schema_version")==2
    confidence_required = policy.get("repeat_confidence_version") in (1,2)
    compute_confidence = confidence_required or reconstruct_confidence
    resets = 0
    counters = Counter({
        "confirmations_without_response_study": 0,
        "metadata_only_confirmation_groups": 0,
        "unmodeled_changed_confirmations": 0,
        "without_response_comparison": 0,
        "frozen_without_response_study": 0,
        "recorded_confirmations_without_study": 0,
        "legacy_null_confirmations": 0,
    })
    metadata_only_origins = set()
    withdrawn_pairs = set()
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
        require("effect_comparison" in checks, f"Missing comparison feedback field {ref}")
        result = checks["effect_comparison"]
        repeat = decision.get("repeat_confirmation")
        if dynamic and pending and not repeat:
            require(core_groups[pending[0]]["status"] == "interrupted", f"Lost pending comparison {ref}")
            pending = None
        require(
            checks["event_ref"] == ref
            and decision["before_ref"] == previous[0]
            and decision["action"] == checks["action"] == event["action"],
            f"Action mismatch {ref}",
        )
        counters["actions"] += 1
        if result is None:
            require(trial is None and pending is None and decision.get("controlled_response") is None,
                f"Unexplained missing response study {ref}")
            if frozen:
                counters["without_response_comparison"] += 1
                counters["frozen_without_response_study"] += 1
                processed.add(ref)
                previous = ref, obs
                continue
            origin = metadata_confirmation(ref, action, decision, trial, pending,
                processed, core_groups, responses)
            # Only this explicitly authorized core confirmation can lack a
            # response study. Its own later pixel changes do not create seeds.
            actual = pixel_response(before, obs)
            counters["confirmations_without_response_study"] += 1
            counters["without_response_comparison"] += 1
            counters["legacy_null_confirmations"] += 1
            counters["unmodeled_changed_confirmations"] += actual["changed"]
            metadata_only_origins.add(origin)
            counters["metadata_only_confirmation_groups"] = len(metadata_only_origins)
            processed.add(ref)
            previous = ref, obs
            continue
        require(isinstance(result, dict) and bool(result), f"Invalid comparison feedback {ref}")
        if result.get("status") == "isolated_observation":
            actual = pixel_response(before, obs)
            require(action == (7,) and trial is None and repeat is None and pending is None
                    and not decision.get("controlled_response") and not checks.get("repeat_confirmation")
                    and result.get("event") == ref and all(k in result["actual"] and
                    result["actual"][k] == v for k, v in actual.items()),
                    f"Wrong isolated observation {ref}")
            counters["isolated_observations"] = counters.get("isolated_observations", 0) + 1
            processed.add(ref)
            previous = ref, obs
            continue
        if result.get("status") == "confirmation_without_study":
            if dynamic and repeat and repeat.get("mode")=="revisit":
                origin = repeat["origin"]
                require(ref in core_groups[origin].get("revisits",[]) and trial is None and pending is None,
                        f"Invalid followup to an interrupted experiment {ref}")
                counters["comparable_revisits"] += 1
            else:
                origin = metadata_confirmation(ref, action, decision, trial, pending,
                    processed, core_groups, responses)
            actual = pixel_response(before, obs)
            require(result.get("event") == ref and result.get("actual") == actual,
                f"Unmodeled confirmation response differs {ref}")
            controlled = controlled_forecast(public, event, decision, processed, withdrawn_pairs)
            require("conditional_result" in result, f"Missing unmodeled conditional feedback {ref}")
            check_conditional_result(controlled, result, actual, ref, counters, withdrawn_pairs)
            counters["confirmations_without_response_study"] += 1
            counters["without_response_comparison"] += 1
            counters["recorded_confirmations_without_study"] += 1
            counters["unmodeled_changed_confirmations"] += actual["changed"]
            metadata_only_origins.add(origin)
            counters["metadata_only_confirmation_groups"] = len(metadata_only_origins)
            processed.add(ref)
            previous = ref, obs
            continue
        stage = trial["stage"] if trial else "seed"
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
            if confidence_required:
                require(trial.get("source_confidence") == snapshots[trial["seed"]],
                        f"Confidence used before dispatch differs {ref}")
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
                if compute_confidence:
                    local = checked_local_contracts(seed_keys, decision, prediction,
                        relation.get("transition_checks", []), before["frame"][-1], obs["frame"])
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
        controlled = controlled_forecast(public, event, decision, processed, withdrawn_pairs)
        terminal = (
            before["game_id"] != obs["game_id"]
            or before["guid"] != obs["guid"]
            or before["levels_completed"] != obs["levels_completed"]
            or before["state"] != "NOT_FINISHED"
            or obs["state"] != "NOT_FINISHED"
            or obs.get("full_reset") is True
            or any(
                (len(frame), len(frame[0]))
                != (len(before["frame"][-1]), len(before["frame"][-1][0]))
                for frame in obs["frame"]
            )
        )
        if terminal:
            require(
                result["status"] == "scene_boundary", f"Crossed a scene boundary {ref}"
            )
            pending = None
            withdrawn_pairs.clear()
        else:
            actual = pixel_response(before, obs)
            responses[ref] = actual
            sources[ref] = action, before["frame"][-1], before["available_actions"]
            check_conditional_result(controlled, result, actual, ref, counters, withdrawn_pairs)
            verdict = judge(trial["expected"], actual) if trial else "unjudged"
            require(
                result["verdict"] == verdict and result.get("actual", actual) == actual,
                f"Effect mismatch {ref}",
            )
            counters[f"{stage}/{verdict}"] += 1
            if compute_confidence and (stage == "repeat" or actual["changed"] or stage == "one_condition"):
                if stage == "repeat":
                    events.append(ref)
                    patterns.append("supported" if verdict in ("same_at_origin", "same_displaced", "same_no_change")
                                    else "unresolved" if verdict == "unresolved" else "refuted")
                    contracts.append(local)
                else:
                    seed = ref
                    events, patterns, contracts = [], [], []
                    seed_keys = set((checks.get("public_relation_feedback") or {}).get("witnessed_transitions", []))
                snapshot = confidence_record(seed, events, patterns, contracts)
                if confidence_required:
                    require(result.get("confidence") == snapshot, f"Receipt confidence differs {ref}")
                snapshots[seed] = snapshot
                completed_series = pending and core_groups[seed]["status"]=="completed" and core_groups[seed]["confirmations"][-1]==ref
                if (completed_series if dynamic else len(events)==2):
                    twice = {c["key"] for c in snapshot["contracts"] if c["grade"] == "supported_twice"}
                    if confidence_required:
                        local_matches = twice
                    counters["groups_with_version_matched_local_support"] += bool(twice)
                    counters["groups_with_local_counterexample"] += any(c["refutations"] for c in snapshot["contracts"])
                    counters["response_confidence/" + snapshot["response"]["grade"]] += 1
            complete = pending and (core_groups[seed]["status"]=="completed" and
                core_groups[seed]["confirmations"][-1]==ref if dynamic else ordinal==2)
            if complete:
                require(result["status"] == "completed", f"Incomplete series {ref}")
                require(
                    set(result["twice_supported_local"]) == (local_matches if ordinal>=2 else set()),
                    f"Local confirmations differ {ref}",
                )
                counters["complete_series"] += 1
                counters["series_with_twice_supported_local_effect"] += bool(
                    result.get("twice_supported_local")
                )
                pending = None
            elif pending or actual["changed"] or stage == "one_condition":
                if stage == "one_condition" and not actual["changed"]:
                    require(confirm_absence and ref in core_groups,
                        f"Controlled absence lacks a two-repeat policy {ref}")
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
                    pending = (seed, key, ordinal+1) if pending else (ref, action, 1)
            else:
                require(
                    result["status"] == "no_change",
                    f"Unchanged seed started repeats {ref}",
                )
        processed.add(ref)
        previous = ref, obs
    return {
        "action_confirmations": core,
        "counts": dict(counters),
        "open_repeat": pending,
        "through": previous[0] if previous else None,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("--require-complete", action="store_true")
    parser.add_argument("--reconstruct-confidence", action="store_true", help="recompute scoped evidence for older public ledgers")
    args = parser.parse_args()
    print(json.dumps(audit(args.public, require_complete=args.require_complete, reconstruct_confidence=args.reconstruct_confidence), ensure_ascii=False))
