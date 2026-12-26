"""Fixed-trajectory intervention on the learner. Never substitutes for a live run."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import tomllib
from tests.bench.v21_quotient_live import (
    ROOT, Issue, RESET, digest, freeze, rows, take, require, validate_reply, visible_truth, worker,
)


def compare(path, send, steps):
    counts = Counter()
    events = []
    step, prior = 0, None
    with gzip.open(path, "rb") as stream:
        while step < steps:
            opening = prior is None or prior.current[0] in ("GAME_OVER", "WIN")
            if opening:
                send("reset", answer=False)
                command, stamp = RESET, take(stream, "reset", step)
            else:
                step += 1
                stamp = take(stream, "dispatch", step)
                require(stamp == freeze(stamp["decision"], prior), "invalid commitment")
                command = tuple(stamp["action"])
            issue = Issue(step, command, stamp)
            if not opening:
                frozen = send(issue.wire())
                active, control = (rows(frozen[name], prior) for name in ("active", "control"))
            reply = validate_reply(take(stream, "receipt", step), issue, prior)
            settlement = take(stream, "settlement", step)
            require(reply.aligned == settlement["aligned"], "boundary drift")
            send(reply.wire())
            if not opening:
                counts.update(commands=1, continuous=int(reply.aligned))
            if reply.aligned:
                truth = visible_truth(prior, reply)
                decision = stamp["decision"]
                extra = set(map(tuple, decision["lifted"]))
                goal = set(map(tuple, decision["lift_targets"]))
                inventive = set(map(tuple, decision["invented"]))
                plus, minus = active - control, control - active
                counts.update(actual=len(truth), nonempty=int(bool(truth)),
                              active=len(active), active_hits=len(active & truth),
                              control=len(control), control_hits=len(control & truth),
                              active_exact=int(bool(truth) and active == truth),
                              control_exact=int(bool(truth) and control == truth),
                              gained=int(bool(truth) and active == truth and control != truth),
                              lost=int(bool(truth) and control == truth and active != truth),
                              added=len(plus), added_hits=len(plus & truth),
                              removed=len(minus), removed_hits=len(minus & truth),
                              lifted=len(extra), retained=len(active & extra), unique=len(plus & extra),
                              invented=len(inventive), invented_retained=len(active & inventive),
                              goals=len(goal), goal_retained=len(active & goal), goal_unique=len(plus & goal))
                if extra or goal or inventive or plus or minus:
                    events.append(dict(step=step, command=command, active_only=sorted(plus),
                                       control_only=sorted(minus), lost_goals=sorted(goal-active),
                                       lost_lifted=sorted(extra-active)))
            prior = reply
        require(not stream.read(1), "trailing records")
    return dict(counts=counts, effects=events)


def evaluate(config, source, output):
    settings = tomllib.loads(config.read_text())
    summary = json.loads((source / "summary.json").read_bytes())
    require(summary["complete"] and summary["mode"] == "live", "incomplete live batch")
    require(len(summary["captures"]) == 25 and settings["live"]["steps"] == 50, "wrong cohort")
    output.mkdir()
    command = [str((config.parent / settings["runtime"]["julia"]).resolve(strict=True)),
               "--startup-file=no", str(ROOT / "tests/bench/v21_quotient_composition.jl"), str(config.resolve())]
    total, by_game = Counter(), {}
    with worker(command, output) as send:
        for game in settings["live"]["games"]:
            path = source / "public" / (game + ".jsonl.gz")
            require(digest(path) == summary["captures"][game], "trajectory changed")
            result = compare(path, send, 50)
            by_game[game] = result
            total.update(result["counts"])
            print(game, total["commands"], flush=True)
    require(total["commands"] == 1250 and total["continuous"] == summary["counts"]["continuous"],
            "incomplete replay")
    report = dict(mode="generated_forecast_same_commands", source=digest(source / "summary.json"),
                  counts=total, games=by_game, complete=True)
    (output / "summary.json").write_text(json.dumps(report, sort_keys=True, indent=2) + "\n")
    print(dict(total))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("config", "source", "output"):
        parser.add_argument(name, type=Path)
    evaluate(**vars(parser.parse_args()))
