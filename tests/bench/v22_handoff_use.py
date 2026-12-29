"""Prospective pricing of already reached subgoals at each archived prefix.

The historical paid action always extends the prefix. Each alternative
is a separate measurement and cannot populate the learner's ledger.
"""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT/"python/src"), str(ROOT/"scripts")]
from scripts.v22_forks import file_digest  # noqa: E402
from scripts.v22_generated_outcomes import assess_handoff, fulfilled_scope  # noqa: E402
from scripts.v22_generated_reads import original  # noqa: E402
from scripts.v22_generated_routes import RouteReview, paid_readings  # noqa: E402
from scripts.v22_operational import require  # noqa: E402
from tests.bench.v22_generated_utility import (check_original, competition, decision, emission, generate, inputs,  # noqa: E402
                                                menu, menu_equivalence)


def attack(record, check):
    """Independently reject loss, identity, guard, opportunity and choice tampering."""
    receipt = record["generated_route"]["reconsidered"]
    paths = [
        (("scope",), "other"), (("command",), [7, -1, -1]), (("attempts",), -1),
        (("safety",), []), (("alternatives",), -1), (("redirect",), "other"),
        *((("outcome", k), "other") for k in ("before", "opened", "event", "program")),
        (("outcome", "producer"), []), (("outcome", "caller"), []),
        (("outcome", "holds"), [[99, 99, 0]]), (("outcome", "prior"), -1),
        (("outcome", "ready"), -1), (("outcome", "hits"), -1),
        (("outcome", "net"), 1), (("outcome", "progress"), 1),
    ] if receipt else []
    denied = 0
    for keys, value in paths+[((), None if receipt else {"redirect": "future"})]:
        candidate = deepcopy(record)
        issue = candidate["generated_route"]
        node = issue
        path = ("reconsidered", *keys)
        for k in path[:-1]:
            node = node[k]
        require(node[path[-1]] != value, "inert negative control")
        node[path[-1]] = value
        try:
            check(candidate)
        except ValueError:
            denied += 1
        else:
            raise ValueError("accepted fabricated handoff or priority")
    return denied


def compare(branch, prev, event, current, samples, journal, negative):
    expected = menu(current, handoffs=True)
    frame = np.asarray(prev["frame"][-1], dtype=np.uint8)

    def validate(preview):
        state = deepcopy(journal)
        issue = preview["generated_route"]
        state.version = issue["version"]
        require(menu_equivalence(expected, preview), "changed menu or remaining actions")
        action = dict(event, action=preview["action"])
        state.validate(action, preview, dict(read_events=issue["reads"]), frame, prev["available_actions"], samples)

    for preview in branch.values():
        validate(preview)
    new, old = [branch[name]["generated_route"] for name in ("with", "without")]
    require((new["version"], old["version"]) == (4, 3) and new["rested"] == old["rested"]
            and new["answered"] == old["answered"] and new["reads"] == old["reads"]
            and new["joins"] == old["joins"] and new["experiments"] == old["experiments"],
            "ablation changed the comparison's evidence")
    denied = attack(branch["with"], validate) if negative else 0
    claim = new["reconsidered"]
    changed = old["offer"] != new["offer"]
    require(changed == bool(claim and claim["redirect"])
            and (not claim or claim["scope"] == old["offer"]["scope"]), "unbound original opportunity")
    if not claim:
        return None, denied
    pair = {}
    for label, issue in zip(("previous", "revised"), (old, new), strict=True):
        offer = issue["offer"]
        e, plan = offer["effect"], offer["plan"]
        pair[label] = dict(emission(offer), consumer=plan["caller"],
                           output=[[*p, e["value"]] for p in e["members"]], program=e["id"])
    source = current["generated_route"]
    board = competition(current, branch) if source["offer"] == old["offer"] else None
    return dict(before=old["before"], claim=claim, changed=changed, ballot=board,
                isolated=dict(previous=old["selected"], revised=new["selected"]),
                original=source["selected"], **pair), denied


def replay(seed, archive, target, *, negative=False):
    journal, samples, uses, sessions = RouteReview(), [], [], []
    denied = compared = 0
    history = seed["history"]
    with target.open() as stream:
        for i, actual in enumerate(history[1:], 1):
            current = decision(seed, i, archive)
            issue = current["generated_route"]
            preview = json.loads(next(stream))
            check_original(preview, issue)
            before = history[i-1]
            prior, data = before["response"], actual["response"]
            event = dict(event_id=actual["event"], before_ref=before["event"], command_ref=actual["command"],
                         action=current["action"], dispatch=dict(decision_sha256=actual["decision"]))
            if preview["branch"]:
                case, count = compare(preview["branch"], prior, event, current, samples, journal, negative)
                denied += count
                compared += 1
                if case:
                    sessions.append(dict(case, step=i, prefix=actual["prefix"]))
            # Only the actual raw command advances the historical journal.
            raw = json.loads(next(stream))
            observed = raw["handoff"].pop("outcome")
            live = journal.live
            windows = [np.asarray(f, dtype=np.uint8) for f in data["frame"]]
            frame = np.asarray(prior["frame"][-1], dtype=np.uint8)
            checks = dict(generated_route=raw, read_events=issue["reads"])
            row = journal.verify(event, current, checks, prior, data, "continuous", samples, i, actual["prefix"])
            require(json.loads(json.dumps(row)) == seed["issued"][i-1], "different historical receipt")
            expected = None
            if row["handoff"] == "executed":
                e, plan = live["effect"], live["plan"]
                start = history[i-2]
                base = np.asarray(start["response"]["frame"][-1], dtype=np.uint8)

                def values(f):
                    return [int(f[y, x]) for x, y in e["members"]]

                live.update(before=start["event"], prior=values(base).count(e["value"]),
                            ready=values(frame).count(e["value"]))
                expected = assess_handoff(live, issue["selected"], actual["event"], values(windows[-1]),
                                          data["levels_completed"]-start["response"]["levels_completed"])
                journal.fulfilled[fulfilled_scope(e, plan)] = expected
                changed = base != windows[-1]
                for x, y in e["members"]:
                    changed[y, x] = False
                uses.append(dict(step=i, outcome=expected, outside=int(changed.sum())))
            require(observed == expected, "forged or lost actual use")
            if issue["version"] < 3:
                journal.account(issue, paid_readings(issue, windows), actual["event"])
            samples.append(original(event, list(actual["action"]), frame.ravel(), [f.ravel() for f in windows]))
        require(not stream.read(1), "unexpected future branch")
    return dict(compared=compared, denied=denied, uses=uses, opportunities=sessions)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("generate", "inspect", "attack"))
    parser.add_argument("source", type=Path)
    parser.add_argument("decisions", type=Path)
    parser.add_argument("native", type=Path)
    parser.add_argument("--julia", type=Path)
    args = parser.parse_args()
    seed, archive = inputs(args.source, args.decisions)
    if args.mode == "generate":
        require(args.julia, "missing Julia executable")
        generate(seed, archive, args.native, args.julia, handoffs=True)
    plan = dict(game=seed["game"], prefix=file_digest(args.source), decisions=file_digest(args.decisions),
                native=file_digest(args.native), **replay(seed, archive, args.native, negative=args.mode == "attack"))
    print(json.dumps(plan, sort_keys=True))
