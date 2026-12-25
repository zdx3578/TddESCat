"""Audit observed translations, direct encounter hypotheses and live matched alternatives."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from v21_cap_stream import command_from_dispatch
from v21_progress_audit import audit as audit_source, checked_events, decode, require
from v21_relational_audit import evaluate, geometry, region
from v21_rival_audit import consume, digest


def identify(command, plan, origin):
    column, row = plan["origin"]
    mask = frozenset((horizontal - column, vertical - row) for horizontal, vertical in origin)
    return tuple(command), plan["moving"], mask


def observe_moves(learned, previous, receipt, dispatch, step, examples):
    before = previous["frame"][-1]
    after = receipt["frame"][-1]
    excluded = {tuple(edit) for edit in dispatch["route"]["clock"]}
    seen = set()
    for item in learned:
        value, origin, _ = region(before, item["origin"])
        require(value == item["moving"] and value not in seen, "duplicate or unbound source")
        seen.add(value)
        horizontal, vertical = item["shift"]
        destination = {(column + horizontal, row + vertical) for column, row in origin}
        losses, gains = set(), set()
        for row, (old, new) in enumerate(zip(before, after)):
            for column, (prior, result) in enumerate(zip(old, new)):
                if prior == result:
                    continue
                if prior == value:
                    losses.add((column, row))
                if result == value:
                    gains.add((column, row))
        require(losses and losses == origin - destination and gains == destination - origin, "motion proof")
        require(any((0, column, row, before[row][column], value) not in excluded for column, row in gains),
                "motion explained only by clock")
        key = identify(dispatch["action"], item, origin)
        examples[key][tuple(item["shift"])].append(step)


def rank(previous, dispatch, examples, feedback, attempted):
    route = dispatch["route"]
    relation, contact = route["relation"], route["contact"]
    selected, original = contact["selected"] - 1, contact["original"] - 1
    frame = previous["frame"][-1]
    histogram = Counter(cell for row in frame for cell in row) if any(contact["plans"]) else None
    nominal, adjusted = [], []
    frozen = None
    for index, (command, score, earlier, plan) in enumerate(zip(
            route["commands"], route["scores"], relation["plans"], contact["plans"], strict=True)):
        command_from_dispatch({"action": command}, previous["available_actions"])
        score = score.copy()
        score[3] += earlier["bonus"] if earlier else 0
        nominal.append(score)
        priority = [-1, 0, 0, 0]
        if plan:
            regions = geometry(frame, plan, histogram)
            origin, anchor, destination = regions
            require(plan["after"] <= 1 and plan["covered"] == len(destination & anchor), "encounter")
            key = identify(command, plan, origin)
            motion = examples[key]
            history = motion[tuple(plan["shift"])]
            total = sum(map(len, motion.values()))
            require(history == plan["history"] and total == plan["total"] and 2 * len(history) > total,
                    "unproven historical displacement")
            site = (tuple(command), plan["moving"], plan["fixed"], tuple(plan["origin"]), tuple(plan["reference"]),
                    tuple(plan["shift"]), plan["area"], plan["size"])
            require(site not in attempted, "duplicate encounter")
            record = (tuple(command), plan["kind"], plan["moving"], plan["fixed"], *plan["shift"])
            hits, errors = feedback[record]
            require(hits == plan["hits"] and errors == plan["errors"], "feedback mismatch")
            priority = [int(plan["kind"] != "scarce"), round(1000 * len(history) / total * (hits + 1) / (hits + errors + 2)),
                        int(anchor <= destination), len(history)]
            require(priority == plan["priority"], "priority mismatch")
            if index == selected:
                projected = [row.copy() for row in frame]
                for phase, column, row, _, value in dispatch["forecast"]["edits"]:
                    if phase == 0:
                        projected[row][column] = value
                require(evaluate(projected, plan, regions)["hit"] == plan["predicted"], "forecast attribution")
                frozen = plan, regions, record, site
        adjusted.append([*score[:2], priority, *score[2:]])
    require(nominal.index(max(nominal)) == original == relation["selected"] - 1
            and adjusted.index(max(adjusted)) == selected and route["commands"][selected] == dispatch["action"],
            "invalid reranking")
    require(frozen or original == selected, "missing changed encounter")
    if frozen:
        attempted.add(frozen[3])
    return frozen, route["commands"][original]


def events(images, plan, regions):
    origin, anchor, destination = regions
    observed = [evaluate(frame, plan, regions)["hit"] for frame in images]
    first = observed.index(True) + 1 if any(observed) else None
    exposed = anchor - destination
    changed = [any(frame[row][column] != plan["fixed"] for column, row in exposed) for frame in images]
    later = bool(first and any(changed[first:]))
    touched = any(frame[row][column] == plan["moving"] for frame in images for column, row in destination - origin)
    return dict(first_hit=first, endpoint=observed[-1], exposed=len(exposed), later=later), any(changed), touched


def game_report(path, ledger, report, groups):
    require(digest(ledger) == report["ledger_sha256"], "ledger digest")
    records = checked_events(ledger, sha256())
    consume(records, "start", game=path.name.removesuffix(".jsonl.gz"), source_sha256=digest(path), count=report["changes"])
    replay = consume(records, "selected")
    totals, costs = Counter(), Counter(selected_sessions=1)
    examples = defaultdict(lambda: defaultdict(list))
    feedback, attempted = defaultdict(lambda: [0, 0]), set()
    previous = pending = frozen = None
    index = 0
    for event in checked_events(path, sha256()):
        kind, step, value = event["kind"], event["number"], event["value"]
        if kind == "dispatch":
            frozen, original = rank(previous, value, examples, feedback, attempted)
            pending = value
            plans = value["route"]["contact"]["plans"]
            totals.update(actions=1, opportunities=int(any(plans)), candidates=sum(bool(plan) for plan in plans))
            costs["selected_actions"] += 1
        elif kind == "reset":
            costs["selected_resets"] += 1
        elif kind == "receipt":
            endpoint = value
            index += 1
        elif kind == "settlement":
            continuous = value.get("continuous", False)
            if frozen:
                plan, regions, record, _ = frozen
                changed = original != pending["action"]
                advanced = endpoint["levels_completed"] > previous["levels_completed"]
                sample = Counter(pursued=1, changed=int(changed), settled=int(continuous), boundary=int(not continuous),
                                 advanced=int(advanced), conflicting=int(bool(plan["hits"] and plan["errors"])),
                                 predicted=int(plan["predicted"]))
                if continuous:
                    observation, affected, _ = events(endpoint["frame"], plan, regions)
                    require(observation == value["contact"]["observation"], "unreproducible event")
                    hit = bool(observation["first_hit"])
                    feedback[record][int(not hit)] += 1
                    sample.update(hit=int(hit), endpoint=int(observation["endpoint"]), later=int(observation["later"]),
                                  exposed=int(bool(observation["exposed"])), affected=int(affected),
                                  transient=int(hit and not observation["endpoint"]))
                if changed:
                    commit = consume(records, "commit", step=step, action=pending["action"], original=original, goal=plan)
                    rival = consume(records, "original", step=step, prefix_receipts=index-1)
                    require(commit["time_ns"] < rival["time_ns"], "late intervention")
                    header = rival["header"]
                    extent, _ = decode(dict(header, frame=rival["frame"]), original)
                    expected = {"x": original[1], "y": original[2]} if original[0] == 6 else {}
                    require(header["action_input"]["data"] == expected, "wrong original parameters")
                    stable = (1 <= original[0] <= 6 and not header["full_reset"] and header["state"] == "NOT_FINISHED"
                              and header["levels_completed"] == previous["levels_completed"]
                              and extent == (len(previous["frame"][-1]), len(previous["frame"][-1][0])))
                    sample.update(changed_advanced=int(advanced),
                                  original_advanced=int(header["levels_completed"] > previous["levels_completed"]))
                    if continuous and stable:
                        result, other_affected, touched = events(rival["frame"], plan, regions)
                        other = bool(result["first_hit"])
                        sample.update(comparable=1, selected_only=int(hit and not other), both=int(hit and other),
                                      original_only=int(other and not hit), neither=int(not hit and not other),
                                      strict_unique=int(hit and not touched),
                                      exposed_change_only=int(affected and not other_affected),
                                      after_contact_only=int(observation["later"] and not other_affected))
                    else:
                        sample["pair_boundary"] += 1
                    costs.update(original_sessions=1, original_actions=step, original_resets=index-step,
                                 original_matched_receipts=index-1)
                form = "contact" if plan["after"] else "full_cover" if plan["covered"] == plan["size"] else "partial_cover"
                for name, bucket in (("by_relation_event", f"{plan['kind']}_{form}"),
                                     ("by_forecast", "projected" if plan["predicted"] else "exploratory"),
                                     ("by_action", f"ACTION{pending['action'][0]}")):
                    groups[name][bucket].update(sample)
                totals.update(sample)
            if continuous:
                contact = value["contact"]
                require(frozen or contact["observation"] is None, "uncommitted result")
                observe_moves(contact["learned"], previous, endpoint, pending, step, examples)
                totals.update(motions=len(contact["learned"]))
            else:
                require("contact" not in value, "learned on boundary")
            if previous is not None and endpoint["levels_completed"] != previous["levels_completed"]:
                examples.clear()
                feedback.clear()
                attempted.clear()
            previous, pending, frozen = endpoint, None, None
    costs["selected_matched_receipts"] = index
    require(next(records, None) is None and report["changes"] == totals["changed"] and replay["matched"] == index
            and costs == Counter(report["costs"]), "incomplete replay")
    return totals, costs


def audit(capture, controls):
    base = audit_source(capture)
    report = json.loads((controls / "summary.json").read_bytes())
    require(report["identity"] == json.loads((capture / "identity.json").read_bytes()), "run identity")
    totals, costs = Counter(), Counter()
    groups = defaultdict(lambda: defaultdict(Counter))
    for game in report["identity"]["games"]:
        path = game + ".jsonl.gz"
        counts, measured = game_report(capture / path, controls / path, report["games"][game], groups)
        totals.update(counts)
        costs.update(measured)
        groups["by_game"][game] = counts
    require(costs == Counter(report["costs"]) and totals["actions"] == base["totals"]["actions"], "summary")
    require(totals["changed"] == totals["comparable"] + totals["pair_boundary"]
            and totals["comparable"] == sum(totals[item] for item in ("selected_only", "original_only", "both", "neither")),
            "trial totals")
    for name, rows in groups.items():
        expected = totals.copy()
        if name != "by_game":
            for field in ("actions", "opportunities", "candidates", "motions"):
                del expected[field]
        require(sum(rows.values(), Counter()) == expected, "incomplete partition")
    return dict(totals=totals, costs=costs, **groups)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("controls", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = audit(args.capture, args.controls)
    (args.output or args.controls / "audit.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps(result["totals"], sort_keys=True))
