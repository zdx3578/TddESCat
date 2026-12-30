"""Measure conditional proposals at sealed historical prefixes in the local official SDK.

Read all validated prior wires before issuing new commands. The programmed
consumer is measured on every legal branch, but activation is independently
computed on the side's own prefix, before asking for the continuation.
"""
import argparse
from contextlib import nullcontext
from pathlib import Path

from scripts.v21_collect import plan, save
from scripts.v22_forks import file_digest, official, read
from scripts.v22_operational import digest, require
from tests.bench.v21_quotient_live import verify_bundle
from tests.bench.v22_conditional_plan import schedule
from tests.bench.v22_dispatch_continuations import sealed
from tests.bench.v22_dispatch_paths import license_for
from tests.bench.v22_dispatch_probes import branch_key
from tests.bench.v22_dispatch_schedule import attest
from tests.bench.v22_generated_prefix import raw_samples
from tests.bench.v22_handoff_arms import forecast
from tests.bench.v22_public_control_forks import Forks, previous
from tests.bench.v22_public_control_value import membership
from tests.bench.v22_purpose_arms import continuation, immediate, revisit


def observed(history, n, command, receipt, *, parent=True):
    if parent is not True or n >= len(history) or command != list(history[n]["action"]):
        return None
    return receipt == history[n]["response"]


def permit(forecasted, first):
    return bool(first and forecasted["reason"] == "eligible" and first["goal"]
                and not first["throughout"] and not first["endpoint"]
                and forecasted["applicability"]["new"]["status"] == "natural")


def point_of_use(permission, target):
    if target is None:
        return None
    return bool(permission and target["complete"] and target["newly_complete"])


def trial(probes, case, history, command, samples):
    game, n = case["game"], case["index"]
    start = history[n-1]["response"]
    stem = branch_key(game, case["prefix"], command)
    require(license_for(command, start, case["remaining"]) == "eligible", "illegal treatment")
    _, first_forecast = forecast(samples, start, command)
    proof, first = probes.receive(game, history[:n], command, existing=dict(action=command, key=stem))
    current = observed(history, n, command, first)
    before = start["levels_completed"]
    record = dict(command=command, history=current, evidence=proof, next=[],
                  progress=first["levels_completed"]-before if first else None)
    scope = case["scope"]
    uses = case["uses"]
    readings = {name: immediate(start, first, scope, goal) for name, goal in uses.items()}
    stages = [continuation(case, samples, start, command, first, caller, proof) for caller in case["callers"]]
    record["immediate"] = readings
    decisions = []
    for claim, estimates in stages:
        cond = claim["caller"] == uses["new"]["consumer"]
        bound = permit(claim, readings["new"]) if cond else None
        decisions.append(dict(request=claim, condition=bound, credit=False))
    contract = dict(seal=probes.seal, program=case["claim"], previous=proof, action=command,
                    predicted=digest(first_forecast.tolist()), offers=decisions)
    stamp = sealed(probes.path/(stem+".json"), contract, probes.base is not None)
    record["stamp"] = stamp
    for entry, (claim, estimates) in zip(decisions, stages, strict=True):
        caller = claim["caller"]
        outcome = dict(caller=caller, eligibility=entry["condition"], reason=claim["reason"], uses={},
                       history=None, progress=None, earned=None, evidence=None)
        record["next"].append(outcome)
        if claim["reason"] != "eligible":
            continue
        suffix = [*history[:n], dict(action=tuple(command), response=first)]
        key = digest([game, case["prefix"], command, caller])
        receipt, after = probes.receive(game, suffix, caller, stamp=stamp, key=key)
        require(stamp == file_digest(probes.path/(stem+".json")), "changed eligibility after receiving response")
        outcome["evidence"] = receipt
        outcome["history"] = observed(history, n+1, caller, after, parent=current)
        outcome["progress"] = after["levels_completed"]-before if after else None
        actual = revisit(case, start, first, after, claim, estimates)
        for name, payment in actual.items():
            objective = uses[name]
            if objective["kind"] != "prepare":
                continue
            target = membership(objective["output"], start["frame"][-1], [*first["frame"], *after["frame"]])
            original = payment["terminal"]
            require(target["net"] == original["net"] and target["outside"] == original["net_outside"]
                    and target["hits"] == original["achieved"], "different declared deadline")
            payment["objective"] = target
            if name == "new":
                require((payment["bound"] is True) == (entry["condition"] and target["complete"]),
                        "changed conditional applicability")
                outcome["earned"] = point_of_use(entry["condition"], target)
        outcome["uses"] = actual
    return record


def inspect(probes, case, history):
    probes.attachments.clear()
    probes.first.clear()
    n = case["index"]
    active = history[n-len(case["reads"]):n]
    require(active and sorted(s["event"] for s in active) == case["reads"]
            and active[-1]["event"] == case["before"], "missing original reads")
    samples = raw_samples(active)
    arms = [trial(probes, case, history, cmd, samples) for cmd in case["offers"]]
    indices = {tuple(row["command"]): i for i, row in enumerate(arms)}
    labels = {name: indices[tuple(c)] if c else None for name, c in case["labels"].items()}
    original = arms[labels["original"]]
    require(original["history"] is not None and sum(r["history"] is not None for r in arms) == 1,
            "missing or duplicated historical arm")
    return dict(game=case["game"], step=case["step"], event=case["event"], prefix=case["prefix"],
                labels=labels, arms=arms, history=original["history"], status=case["status"],
                wires=list(probes.attachments))


def study(args):
    source = attest(args.proposal, args.announced)["source"]
    first, seals = previous(args.earlier, source)
    commit, streams = schedule(args.root, args.baseline, args.expected, args.proposal, args.announced, seals)
    require(digest(commit) == args.schedule, "not the prospectively fixed contrast")
    games, bundle = plan()
    target, writing = args.output, args.collect
    require(set(streams) <= set(games), "unregistered game")
    if writing:
        target.mkdir()
        verify_bundle(bundle, games)
    seal = sealed(target/"commit.json", commit, writing)
    print(seal, commit["population"], flush=True)
    results = []
    with official(bundle, target) if writing and commit["cases"] else nullcontext(None) as service:
        probes = Forks(target, seal, first, service)
        for case in commit["cases"]:
            item = inspect(probes, case, streams[case["game"]])
            results.append(item)
            if writing:
                save(target/"progress.json", results)
            print(item["game"], item["step"], item["status"], item["history"], flush=True)
    filenames = {key+".json" for item in results for key in {
        branch_key(item["game"], item["prefix"], arm["command"]) for arm in item["arms"]}}
    observed_names = {p.name for p in target.glob("*.json") if p.name not in ("commit.json", "progress.json", "summary.json")}
    require(file_digest(target/"commit.json") == seal and (not results or results == read(target/"progress.json"))
            and filenames == observed_names and probes.files == {f.name for f in target.glob("*.jsonl.gz")}
            and len(probes.recorded) == len(probes.seen)//2, "closed schedule, wire or receipt mismatch")
    report = dict(seal=seal, counts=dict(probes.counts), wires=probes.recorded, results=results, credit=False)
    print(probes.counts, sealed(target/"summary.json", report, writing))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "baseline", "proposal", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--schedule", required=True)
    parser.add_argument("--announced", required=True)
    parser.add_argument("--expected", required=True)
    parser.add_argument("--earlier", type=Path, action="append", default=[])
    parser.add_argument("--collect", action="store_true")
    study(parser.parse_args())
