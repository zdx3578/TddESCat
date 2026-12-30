"""Summarize a precommitted conditional experiment without promoting the diagnosis."""
import argparse
from collections import Counter
from pathlib import Path

from scripts.v22_forks import file_digest, read
from scripts.v22_operational import digest, require
from tests.bench.v22_dispatch_continuations import sealed
from tests.bench.v22_dispatch_probes import branch_key
from tests.bench.v22_dispatch_schedule import attest
from tests.bench.v22_public_control_value import changes


def distinct(labels, a, b):
    return None if None in (labels[a], labels[b]) else labels[a] != labels[b]


def adoption(initial, target):
    if target is None:
        return None
    return bool(initial and initial["status"] == "natural" and initial["goal"] and not initial["throughout"]
                and not initial["endpoint"] and target["complete"] and target["newly_complete"])


def line(record, base, prefix):
    labels = record["labels"]
    if labels[base] is None:
        return []
    return sorted({v for k, v in labels.items() if k.startswith(prefix) and v is not None and v != labels[base]})


def outcome(folder, seal, case, arm, *, proposed):
    path = folder/(branch_key(case["game"], case["prefix"], arm["command"])+".json")
    signed = read(path)
    require(file_digest(path) == arm["stamp"] and signed["previous"] == arm["evidence"]
            and signed["seal"] == seal and signed["program"] == case["claim"], "different caller contract")
    requested = case["uses"]["new"]
    consumer = requested["consumer"]
    actual, = [c for c in arm["next"] if c["caller"] == consumer]
    prospect, = [c for c in signed["offers"] if c["request"]["caller"] == consumer]
    require(prospect["condition"] is actual["eligibility"] and prospect["request"]["reason"] == actual["reason"],
            "different eligibility")
    activation = prospect["request"].get("applicability", {}).get("new", {})
    ready = arm["immediate"]["new"]
    payment = actual["uses"].get("new")
    status = activation.get("status", actual["reason"])
    first = dict(ready, status=status) if ready else None
    estimate = None
    if proposed and first and {tuple(p[:2]) for p in requested["output"]} == {
            tuple(p[:2]) for p in requested["goals"]}:
        basis = case["condition"]["completion"]
        estimate = dict(endpoint=first["outside"]-basis["endpoint"],
                        touched=first["outside"]+first["transient"]-basis["touched"])
    final = payment["objective"] if payment else None
    earned = adoption(first, final)
    require(earned is actual["earned"], "unpaid control")
    return dict(action=arm["command"], first=first, actual=arm["history"], next_record=actual["history"],
                final=final, activation=status, prior_difference=estimate, usable=earned, progress=actual["progress"],
                first_progress=arm["progress"], eligibility=actual["eligibility"],
                avoided=payment["reading"]["all"]["avoided"] if payment else None)


def paired(left, right):
    scalar = changes(left, right, ("progress", "usable", "avoided", "first_progress"))
    return dict(scalar, first=changes(left["first"], right["first"], ("goal", "throughout", "endpoint", "outside")),
                final=changes(left["final"], right["final"],
                              ("complete", "newly_complete", "hits", "net", "outside", "visits", "transient")))


def register(sums, result):
    first, final = result["first"], result["final"]
    sums["cases"] += 1
    sums.update([result["activation"]])
    if first:
        sums.update(antecedent=first["goal"], protected_visits=first["protected"], violations=first["throughout"],
                    endpoint=first["endpoint"], first_outside=first["outside"])
    if final:
        sums.update(first_and_second=1, hits=final["hits"], complete=final["complete"],
                    terminal=final["outside"], visits=final["visits"], usable=result["usable"],
                    avoided=result["avoided"], progressed=result["progress"])
    if result["prior_difference"]:
        estimate = result["prior_difference"]
        sums.update(exceeded=int(estimate["endpoint"] > 0), touched_exceeded=int(estimate["touched"] > 0))


def report(folder, expected, schedule):
    trial = attest(folder, expected)
    plan = read(folder/"commit.json")
    require(trial["seal"] == file_digest(folder/"commit.json") and digest(plan) == schedule
            and trial["results"] == read(folder/"progress.json") and not trial["credit"]
            and not plan["credit"] and not plan["permission"], "unbound or credited diagnostic")
    rows = []
    groups = ("original", "baseline", "proposed", "candidate", "removed")
    sums = {name: Counter() for name in groups}
    for source, measured in zip(plan["cases"], trial["results"], strict=True):
        labels = measured["labels"]
        require(all(measured[k] == source[k] for k in ("game", "step", "prefix", "event", "status"))
                and all((None if i is None else measured["arms"][i]["command"]) == source["labels"][k]
                        for k, i in labels.items()), "changed measured label or step")
        results = [outcome(folder, trial["seal"], source, arm, proposed=(i == labels["proposed"]))
                   for i, arm in enumerate(measured["arms"])]
        stable = measured["history"] is True and all(r["next_record"] is not False for r in results)
        differences = {}
        for name in groups:
            if labels[name] is not None:
                register(sums[name], results[labels[name]])
            for benchmark in ("original", "baseline", "removed"):
                if name == benchmark:
                    continue
                shifted = distinct(labels, name, benchmark)
                delta = paired(results[labels[name]], results[labels[benchmark]]) if stable and shifted else None
                differences[name+"_"+benchmark] = dict(shifted=shifted, delta=delta)
        denied = line(measured, "candidate", "denied-")
        origins = [paired(results[labels["candidate"]], results[j]) for j in denied] if stable else None
        rows.append(dict(game=source["game"], step=source["step"], prefix=source["prefix"], labels=labels,
                         caller=source["uses"]["new"]["consumer"], arms=results, differences=differences,
                         reproduced=stable, affected=denied, cuts=origins, credit=False))
    return dict(report=expected, contract=schedule, population=plan["population"], calls=trial["counts"],
                rows=rows, by_label=sums, credit=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--expected", required=True)
    parser.add_argument("--schedule", required=True)
    args = parser.parse_args()
    evidence = report(args.folder, args.expected, args.schedule)
    print(sealed(args.out, evidence, not args.out.exists()))
