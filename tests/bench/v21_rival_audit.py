"""Check paired public SDK ledgers against the exact source and both terminal frames.

No engine is started. A prefix match is an attestation from the original replay,
not another replay here. Reject missing, divergent or failed trials. Do not count
an incomparable terminal receipt as a miss, a held pixel, or a successful control.
"""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from v21_cap_stream import command_from_dispatch
from v21_progress_audit import audit as audit_source, checked_events, decode, require


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def consume(entries, kind, **expected):
    record = next(entries, None)
    require(record and record["kind"] == kind, f"expected {kind}")
    for name, value in expected.items():
        require(record[name] == value, f"{kind} mismatch on {name}")
    return record


def target_hits(previous, receipt, action, target):
    """Return target indices, not just counts, so that partial overlap is observable."""
    extent, frames = decode(receipt, action)
    require(receipt["action_input"]["data"] == (dict(x=action[1], y=action[2]) if action[0] == 6 else {}),
            "wrong command parameters")
    if (receipt["state"] != "NOT_FINISHED" or receipt["full_reset"] or
            previous["levels_completed"] != receipt["levels_completed"] or
            extent != (len(previous["frame"][-1]), len(previous["frame"][-1][0]))):
        return None
    return {index for index, (_, column, row, _, value) in enumerate(target)
            if frames[-1][row * extent[1] + column] == value}


def classify(previous, selected, dispatch, trial):
    route = dispatch["route"]
    action, rival, target = dispatch["action"], route["baseline"], route["target"]
    require(target and all(1 <= command[0] <= 6 for command in (action, rival)), "isolated or empty trial")
    require(rival in route["commands"] and rival != action, "missing or identical rival")
    command_from_dispatch({"action": rival}, previous["available_actions"])
    old = previous["frame"][-1]
    require(len({(edit[1], edit[2]) for edit in target}) == len(target), "duplicate target address")
    for phase, column, row, prior, value in target:
        require(phase == 0 and 0 <= row < len(old) and 0 <= column < len(old[row])
                and old[row][column] == prior != value, "invalid preimage")
    held, local = route["unchanged_targets"], route["local_unchanged_targets"]
    require(0 <= held <= len(target) and local in (0, held), "hold counts")
    first = target_hits(previous, selected, action, target)
    second = target_hits(previous, dict(trial["header"], frame=trial["frame"]), rival, target)
    for hits, field in ((first, "selected_hits"), (second, "baseline_hits")):
        require(trial[field] == (None if hits is None else len(hits)), f"wrong {field}")
    result = Counter(groups=1, comparable=0, strict_unique=0)
    if first is None or second is None:
        status = "boundary"
    else:
        full, other = len(first) == len(target), len(second) == len(target)
        status = {(True, False): "selected_only", (True, True): "both",
                  (False, True): "baseline_only", (False, False): "neither"}[full, other]
        result.update(comparable=1, strict_unique=int(full and not second),
                      selected_all=int(full), sites=len(target), selected_hits=len(first),
                      baseline_hits=len(second), selected_only_sites=len(first - second),
                      unchanged_targets=held, local_unchanged_targets=local)
    require(status == trial["status"], "wrong intervention status")
    result[status] += 1
    kind = "different_action"
    if action[0] == rival[0]:
        require(action[0] == 6, "unexpected parameterized action")
        kind = "one_coordinate" if action[1] == rival[1] or action[2] == rival[2] else "two_coordinates"
    return result, dict(by_action=f"ACTION{action[0]}", by_contrast=kind,
                        by_hold="with_local" if local else "without_local",
                        by_size="single" if len(target) == 1 else "multiple")


def audit_game(source, paired, name, report, groups):
    path, ledger = (directory / f"{name}.jsonl.gz" for directory in (source, paired))
    require(digest(path) == report["source_sha256"] and digest(ledger) == report["ledger_sha256"],
            "capture or intervention digest")
    records = checked_events(ledger, sha256())
    consume(records, "start", game=name, source_sha256=report["source_sha256"], count=sum(report["counts"].values()))
    consume(records, "selected", matched=report["matched"], expected=report["expected"], mismatch=None)
    counts = Counter()
    costs = Counter(selected_sessions=1)
    previous = pending = None
    index = 0
    for event in checked_events(path, sha256()):
        kind, step, value = event["kind"], event["number"], event["value"]
        if kind in ("dispatch", "reset"):
            pending = event
            costs["selected_actions" if kind == "dispatch" else "selected_resets"] += 1
        if kind != "receipt":
            continue
        require(pending and pending["number"] == step and pending["time_ns"] < event["time_ns"], "issue order")
        if pending["kind"] == "dispatch":
            dispatch = pending["value"]
            action, route = dispatch["action"], dispatch["route"]
            target = route["target"]
            require(route["changed"] == bool(target)
                    and route["distinct"][route["commands"].index(action)] == len(target)
                    and not set(map(tuple, route["clock"])).intersection(map(tuple, target)), "target routing")
            if target:
                details = dict(step=step, action=action, baseline=route["baseline"],
                               target_count=len(target), target_example=target[0])
                commit = consume(records, "commit", targets=target, **details)
                trial = consume(records, "intervention", prefix_receipts=index, **details)
                require(commit["time_ns"] < trial["time_ns"], "late rival commitment")
                result, labels = classify(previous, value, dispatch, trial)
                counts.update(result)
                for group, label in labels.items():
                    groups[group][label].update(result)
                costs.update(baseline_sessions=1, baseline_interventions=1, baseline_matched_receipts=index,
                             baseline_actions=step, baseline_resets=index + 1 - step)
        index += 1
        previous, pending = value, None
    require(next(records, None) is None and index == report["expected"] == report["matched"], "incomplete replay")
    costs["selected_matched_receipts"] = index
    require(costs == Counter(report["costs"]), "replay counts")
    require(all(counts[key] == value for key, value in report["counts"].items()), "trial counts")
    return counts, costs


def audit(source, paired):
    original = audit_source(source)  # checks event sequence, frame deltas, target subset and settlement
    report = json.loads((paired / "summary.json").read_bytes())
    require(report["identity"] == json.loads((source / "identity.json").read_bytes()), "run identity")
    games = report["identity"]["games"]
    require(set(report["games"]) == set(games), "wrong paired suite")
    groups = defaultdict(lambda: defaultdict(Counter))
    for action in range(1, 8):
        groups["by_action"][f"ACTION{action}"] = Counter(groups=0, comparable=0, strict_unique=0)
    totals, costs = Counter(), Counter()
    for game in games:
        try:
            counts, measured = audit_game(source, paired, game, report["games"][game], groups)
        except Exception as error:
            raise ValueError(f"{game} {error}") from error
        groups["by_game"][game] = counts
        totals.update(counts)
        costs.update(measured)
    costs.update(ordinary_actions=costs["selected_actions"] + costs["baseline_actions"],
                 resets=costs["selected_resets"] + costs["baseline_resets"])
    require(costs == Counter(report["costs"]) and totals["groups"] == original["totals"]["adopted"]
            and all(totals[key] == value for key, value in report["counts"].items()), "summary mismatch")
    require(all(sum(rows.values(), Counter()) == totals for rows in groups.values()), "incomplete partition")
    return dict(totals=totals, costs=costs, **groups)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("paired", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = audit(args.source, args.paired)
    (args.output or args.paired / "audit.json").write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
    print(json.dumps(result["totals"], sort_keys=True))
