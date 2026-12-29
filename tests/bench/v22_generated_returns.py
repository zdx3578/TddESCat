"""Intervene on the memory of a settled pair without editing either command.

Read only the public prefix and two already reviewed prospective handoffs.
Ablate only the attribution of reverse actions settled on the same members.
No outcome from the additional pair enters the two decisions.
"""
import argparse
from copy import deepcopy
import gzip
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT/"python/src"), str(ROOT/"scripts")]
from scripts.v21_collect import plan, save  # noqa: E402
from scripts.v22_forks import digest, file_digest  # noqa: E402
from scripts.v22_generated_forks import compare_case, requests  # noqa: E402
from scripts.v22_generated_routes import RouteReview, paired_request  # noqa: E402
from scripts.v22_operational import require  # noqa: E402
from tests.bench.v21_quotient_live import verify_bundle  # noqa: E402
from tests.bench.v22_generated_prefix import (  # noqa: E402
    append, capture, command, compact, planner, prefix, raw_samples, reference_command,
)


def stages(source):
    game = source["game"]
    rows = source["history"]
    history = []
    for i, step in enumerate(rows):
        require(step["step"] == i and step["event"] in source["signed"]
                and step["prefix"] == prefix(game, history)
                and step["action"] == list(command(step["response"])), "changed public prefix")
        append(game, history, step["response"])
        step["action"] = tuple(step["action"])
    require(source["prefix"] == prefix(game, history), "changed ending")
    requests(rows, source["plans"], [])
    last = source["plans"][-2:]
    require([p["step"] for p in last] == [len(rows)-2, len(rows)-1]
            and [p["kind"] for p in last] == ["prepare", "continue"]
            and all(p["mode"] == "changed" for p in last), "missing paid handoff at the end of the prefix")
    fixed = [compact(s["response"]) for s in history[:-2]]
    branch = [dict(reference=p["without"], issued=compact(rows[p["step"]]["response"])) for p in last]
    branch.append(dict(reference=reference_command(history), ablate_returns=True))
    return history, last, fixed, branch


def inputs(frozen, step):
    return dict(event_id="e"+str(step), before_ref="e"+str(step-1), command_ref="c"+str(step),
                action=frozen["action"], dispatch=dict(decision_sha256=digest(frozen)))


def check(result, history, game, audit):
    prior = history[-1]["response"]
    samples = raw_samples(history)
    issue = result["generated_route"]
    event = inputs(result, len(history))
    audit.align(samples, result, event["before_ref"])
    frame = np.asarray(prior["frame"][-1], dtype=np.uint8)
    tables = audit.validate(event, result, dict(read_events=issue["reads"]), frame, prior["available_actions"], samples)
    return paired_request(event, issue, frame, tables, len(history), prefix(game, history))


def trial(source, game, target, julia):
    games, bundle = plan()
    verify_bundle(bundle, games)
    with gzip.open(source) as stream:
        [receipt] = [r for r in json.load(stream) if r["game"] == game]
    history, last, fixed, branch = stages(receipt)
    target.mkdir(parents=True)
    save(target/"start.json", dict(source=file_digest(source), game=game, prefix=receipt["prefix"],
                                   selection="last two paid handoffs", reference=branch[-1]["reference"],
                                   change="only the table of observed exact inverses"))
    audit = RouteReview()
    with planner(julia, target) as exchange:
        run = exchange(fixed, branch)
        settlements = []
        for decision, stage in zip(run["results"], last, strict=True):
            i = stage["step"]
            old = history[:i]
            frozen = decision["decision"]
            issue = frozen["generated_route"]
            require(issue["selected"] == stage["selected"] and issue["offer"]["scope"] == stage["family"]
                    and issue["served"] and issue["changed"], "different prepared effect")
            result = audit.verify(inputs(frozen, i), frozen, decision["check"], old[-1]["response"],
                                  history[i]["response"], "continuous", raw_samples(old), i, stage["prefix"])
            settlements.append(result)
        require([s["handoff"] for s in settlements] == ["ready", "executed"], "unpaid preparation")
        actual, removed = run["pending"], run["ablation"]
        intact = actual["generated_route"]
        require(check(actual, history, game, audit) is None and intact["answered"], "no new opportunity")
        empty = deepcopy(audit)
        empty.returned.clear()
        task = check(removed, history, game, empty)
        require(task and task["alternative"] == intact["selected"] != task["selected"]
                and task["family"] in {x["scope"] for x in intact["answered"]}, "unrelated ablation")
        save(target/"commit.json", dict(run=run, task=task, stages=settlements,
                                        roles=dict(selected="ablated", alternative="intact")))
        seal = file_digest(target/"commit.json")
        arms, replies = capture(bundle, target, game, history, task, seal)
        outcome = compare_case(game, task, history[-1]["response"], arms, replies, None)
        require(outcome["comparable"], "no comparable pair")
        end = replies["alternative"]
        branch[-1] = dict(reference=branch[-1]["reference"], issued=compact(end))
        recovered = exchange(fixed, branch)["results"][-1]
        require(recovered["decision"] == actual, "result leaked into the proposal")
        paid = audit.verify(inputs(actual, len(history)), actual, recovered["check"], history[-1]["response"],
                            end, "continuous", raw_samples(history), len(history), task["prefix"])
        save(target/"summary.json", dict(game=game, seal=seal, arms=arms, case=outcome, check=recovered["check"],
                                         intact=paid, causal_credit=False))
        return dict(game=game, seal=seal, answered=len(intact["answered"]), proposed=task["selected"],
                    intact=intact["selected"], outside=outcome["outside"], errors=outcome["errors"],
                    goal=outcome["own_goal"], levels=outcome["progress"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("game")
    parser.add_argument("target", type=Path)
    parser.add_argument("--julia", default="julia")
    args = parser.parse_args()
    print(json.dumps(trial(args.source, args.game, args.target, args.julia), sort_keys=True))
