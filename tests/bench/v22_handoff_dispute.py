"""A rejected value square can be measured as a new, independent experiment.

The incoming plan, failed binding, native generated question and official
response have separate identities. A result cannot retroactively pay for
the failed handoff or authorize subsequent control.
"""
import argparse
from contextlib import nullcontext
from copy import deepcopy
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT/"python/src"), str(ROOT/"scripts")]
from scripts.v21_collect import plan, save  # noqa: E402
from scripts.v22_forks import capture_arm, file_digest, official, read, read_arm  # noqa: E402
from scripts.v22_generated_reads import Prefix  # noqa: E402
from scripts.v22_generated_routes import (RouteReview, effect_binding, frozen_effects, inverse_image,  # noqa: E402
                                           probe_for, rebuild_guards, render, verify_subgoal)
from scripts.v22_operational import digest, legal, require  # noqa: E402
from tests.bench.v21_quotient_live import verify_bundle  # noqa: E402
from tests.bench.v22_generated_prefix import compact, raw_samples  # noqa: E402
from tests.bench.v22_generated_utility import inputs  # noqa: E402
from tests.bench.v22_handoff_arms import continuous, exterior, sample  # noqa: E402
from tests.bench.v22_handoff_candidates import examine  # noqa: E402


def contradiction(goal, rejection, frames):
    a, b = goal["old"], goal["current"]
    n = len(a["members"])
    expected = dict(status="rejected", missing=[], failures=[[4, k+1, 1, 2] for k in range(n)])
    alternatives = {p["value"]: set(p["sources"]) for p in b["evidence"]}
    require(n and b["sources"] == sorted(set().union(*alternatives.values())) and len(b["evidence"]) == len(alternatives)
            and a["members"] == b["members"] and a["prior"] == b["prior"]
            and a["phase"] == b["phase"] == 0 and rejection == expected
            and a["id"] != b["id"] and a["value"] != b["value"] and a["value"] in b["rivals"]
            and set(b["rivals"]) == set(alternatives)-{b["value"]}
            and b["value"] in alternatives and all(alternatives.values())
            and set(a["sources"]).intersection(alternatives[a["value"]])
            and all(f[y][x] == v for f in frames for x, y, v in goal["holds"])
            and all(frames[-1][y][x] == a["prior"] for x, y in a["members"]),
            "not a reproducible disagreement on the same prepared input")
    return sorted(alternatives)


def settle(goal, start, frames, answers):
    effect = goal["old"]
    result = [frames[-1][y][x] for x, y in effect["members"]]
    misses = [sum(v != a for v in result) for a in answers]
    support = answers[misses.index(0)] if 0 in misses else None
    return dict(answers=answers, misses=misses, supported=support, observed=result, members=len(result),
                legacy_payment=False, control=False,
                **exterior(start, frames, [[*p, effect["value"]] for p in effect["members"]]))


def branches(seed, base, paid):
    schedule = read(base/"commit.json")
    for case in schedule["cases"]:
        history = seed["history"][:case["step"]]
        group = [r for r in paid["results"] if r["step"] == case["step"]]
        for i, item in enumerate(group):
            for check in item["readings"]:
                binding = check["binding"]
                if binding["status"] != "rejected" or any(f[0] != 4 for f in binding["failures"]):
                    continue
                wire = base/f'step-{case["step"]}-first-{i}.jsonl.gz'
                receipt, first = read_arm(seed["game"], history, item["command"], wire, paid["seal"])
                require(receipt == item["evidence"] and not item["payments"], "changed or reused handoff")
                event = "separate/"+digest([receipt["sha256"], item["command"]])
                line = dict(history=[dict(event=r["event"], observation=compact(r["response"])) for r in history],
                            commands=case["first"], scope=check["scope"], first=compact(first), event=event)
                yield line, history, first, binding, receipt["sha256"]


def verify_native(line, history, first, binding, row):
    old, probe = row["original"], row["probe"]
    command, effect, plan = old["command"], old["effect"], old["plan"]
    caller = plan["caller"]
    last = history[-1]
    previous = np.array(last["response"]["frame"][-1], dtype=np.uint8)
    prior = raw_samples(history)
    table = frozen_effects(prior, previous, command)
    verify_subgoal(plan, effect, command, previous, prior, table)
    inverse_image(plan, effect, previous, prior, list(map(tuple, line["commands"])),
                  {tuple(command): table}, Prefix(prior, previous, command))
    identity = probe_for(last["event"], dict(old, fresh=True))
    require(identity["scope"] == line["scope"] and old["kind"] == "prepare" and command == list(line["first"]["command"])
            and row["before"] == last["event"] and row["branch"] == line["event"]
            and row["reads"] == sorted([line["event"], *(r["event"] for r in history)])
            and old["opened"] is None and old["trial"] is None
            and row["binding"] == binding and caller == probe["command"] and probe["kind"] == "experiment"
            and probe["opened"] is None and probe["plan"] is None, "wrong command, episode, or role")
    frame = np.array(first["frame"][-1], dtype=np.uint8)
    prefix = [*prior, sample(last["response"], first, command, line["event"], last["event"])]
    projected = frozen_effects(prefix, frame, caller)
    current = probe["effect"]
    require(legal(caller, frame, first["available_actions"]) and projected.get(current["id"]) == current
            and effect_binding(old, projected) == binding, "unsupported alternative")
    challenge = probe_for(line["event"], dict(probe, fresh=True))
    RouteReview().experiment(probe)
    goal = dict(command=caller, old=effect, current=current, holds=plan["holds"])
    answers = contradiction(goal, binding, first["frame"])
    require(challenge["question"] != identity["question"], "reused original question")
    request = dict(precursor=identity, probe=challenge, binding=binding, goal=goal, answers=answers,
                   trial=probe["trial"], control=False)
    return request, prefix, projected


def negative_controls(line, history, first, binding, row):
    mutations = [
        (("before",), "other"), (("branch",), "late"), (("reads",), row["reads"][:-1]),
        (("original", "scope"), "forged"), (("original", "effect", "guard_witnesses"), []),
        (("original", "plan", "holds"), []), (("binding", "failures"), []),
        (("probe", "kind"), "continue"), (("probe", "command"), [7, -1, -1]),
        (("probe", "effect", "value"), row["original"]["effect"]["value"]),
        (("probe", "effect", "evidence"), []), (("probe", "effect", "rivals"), []),
        (("probe", "trial", "risk", "gain"), -1), (("probe", "trial", "events"), ["later"]),
        (("probe", "opened"), row["branch"]),
    ]
    denied = 0
    for path, value in mutations:
        edited = deepcopy(row)
        slot = edited
        for k in path[:-1]:
            slot = slot[k]
        if slot[path[-1]] == value:
            continue
        slot[path[-1]] = value
        try:
            verify_native(line, history, first, binding, edited)
        except ValueError:
            denied += 1
        else:
            raise ValueError("accepted fabricated dispute: "+str(path))
    return denied


def revisions(request, samples, before, response, event, opened):
    goal = request["goal"]
    old, new = goal["old"], goal["current"]
    command = goal["command"]
    updated = [*samples, sample(before, response, command, event, opened)]
    grid = np.array(before["frame"][-1], dtype=np.uint8)
    sites = [x+1+y*grid.shape[1] for x, y in old["members"]]
    outcome = settle(goal, before["frame"][-1], response["frame"], request["answers"])
    impacts = []
    for a in (old, new):
        outcome_is_wrong = a["value"] != outcome["supported"]
        originals = next(e["sources"] for e in a["evidence"] if e["value"] == a["value"])
        reasons = []
        for ref in originals:
            source = next((s for s in samples if s.event == ref and s.command == command), None)
            if source is None:
                continue
            witness = rebuild_guards(source.prior.reshape(grid.shape), updated, command, sites,
                                     a["prior"], a["value"], allow_absent=True)
            excluded = None if witness is None else [
                [x, y, value, int(grid[y, x])] for x, y, value in witness[0] if grid[y, x] != value]
            if outcome_is_wrong:
                require(excluded is None or excluded, "repair retained the refuted context")
            reasons.append(dict(source=ref, repair=None if witness is None else list(witness), differs=excluded))
        revised = rebuild_guards(grid, updated, command, sites, a["prior"], a["value"], allow_absent=True)
        impacts.append(dict(program=a["id"], value=a["value"], contradicted=outcome_is_wrong, original=reasons,
                            refutation=event if outcome_is_wrong else None, now=None if revised is None else list(revised)))
    return dict(outcome, repairs=impacts)


def inspect(source, decisions, target, base, native, folder, mode):
    seed, _ = inputs(source, decisions)
    verified = examine(source, decisions, target, base)
    pending = list(branches(seed, base, verified))
    require(pending, "no rejected terminal role")
    if mode == "input":
        for line, *_ in pending:
            print(json.dumps(line, separators=(",", ":")))
        return
    orders = []
    denied = 0
    handles = []
    with native.open() as stream:
        for line, history, first, binding, proof in pending:
            raw = stream.readline()
            require(raw, "missing independently generated question")
            row = json.loads(raw)
            task, samples, projected = verify_native(line, history, first, binding, row)
            if mode == "attack":
                denied += negative_controls(line, history, first, binding, row)
            task.update(first=proof, prior=history[-1]["event"])
            orders.append(task)
            expanded = [*history, dict(action=tuple(line["first"]["command"]), response=first)]
            handles.append((expanded, samples, projected))
        require(not stream.read(1), "unexpected proposal")
    schedule = dict(schema=1, game=seed["game"], basis=verified["seal"], native=file_digest(native),
                    observations=file_digest(base/"summary.json"), requests=orders)
    if mode == "attack":
        return dict(schedule=digest(schedule), denied=denied)
    if mode == "inspect":
        return schedule
    collect = mode == "collect"
    if collect:
        games, bundle = plan()
        verify_bundle(bundle, games)
        require(seed["game"] in games, "unlisted game")
        folder.mkdir()
        save(folder/"commit.json", schedule)
    stamp = file_digest(folder/"commit.json")
    require(read(folder/"commit.json") == schedule, "altered independent discrimination schedule")
    results = []
    identities = {r["evidence"][k] for r in verified["results"] for k in ("card", "guid")}
    with (official(bundle, folder) if collect else nullcontext(None)) as endpoint:
        for i, (item, context) in enumerate(zip(orders, handles, strict=True)):
            history, samples, projected = context
            before = history[-1]["response"]
            path = folder/f"question-{i}.jsonl.gz"
            command = item["probe"]["command"]
            require(file_digest(folder/"commit.json") == stamp, "changed before dispatch")
            if collect:
                capture_arm(endpoint, seed["game"], history, command, path, stamp)
            paid, actual = read_arm(seed["game"], history, command, path, stamp)
            require(paid["status"] == "aligned" and paid["verified"] == len(history)
                    and paid["guid"] != paid["card"] and not {paid["guid"], paid["card"]} & identities,
                    "unmatched prefix or shared instance")
            identities.update((paid["guid"], paid["card"]))
            event = "separate/"+digest([paid["sha256"], command])
            outcome = None
            error = None
            if continuous(before, actual):
                outcome = revisions(item, samples, before, actual, event, item["probe"]["before"])
                forecast = render(np.array(before["frame"][-1], dtype=np.uint8), projected.values())
                error = int((forecast != actual["frame"][-1]).sum())
            results.append(dict(question=item["probe"]["question"], event=event, evidence=paid, command=command,
                                result=outcome, errors=error, progress=actual["levels_completed"]-before["levels_completed"]))
    report = dict(schedule=stamp, results=results)
    if collect:
        save(folder/"summary.json", report)
    require(file_digest(folder/"commit.json") == stamp and read(folder/"summary.json") == report, "altered result")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("input", "inspect", "collect", "review", "attack"))
    for key in ("source", "decisions", "target", "base"):
        parser.add_argument(key, type=Path)
    parser.add_argument("native", nargs="?", type=Path)
    parser.add_argument("folder", nargs="?", type=Path)
    args = parser.parse_args()
    require((args.native is None) == (args.mode == "input") and
            (args.folder is None) == (args.mode in ("inspect", "input", "attack")), "missing or excess evidence")
    result = inspect(args.source, args.decisions, args.target, args.base, args.native, args.folder, args.mode)
    if result:
        print(json.dumps(result, sort_keys=True))
