"""Measure confirmed predictive transfer and task use across prefixes of a single public run."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from scripts.check_v13_process import check_command_binding, public_response, require
from tests.bench.public_coverage import parameter_key
from tests.bench.replay_endpoint_predictions import check_endpoint_pixels


def group_name(claim, before, anchors):
    if claim["kind"] == "slot_transfer":
        part = "full" if claim["known"] == claim["total"] else "partial"
        return f"slots_{claim['total']}_{part}"
    require(claim["kind"] == "edge_displacement", "Unknown endpoint contract")
    old, new = claim["source"], claim["box"]
    if old[1] == old[3] == len(before) - 1:
        return "bottom_edge"
    if tuple(old[:2]) in anchors:
        def area(box):
            return (box[2] - box[0] + 1) * (box[3] - box[1] + 1)

        return "anchored_growth" if area(new) > area(old) else "anchored_shrink"
    return "other_edge"


def audit(public, split, limit, anchors):
    seen, keys, pairs = set(), set(), set()
    coordinates = defaultdict(set)
    by_scope = defaultdict(set)
    stable = defaultdict(set)
    groups = defaultdict(set)
    discovered = set()
    edge_changes = defaultdict(set)
    result = {}
    windows = {"early": Counter(), "later": Counter(), "last_equal_window": Counter()}
    previous = None
    n = peak = 0
    for path in sorted(
        (public / "events").glob("*.json"), key=lambda p: int(p.stem.rsplit("-c", 1)[1])
    ):
        event = json.loads(path.read_bytes())
        ref, name = event["event_id"], event["command_ref"] + ".json"
        require(
            event["completion"] == "confirmed"
            and event["before_ref"] == (previous[0] if previous else None),
            f"Broken predecessor at {ref}",
        )
        obs = public_response(public, event)
        check_command_binding(public, event, obs["game_id"])
        action = parameter_key(event["action"])
        require(
            parameter_key(obs["action_input"]) == action
            and len(obs["frame"]) == event["frame_count"],
            f"Action/frame mismatch at {ref}",
        )
        peak = max(peak, obs["levels_completed"])
        if action[0]:
            n += 1
            active = [windows["early" if n <= split else "later"]]
            if n > limit - split:
                active.append(windows["last_equal_window"])

            def count(label, amount=1):
                for w in active:
                    w[label] += amount

            count("ordinary")
            count(f"action/{action[0]}")
            dc = json.loads((public / "decisions" / name).read_bytes())
            ck = json.loads((public / "checks" / name).read_bytes())
            require(
                dc["before_ref"] == event["before_ref"]
                and dc["action"] == ck["action"] == event["action"]
                and ck["event_ref"] == ref,
                f"Unmatched control at {ref}",
            )
            task = dc.get("public_relation_task") or {}
            rel = ck.get("public_relation_feedback") or {}
            outcome = rel.get("public_outcome") or {}
            if outcome.get("result") in ("advancement", "win", "success"):
                count(
                    "outcome/"
                    + outcome["result"]
                    + "/"
                    + str(outcome.get("preparation_status"))
                )
            if task.get("fact_reads"):
                count("actions_with_explicit_fact_reads")
            if ck.get("relation_policy_feedback"):
                count("actions_with_relation_policy_feedback")
            if task.get("intent"):
                count("intent/" + task["intent"])
            trials = {x["key"]: x for x in task.get("transitions", [])}
            fb = rel.get("feedback") or {}
            checks = fb.get("transition_checks", [])
            if checks:
                pr = json.loads((public / "predictions" / name).read_bytes())
                require(
                    pr["created_before_command"]
                    == {
                        "sequence": event["sequence"],
                        "command_id": event["command_ref"],
                    }
                    and pr["action"] == event["action"]
                    and set(pr["event_reads"]) <= seen,
                    f"Prediction provenance differs at {ref}",
                )
            bound = False
            for test in checks:
                k, status = test["key"], test["status"]
                claim = pr["predicted_values"].get("endpoint-" + k)
                if claim is None:
                    continue
                bound = True
                t = trials[k]
                require(
                    t["expected"] == claim
                    and t["version"] == test["version"]
                    and set(t["reads"]) <= seen,
                    f"Contract provenance differs at {ref}",
                )
                g = group_name(claim, previous[1], anchors)
                measured = check_endpoint_pixels(previous[1], obs["frame"], claim, test)
                count("judgments/" + g + "/" + status)
                count("scope/" + t["scope"] + "/" + status)
                if not measured or status != "established":
                    if measured and status == "refuted":
                        stable[k].add("refuted")
                    continue
                stable[k].add("established")
                if k not in keys:
                    count("first_supported_key")
                keys.add(k)
                groups[g].add(k)
                if t["scope"] == "inferred_context":
                    count("condition_supported/" + g)
                if claim["kind"] == "edge_displacement":
                    delta = tuple(
                        y - x
                        for x, y in zip(claim["source"], claim["box"], strict=True)
                    )
                    edge_changes[g].add((claim["color"], delta))
                pair = (k, t["signature"])
                if pair not in pairs:
                    count("first_supported_input_signature")
                pairs.add(pair)
                if action[0] == 6:
                    coords = coordinates[k]
                    if action[1:] not in coords and len(coords) == 1:
                        count("key_first_supported_at_second_click_location")
                    coords.add(action[1:])
                by_scope[t["scope"]].add(k)
            if bound:
                count("actions_with_endpoint_forecasts")
            for row in rel.get("transition_observations", []):
                discovered.add(row["key"])
            if n in (split, limit):
                result[n] = dict(
                    actions=n,
                    peak=peak,
                    event=ref,
                    discovered_keys=len(discovered),
                    supported_keys=len(keys),
                    supported_key_input_pairs=len(pairs),
                    supported_at_multiple_clicks=sum(
                        len(c) > 1 for c in coordinates.values()
                    ),
                    keys_with_support_and_refutation=sum(
                        len(s) > 1 for s in stable.values()
                    ),
                    distinct_color_edge_deltas={
                        k: len(v) for k, v in edge_changes.items()
                    },
                    distinct_supported_keys_by_group={
                        k: len(v) for k, v in groups.items()
                    },
                    distinct_supported_keys_by_scope={
                        k: len(v) for k, v in by_scope.items()
                    },
                )
        previous = ref, obs["frame"][-1]
        seen.add(ref)
        if n == limit:
            break
    require(n == limit, "Insufficient confirmed actions for the requested prefix")
    return dict(
        game=obs["game_id"],
        split=split,
        limit=limit,
        cumulative=result,
        windows=windows,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("--split", type=int, default=1000)
    parser.add_argument("--limit", type=int, required=True)
    parser.add_argument("--edge-anchor", nargs=2, type=int, action="append", default=[])
    args = parser.parse_args()
    if not 0 < args.split <= args.limit:
        parser.error("Require 0 < split <= limit")
    print(
        json.dumps(
            audit(
                args.public, args.split, args.limit, set(map(tuple, args.edge_anchor))
            ),
            sort_keys=True,
        )
    )
