"""Freeze competing proposals and retain every disagreement before intervention."""

import argparse
from collections import defaultdict
from pathlib import Path

from tests.bench import v21_control_extensions_classes as classes
from tests.bench import v21_control_extensions_compile as contacts
from tests.bench import v21_control_extensions_proofs as proofs
from tests.bench import v21_target_control_freeze as history
from tests.bench.v21_control_cap_inputs import records, stamp, writer
from tests.bench.v21_control_protocol import digest, require, save
from tests.bench.v21_cross_control_freeze import atom, native

ARMS = ("retained", "current", "origins", "regional", "certain", "challenge")
POLICY = dict(
    retained="same command, target, rival and forecast as the preceding fixed direct arm",
    current="priority to current predictions on prior coordinates, reject nearest contradictions",
    origins="prefer complete common source readings, then current",
    regional="origins then current then unopposed whole component transport",
    certain="regional with explicit miss by the comparator on each member",
    challenge="regional then independent transport probe including contested predictions",
)


def sources():
    root = Path(__file__).resolve().parent
    files = ["v21_control_extensions_"+s for s in ("classes.g", "classes.py", "proofs.py", "issue.py", "freeze.py")]
    files.append("v21_control_residual_issue.py")
    return history.sources() | contacts.sources() | {p: digest(root/p) for p in files}


def measure(q, ticket, entry, codes, indexes, counts):
    require(stamp(q["target"]) == entry["target"] and q["prefix"] == ticket["prefix"] == entry["prefix"],
            "moved intervention purpose")
    n = len(q["target"])
    targets = proofs.requested(q).required
    choices = []
    for index, (point, offer) in enumerate(zip(ticket["points"], entry["menu"], strict=True)):
        require(tuple(point["command"]) == tuple(offer["command"]) and entry["fixed_reason"] == "fallback"
                and point["command"] not in q["commands"] and point["command"] != q["baseline"]
                and n == len(targets) > 0, "unsupported command")
        for evidence in proofs.effects(q, point, offer, codes):
            values = dict(evidence["changes"])
            labels = []
            for (site, (_, b)), rival in zip(targets.items(), entry["rival"], strict=True):
                signature = b, values.get(site, -1), -1 if rival is None else rival
                labels.append(indexes.setdefault(signature, len(indexes)))
            # A neutral rank is followed by the extent of observed evidence, then a stable coordinate order.
            priority = [*evidence["rank"], -len(point["direct"]), -len(offer["variants"]),
                        -len(point["aligned"]), *point["command"]]
            choices.append(dict(evidence, index=index, priority=priority, members=labels))
            counts.update(hypotheses=1, member_tests=n)
            counts[evidence["kind"]] += 1
    entry.update(candidates=choices, size=n)


def preimages(table, members):
    cases = {}
    for entry in table:
        for choice, votes in zip(entry["candidates"], history.coverage(entry, members), strict=True):
            choice["votes"] = votes
            triple = atom(entry["size"], votes["hit"], votes["rival_miss"])
            choice["fold"] = cases.setdefault(triple, len(cases))
    return list(cases)


def available(name, choice):
    if name == "retained" or choice["code"] not in ("1", "5"):
        return False
    kind = choice["kind"]
    if name == "challenge" and kind == "transport":
        return True
    if not choice["eligible"]:
        return False
    if name == "current":
        return kind == "current"
    if name == "origins":
        return kind != "transport"
    return name != "certain" or choice["code"] == "5"


def nominate(name, candidates):
    possible = [j for j, c in enumerate(candidates) if available(name, c)]
    # Contested transports are recorded only when no accepted channel can already answer.
    return min(possible, key=lambda j: (not candidates[j]["eligible"], candidates[j]["priority"]), default=None)


def choose(entry, prior, closure, counts):
    require(all(entry[k] == prior[k] for k in ("prefix", "step", "game")), "mismatched prior issues")
    choices = entry["candidates"]
    for candidate in choices:
        candidate["code"] = closure["symbols"][candidate["fold"]]
        if candidate["code"] in ("1", "5"):
            counts["complete_"+candidate["kind"]] += 1
            counts["disputed"] += not candidate["eligible"]
    requests = defaultdict(list)
    selected = {}
    for arm in ARMS:
        index = nominate(arm, choices)
        selected[arm] = index
        if index is None:
            continue
        choice = choices[index]
        command = tuple(entry["menu"][choice["index"]]["command"])
        requests[command].append(arm)
        counts[arm+"_nominations"] += 1
    archived = {tuple(r["command"]) for r in prior["branches"]}
    branches = [dict(command=cmd, roles=names, reused=cmd in archived) for cmd, names in sorted(requests.items())]
    counts.update(selected=bool(requests), branches=len(branches), reused=sum(b["reused"] for b in branches),
                  sessions=sum(not b["reused"] for b in branches))
    return dict(game=entry["game"], step=entry["step"], prefix=entry["prefix"], target=entry["target"],
                previous=entry["previous"], prior=stamp(prior), readings=stamp(entry),
                arms=selected, branches=branches)


def execute(opts):
    folder = opts.output
    folder.mkdir(parents=True)
    table, inputs, counts = proofs.build(opts)
    origin = classes.native(inputs, opts.gap, opts.roots)
    atoms = {}
    for q, ticket, row in zip(records(opts.public), contacts.public_points(opts.points), table, strict=True):
        measure(q, ticket, row, origin["codes"], atoms, counts)
    members = history.native_members(list(atoms), opts.gap, opts.roots)
    closure = native(preimages(table, members), opts.gap, opts.roots)
    save(folder/"proof.json", dict(origins=origin, members=members, closure=closure))
    rows = folder/"readings.jsonl.gz"
    agenda = folder/"agenda.jsonl.gz"
    with writer(rows) as send, writer(agenda) as bind:
        for row, prior in zip(table, records(opts.frozen/"agenda.jsonl.gz"), strict=True):
            issue = choose(row, prior, closure, counts)
            send(row)
            bind(issue)
    manifest = dict(schema="fixed-common-preimages-v1", sources=sources(), costs=counts, arms=POLICY,
                    files={f.name: digest(f) for f in (folder/"proof.json", rows, agenda)},
                    registration=digest(opts.points/"registered.json"), public=digest(opts.public),
                    retained=digest(opts.frozen/"frozen.json"), models=digest(opts.direct/"signed.json"))
    save(folder/"frozen.json", manifest)
    print(digest(folder/"frozen.json"), counts)


def args():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("public", "frozen", "points", "direct", "reverse", "output", "gap"):
        parser.add_argument(key, type=Path)
    parser.add_argument("roots")
    return parser


if __name__ == "__main__":
    execute(args().parse_args())
