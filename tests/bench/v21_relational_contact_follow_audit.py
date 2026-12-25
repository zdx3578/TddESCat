"""Recheck the common next command and exposed-reference changes without the SDK."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from v21_cap_stream import command_from_dispatch
from v21_progress_audit import checked_events, decode, require
from v21_relational_audit import region
from v21_rival_audit import consume, digest


def values(frames, exposed, goal):
    observed = {frame[row][column] for frame in frames for column, row in exposed}
    return bool(observed - {goal["fixed"]}), bool(observed - {goal["fixed"], goal["moving"]})


def audit(source, controls, follow):
    report = json.loads((follow / "summary.json").read_bytes())
    ledger = follow / "follow.jsonl.gz"
    require(digest(ledger) == report["ledger_sha256"], "follow-up ledger digest")
    branch = checked_events(ledger, sha256())
    totals, costs = Counter(), Counter()
    for game in json.loads((source / "identity.json").read_bytes())["games"]:
        name = game + ".jsonl.gz"
        trials = checked_events(controls / name, sha256())
        consume(trials, "start", game=game, source_sha256=digest(source / name))
        consume(trials, "selected")
        index = 0
        pending = frozen = None
        counts = Counter()
        for event in checked_events(source / name, sha256()):
            kind, step, item = event["kind"], event["number"], event["value"]
            if kind == "dispatch":
                pending = item
            if kind != "receipt":
                continue
            index += 1
            if frozen:
                goal, rival, exposed, original = frozen
                command = pending["action"] if pending else [0, -1, -1]
                if not (1 <= command[0] <= 6 and command[0] in rival["header"]["available_actions"]):
                    counts["not_common"] += 1
                else:
                    command_from_dispatch(pending, previous["available_actions"])
                    commit = consume(branch, "commit", game=game, step=step-1, original=original,
                                     next_command=command, exposed=[list(pair) for pair in sorted(exposed)])
                    reply = consume(branch, "response", game=game, step=step-1, matched=index-1)
                    require(commit["time_ns"] < reply["time_ns"], "late follow-up")
                    other = dict(reply["header"], frame=reply["frame"])
                    extent, _ = decode(other, command)
                    require(extent == decode(item, command)[0] and other["action_input"] == item["action_input"],
                            "different command or dimensions")
                    costs.update(original_actions=step, original_sessions=1, original_matched_receipts=index-2,
                                 original_resets=index-step)
                    counts["issued"] += 1
                    previous_level = previous["levels_completed"]
                    counts["selected_progress"] += int(item["levels_completed"] > previous_level)
                    counts["original_progress"] += int(other["levels_completed"] > previous_level)
                    if any(receipt["full_reset"] or receipt["state"] != "NOT_FINISHED"
                           or receipt["levels_completed"] != previous_level for receipt in (item, other)):
                        counts["next_boundary"] += 1
                    else:
                        counts["comparable"] += 1
                        outcomes = [values(receipt["frame"], exposed, goal) for receipt in (item, other)]
                        for field, (selected, alternate) in zip(("any_change", "third_value"), zip(*outcomes)):
                            label = ("neither", "original_only", "selected_only", "both")[2*selected+alternate]
                            counts[field+"_"+label] += 1
                frozen = None
            if pending:
                decision = pending["route"]["contact"]
                if decision["selected"] != decision["original"]:
                    counts["reranked"] += 1
                    goal = decision["plans"][decision["selected"]-1]
                    original = pending["route"]["commands"][decision["original"]-1]
                    consume(trials, "commit", step=step, original=original, goal=goal)
                    rival = consume(trials, "original", step=step, prefix_receipts=index-1)
                    if any(receipt["full_reset"] or receipt["state"] != "NOT_FINISHED"
                           or receipt["levels_completed"] != previous["levels_completed"]
                           for receipt in (item, rival["header"])):
                        counts["boundary"] += 1
                    else:
                        before = previous["frame"][-1]
                        origin, anchor = (region(before, goal[field])[1] for field in ("origin", "reference"))
                        destination = {(column + goal["shift"][0], row + goal["shift"][1]) for column, row in origin}
                        exposed = anchor - destination
                        valid = any(all(frame[row][column] == goal["moving"] for column, row in destination)
                                    and all(frame[row][column] != goal["moving"] for column, row in origin - destination)
                                    and all(frame[row][column] == goal["fixed"] for column, row in exposed)
                                    for frame in item["frame"])
                        if not valid:
                            counts["no_contact"] += 1
                        elif not exposed:
                            counts["occluded"] += 1
                        elif any(receipt["frame"][-1][row][column] != goal["fixed"]
                                 for receipt in (item, rival) for column, row in exposed):
                            counts["different_initial_reference"] += 1
                        else:
                            frozen = goal, rival, exposed, original
            previous, pending = item, None
        if frozen:
            counts["end_of_capture"] += 1
        require(next(trials, None) is None and counts == Counter(report["games"][game]), "missing follow-up")
        totals.update(counts)
    require(next(branch, None) is None and totals == Counter(report["totals"]) and costs == Counter(report["costs"]),
            "wrong follow-up accounting")
    return dict(totals=totals, costs=costs)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("controls", type=Path)
    parser.add_argument("follow", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = audit(args.capture, args.controls, args.follow)
    (args.output or args.follow / "audit.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(result["totals"])
