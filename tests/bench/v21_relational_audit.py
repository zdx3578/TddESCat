"""Recompute public region geometry, priority, prequential feedback and reranking trials."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import sha256
import json
from math import log
from pathlib import Path

from v21_cap_stream import command_from_dispatch
from v21_progress_audit import audit as audit_source, checked_events, decode, require
from v21_rival_audit import consume, digest


def region(frame, address):
    """Recover one full four-connected component from its first column-major pixel."""
    seed = tuple(address)
    value = frame[seed[1]][seed[0]]
    found = {seed}
    todo = [seed]
    while todo:
        column, row = todo.pop()
        for horizontal, vertical in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            location = column + horizontal, row + vertical
            if (location not in found and 0 <= location[0] < len(frame[0]) and 0 <= location[1] < len(frame)
                    and frame[location[1]][location[0]] == value):
                found.add(location)
                todo.append(location)
    require(min(found) == seed, "incorrect component seed")
    shape = {(column - seed[0], row - seed[1]) for column, row in found}
    return value, found, shape


def gap(left, right):
    return min(abs(column - other_column) + abs(row - other_row)
               for column, row in left for other_column, other_row in right)


def geometry(frame, plan, histogram):
    moving, origin, moving_shape = region(frame, plan["origin"])
    fixed, anchor, fixed_shape = region(frame, plan["reference"])
    require(origin.isdisjoint(anchor) and moving == plan["moving"] and fixed == plan["fixed"], "region identity")
    horizontal, vertical = plan["shift"]
    destination = {(column + horizontal, row + vertical) for column, row in origin}
    require(all(0 <= column < len(frame[0]) and 0 <= row < len(frame)
                and frame[row][column] != moving for column, row in destination - origin), "occupied goal")
    require((len(origin), len(anchor), histogram[fixed], len(histogram)) ==
            (plan["area"], plan["size"], plan["mass"], plan["palette"]), "area/frequency error")
    identical = moving_shape == fixed_shape
    scarce = histogram[fixed] * len(histogram) < len(frame) * len(frame[0]) and len(anchor) <= len(origin)
    kind = "same_value" if moving == fixed else "same_shape" if identical else "scarce" if scarce else None
    require(kind and plan["kind"] == kind and plan["identical"] == identical and plan["scarce"] == scarce,
            "relation classification")
    require(gap(origin, anchor) == plan["before"] and gap(destination, anchor) == plan["after"] < plan["before"],
            "relation distance")
    return origin, anchor, destination


def evaluate(frame, plan, regions):
    origin, anchor, destination = regions
    arrived = all(frame[row][column] == plan["moving"] for column, row in destination)
    departed = all(frame[row][column] != plan["moving"] for column, row in origin - destination)
    retained = all(frame[row][column] == plan["fixed"] for column, row in anchor - destination)
    return dict(arrived=arrived, departed=departed, retained=retained, hit=arrived and departed and retained)


def verify_forecast(dispatch, frame, plan, regions):
    projected = [row[:] for row in frame]
    gains, losses = set(), set()
    for phase, column, row, prior, value in dispatch["forecast"]["edits"]:
        if phase:
            continue
        require(prior == projected[row][column] != value, "unbound projected change")
        projected[row][column] = value
        if value == plan["moving"]:
            gains.add((column, row))
        if prior == plan["moving"]:
            losses.add((column, row))
    origin, _, destination = regions
    require(gains == destination - origin and losses == origin - destination, "inexact translation")
    require(any((column, row) in gains for _, column, row, _, _ in dispatch["route"]["target"]),
            "missing discriminating gain")
    require(evaluate(projected, plan, regions)["hit"], "inconsistent frozen projection")


def verify_rank(dispatch, previous, trials, achieved, policy):
    route = dispatch["route"]
    relation = route["relation"]
    original, selected = relation["original"] - 1, relation["selected"] - 1
    commands, scores, plans = route["commands"], route["scores"], relation["plans"]
    require(len(plans) == len(scores) == len(commands) == len(route["distinct"]), "missing candidate")
    frame = previous["frame"][-1]
    histogram = Counter(value for row in frame for value in row) if any(plans) else None
    adjusted = [row.copy() for row in scores]
    frozen = None
    for index, (command, plan) in enumerate(zip(commands, plans)):
        command_from_dispatch({"action": command}, previous["available_actions"])
        if plan is None:
            continue
        require(route["distinct"][index] > 0, "no differentiating target")
        regions = geometry(frame, plan, histogram)
        key = (tuple(command), plan["kind"], plan["moving"], plan["fixed"], *plan["shift"])
        address = (plan["kind"], plan["moving"], plan["fixed"], min(regions[2]),
                   tuple(plan["reference"]), plan["area"], plan["size"])
        positive, negative = trials[key]
        require((positive, negative) == (plan["hits"], plan["errors"]), "feedback leak")
        fresh = address not in achieved
        if policy == "novel":
            require(plan["fresh"] == fresh, "wrong novelty")
        bonus = round(1000 * (positive + 1) / (positive + negative + 2)
                      * log((plan["before"] + 1) / (plan["after"] + 1)))
        if policy == "novel" and not fresh:
            bonus = 0
        require(plan["bonus"] == bonus, "wrong relation utility")
        adjusted[index][3] += bonus
        if index == selected:
            verify_forecast(dispatch, frame, plan, regions)
            frozen = plan, regions, key, address, fresh
    require(scores.index(max(scores)) == original and adjusted.index(max(adjusted)) == selected
            and commands[selected] == dispatch["action"], "ranking differs")
    require(original == selected or frozen is not None, "unexplained reranking")
    return frozen, commands[original]


def trial(records, previous, dispatch, step, index, plan, original):
    commit = consume(records, "commit", step=step, action=dispatch["action"], original=original, goal=plan)
    receipt = consume(records, "original", step=step, prefix_receipts=index)
    require(commit["time_ns"] < receipt["time_ns"], "late original commitment")
    header = receipt["header"]
    extent, _ = decode(dict(header, frame=receipt["frame"]), original)
    expected = {"x": original[1], "y": original[2]} if original[0] == 6 else {}
    require(header["action_input"]["data"] == expected, "wrong original parameters")
    comparable = (1 <= original[0] <= 6 and not header["full_reset"] and header["state"] == "NOT_FINISHED"
                  and header["levels_completed"] == previous["levels_completed"]
                  and extent == (len(previous["frame"][-1]), len(previous["frame"][-1][0])))
    return receipt["frame"][-1] if comparable else None


def audit_game(source, controls, game, report, policy, groups):
    path, ledger = (directory / f"{game}.jsonl.gz" for directory in (source, controls))
    require(digest(ledger) == report["ledger_sha256"], "original ledger digest")
    records = checked_events(ledger, sha256())
    consume(records, "start", game=game, source_sha256=digest(path), count=report["changes"])
    replay = consume(records, "selected")
    totals = Counter()
    trials, achieved = defaultdict(lambda: [0, 0]), set()
    previous = frozen = pending = None
    index = 0
    costs = Counter(selected_sessions=1)
    for event in checked_events(path, sha256()):
        kind, step, value = event["kind"], event["number"], event["value"]
        if kind == "dispatch":
            frozen, original = verify_rank(value, previous, trials, achieved, policy)
            pending = value
            totals.update(actions=1, candidates=sum(bool(plan) for plan in value["route"]["relation"]["plans"]),
                          opportunities=int(any(value["route"]["relation"]["plans"])))
            costs["selected_actions"] += 1
        elif kind == "reset":
            costs["selected_resets"] += 1
        elif kind == "receipt":
            endpoint = value
            index += 1
        elif kind == "settlement":
            if frozen is None:
                require(value.get("relation") is None, "uncommitted relation outcome")
            else:
                plan, regions, key, address, fresh = frozen
                changed = original != pending["action"]
                continuous = value["continuous"]
                summary = Counter(pursued=1, fresh=int(fresh), changed=int(changed),
                                  settled=int(continuous), boundary=int(not continuous),
                                  prior_negative=int(plan["errors"] > 0),
                                  conflicted=int(plan["errors"] > 0 and plan["hits"] > 0))
                if continuous:
                    actual = evaluate(endpoint["frame"][-1], plan, regions)
                    require(actual == value["relation"], "incorrect relation settlement")
                    hit = actual["hit"]
                    trials[key][int(not hit)] += 1
                    if hit:
                        achieved.add(address)
                    summary.update(hit=int(hit), new_hit=int(hit and fresh), missed=int(not hit),
                                   arrival_failed=int(not actual["arrived"]),
                                   departure_failed=int(not actual["departed"]),
                                   reference_failed=int(not actual["retained"]))
                else:
                    require(value.get("relation") is None, "boundary counted")
                if changed:
                    other = trial(records, previous, pending, step, index - 1, plan, original)
                    costs.update(original_sessions=1, original_actions=step, original_resets=index-step,
                                 original_matched_receipts=index-1)
                    if continuous and other is not None:
                        other_hit = evaluate(other, plan, regions)["hit"]
                        gains = regions[2] - regions[0]
                        other_gains = sum(other[row][column] == plan["moving"] for column, row in gains)
                        summary.update(comparable=1, selected_only=int(hit and not other_hit),
                                       original_only=int(other_hit and not hit), both=int(hit and other_hit),
                                       neither=int(not hit and not other_hit),
                                       strict_unique=int(hit and not other_gains))
                    else:
                        summary["pair_boundary"] += 1
                event_type = ("overlap" if plan["after"] == 0 else
                              "contact" if plan["after"] == 1 else "approach")
                for name, bucket in (("by_relation", plan["kind"]), ("by_event", event_type),
                                     ("by_action", f"ACTION{pending['action'][0]}"),
                                     ("by_relation_event", f"{plan['kind']}_{event_type}")):
                    groups[name][bucket].update(summary)
                totals.update(summary)
            if previous is not None and endpoint["levels_completed"] != previous["levels_completed"]:
                trials.clear()
                achieved.clear()
            previous, pending, frozen = endpoint, None, None
    costs["selected_matched_receipts"] = index
    require(next(records, None) is None and report["changes"] == totals["changed"] and replay["matched"] == index
            and costs == Counter(report["costs"]), "incomplete changed-command verification")
    return totals, costs


def audit(source, controls, policy):
    base = audit_source(source)
    report = json.loads((controls / "summary.json").read_bytes())
    require(report["identity"] == json.loads((source / "identity.json").read_bytes()), "different source")
    totals, costs = Counter(), Counter()
    groups = defaultdict(lambda: defaultdict(Counter))
    for game in report["identity"]["games"]:
        counts, measured = audit_game(source, controls, game, report["games"][game], policy, groups)
        groups["by_game"][game] = counts
        totals.update(counts)
        costs.update(measured)
    require(costs == Counter(report["costs"]) and totals["actions"] == base["totals"]["actions"], "costs")
    require(totals["comparable"] + totals["pair_boundary"] == totals["changed"]
            and totals["comparable"] == sum(totals[name] for name in ("selected_only", "original_only", "both", "neither")),
            "pair accounting")
    for name, rows in groups.items():
        expected = totals.copy()
        if name != "by_game":
            for field in ("actions", "candidates", "opportunities"):
                del expected[field]
        require(sum(rows.values(), Counter()) == expected, "incomplete grouping")
    return dict(policy=policy, totals=totals, costs=costs, **groups)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("controls", type=Path)
    parser.add_argument("--policy", choices=("novel", "repeated"), required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = audit(args.capture, args.controls, args.policy)
    (args.output or args.controls / "audit.json").write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
    print(json.dumps(result["totals"], sort_keys=True))
