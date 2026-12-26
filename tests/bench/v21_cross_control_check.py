"""Independently group candidate endpoint values and verify all pre-action choices."""

import argparse
from collections import Counter
from pathlib import Path

from tests.bench import v21_cross_control_freeze as freeze
from tests.bench import v21_cross_control_protocol as protocol
from tests.bench.v21_control_cap_inputs import read, records, stamp
from tests.bench.v21_control_protocol import digest, require, save


def sources():
    return {p.name: digest(p) for p in [Path(__file__), Path(__file__).with_name("v21_cross_control_dispatch.py"),
                                      *(Path(__file__).with_name("v21_control_"+n+".py")
                                        for n in ("register", "archive", "replay", "review"))]}


def verify_atom_file(path, frozen):
    response = read(path)
    queries = response["queries"]
    require(response["versions"] == frozen["native"] and queries == sorted(queries)
            and len(queries) == len(set(map(tuple, queries))) == frozen["atoms"], "native request altered")
    answer = {}
    for (n, hit, rival), value in zip(queries, response["symbols"], strict=True):
        require(0 <= hit <= n and n > 0 and rival in (0, 1), "invalid intervention predicate")
        require(value == str(int(n == hit)+2*int(hit == 0)+4*int(rival and n == hit)),
                "wrong preimage")
        answer[n, hit, rival] = value
    return answer


def direct(f, target):
    writes = {(x, y): b for _, x, y, _, b in [*f["edits"], *f["held"]]}
    return [writes.get((x, y), a if f["status"] == "hold" else None) for x, y, a, _ in target]


def summarize(values, comparison, target):
    hits = {j for j, (v, edit) in enumerate(zip(values, target, strict=True)) if v == edit[3]}
    misses = {j for j, v in enumerate(values) if v is not None and j not in hits}
    unknown = {j for j, v in enumerate(values) if v is None}
    known = {j for j, v in enumerate(comparison) if v is not None}
    shared = {j for j in known if comparison[j] == target[j][3]}
    return dict(hit=len(hits), miss=len(misses), unknown=len(unknown), shared=len(hits & shared),
                distinct=len((known-shared) & hits), different=len((known-shared) & hits)+len(misses & shared),
                both_known=len(known-unknown), both_unknown=len(unknown-known),
                single_unknown=len(unknown & known)+len(set(range(len(values)))-known-unknown))


def choose(issue, answers):
    old = issue["action"]
    commands = issue["commands"]
    before = commands.index(old)
    baseline = commands.index(issue["baseline"])
    size = len(issue["target"])
    possible = [i for i, entry in enumerate(answers) if entry["hit"] == size and i != baseline]
    if before in possible:
        chosen, reason = before, "covered"
    elif possible:
        rank = [(sum(x != y for x, y in zip(old, commands[i], strict=True)),
                 sum(abs(x-y) for x, y in zip(old, commands[i], strict=True)), commands[i], i) for i in possible]
        chosen, reason = min(rank)[-1], "complete_substitute"
    else:
        chosen = before
        reason = "no_complete_substitute" if answers[before]["miss"] else "unresolved"
    strict = ("refuted" if answers[chosen]["miss"] or answers[baseline]["hit"] else
              "supported" if answers[chosen]["distinct"] == size else "unknown")
    return dict(selected=commands[chosen], reason=reason, strict=strict, possible=possible)


def confirm(issue, predictions, table, agenda, known, counts):
    require((agenda["game"], agenda["step"], agenda["prefix"]) ==
            (table["game"], table["step"], table["prefix"]) ==
            (issue["game"], issue["step"], issue["prefix"]) and stamp(table) == agenda["table"]
            and stamp(issue["target"]) == agenda["target"], "rebound schedule")
    counts.update(dispatch=1, targets=int(bool(issue["target"])), isolated=int(issue["action"][0] == 7))
    if not issue["target"]:
        require(not any(predictions.values()) and not any(table[k] for k in ("readings", "delta", "target_changes"))
                and not any(agenda[k] for k in ("choices", "branches", "changed", "changed_choice")),
                "unsolicited comparison")
        return False
    commands = issue["commands"]
    target = issue["target"]
    rank = commands.index(issue["baseline"])
    original = [direct(f, target) for f in predictions["local"]]
    selected = {}
    delta = {}
    for name in protocol.ARMS:
        values = [direct(f, target) for f in predictions[name]]
        other = values[rank]
        stats = [summarize(v, other, target) for v in values]
        require(table["readings"][name] == stats, "a signed target answer changed")
        for score in stats:
            known.add((len(target), score["hit"], int(stats[rank]["miss"] == len(target))))
        counts["candidates"] += len(values)
        choice = choose(issue, stats)
        require(choice == agenda["choices"][name], "altered pre-action selection")
        changed = [i for i, v in enumerate(values) if v != original[i]]
        require(changed == table["target_changes"][name], "changed selection of interventions")
        selected[name], delta[name] = choice["selected"], changed
        counts[name+"_changed"] += len(changed)
        counts[name+"_affected"] += bool(changed)
    switched = len(set(map(tuple, selected.values()))) > 1
    affected = any(delta.values()) or switched
    require(selected["local"] == issue["local"]["selected"] and (affected, switched) ==
            (agenda["changed"], agenda["changed_choice"]), "different control scope")
    wanted = []
    if affected:
        for i, command in enumerate(commands):
            roles = []
            if command == issue["action"]:
                roles.append("original")
            if command == issue["baseline"]:
                roles.append("baseline")
            for name in protocol.ARMS:
                if command == selected[name]:
                    roles.append(name)
                if i in delta[name]:
                    roles.append("changed."+name)
            if roles:
                wanted.append(dict(command=command, roles=roles))
        counts.update(affected=1, switched=int(switched), sessions=len(wanted))
    require(wanted == agenda["branches"], "added or missing intervention")
    return affected


def compare_changes(raw, parsed, table, programs, used):
    for arm in protocol.ARMS:
        changed = []
        for i, f in enumerate(raw[arm]):
            if f["programs"] or parsed["local"][i] != parsed[arm][i]:
                changed.append(dict(index=i, forecast=f))
            for key in f["programs"]:
                require(key in programs, "unregistered action basis")
                used.add(key)
        require(changed == table["delta"][arm], "lost a transferred prediction")


def audit(args):
    folder = args.frozen
    data = read(folder/"frozen.json")
    require(data["schema"] == freeze.SCHEMA and data["rules"] == freeze.RULES
            and data["submitted"] == freeze.files(args) and data["source"] == freeze.dependencies()
            and all(digest(folder/k) == data["output"][k]
                    for k in ("agenda.jsonl.gz", "readings.jsonl.gz", "preimages.json")), "changed control digest")
    symbols = verify_atom_file(folder/"preimages.json", data)
    known = protocol.catalogue(args.public, args.inputs)
    bank = protocol.program_manifest(records(args.programs), known)
    projections = protocol.prior_projection(args.projection, args.inputs, known)
    counters = Counter(programs=len(bank))
    games = Counter()
    used, inputs = set(), set()
    streams = (args.public/"public.jsonl.gz", args.signed, args.projection/"projection.jsonl.gz",
               folder/"readings.jsonl.gz", folder/"agenda.jsonl.gz")
    for issue, test, old, table, agenda in zip(*map(records, streams), strict=True):
        require(table["proposal"] == stamp(test), "unbound shared output")
        proposal = protocol.projected(issue, old, projections, counters)
        raw, parsed = protocol.actions(issue, test, proposal, bank)
        if issue["target"]:
            compare_changes(raw, parsed, table, bank, used)
        if confirm(issue, raw, table, agenda, inputs, counters):
            games[issue["game"]] += 1
    counters["unused_programs"] = len(bank.keys()-used)
    require(symbols.keys() == inputs and counters == data["totals"] and games == data["scope"],
            "wrong candidate multiplicity")
    report = dict(schema=freeze.SCHEMA, frozen=digest(folder/"frozen.json"), source=sources(),
                  counts=counters, scope=games, preimages=len(inputs))
    save(args.output, report)
    print(digest(args.output), counters, games)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("public", "inputs", "projection", "signed", "programs", "frozen", "output"):
        parser.add_argument(key, type=Path)
    audit(parser.parse_args())
