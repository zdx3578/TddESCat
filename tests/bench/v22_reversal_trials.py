"""Freeze a direct test, then both orders of each proposed inverse command."""
import argparse
from collections import Counter
from importlib.metadata import version
import json
from pathlib import Path

from scripts.v21_capture_identity import ROOT, file_digest
from scripts.v21_collect import save
from scripts.v22_operational import require, digest
from tests.bench import v22_guard_forks as forks
from tests.bench import v22_inverse_reads as inv
from tests.bench import v22_reversal_lessons as lessons
from tests.bench import v22_transport_reversal as ref
from tests.bench import v22_transport_trials as trials


def exposures(args, old):
    source = lessons.source
    follow = args.followup
    _, meta, plan, _ = source.order(follow, old["parent"])
    _, entries, _, _, _ = source.base.controls.inputs(args.site, meta["parent"])
    require(file_digest(args.exclusions) == args.exclusions_seal and
            file_digest(forks.PINS) == old["archive"] and
            version("arc-agi") == old["arc_agi"] and version("arcengine") == old["arcengine"],
            "changed prior set or SDK")
    index = json.loads(args.exclusions.read_bytes())
    seen = set(map(tuple, index["identities"]))
    expected = json.loads((args.site/"discovery.json").read_bytes())["seen"]
    require(len(seen) == expected, "incomplete history")
    for e in entries + plan["entries"]:
        seen.add((e["frame"], *e["command"]))
    seen.update(trials.additional_seen(args.intervals, old["arrivals"], old["parent"]))
    agenda = json.loads((args.root/"agenda.json").read_bytes())
    require(agenda["earlier"] == len(seen) and digest(agenda) == old["agenda"], "changed pre-orbit history")
    for r in json.loads((args.root/"results.json").read_bytes())["reports"]:
        if "frozen" in r:
            header = args.root/f"step-{r['step']}"/"arms"/"frozen.json"
            require(file_digest(header) == r["frozen"], "different orbit command")
            row, = [x for x in json.loads(header.read_bytes())["planned"] if x["id"] == r["id"]]
            seen.add(tuple(row["key"]))
    return seen


def derive(args):
    prompts, traces, missing, old = lessons.examples(args.root, args.seal)
    seen = exposures(args, old)
    entries, counts = [], Counter()
    pin = file_digest(args.answers)
    with args.answers.open() as stream:
        for topic, forecast in zip(prompts, map(json.loads, stream), strict=True):
            require(digest(forecast) == digest(ref.derive(topic)), "inverse check failed")
            counts[forecast["status"]] += 1
            for q in forecast["questions"]:
                e = {k: topic[k] for k in ("game", "shape", "mark", "lesson", "origin", "frame")}
                entries.append(dict(e, id=len(entries), key=topic["id"], original=topic["command"], **q))
                counts["witness"] += int(q["witness"] is not None)
    require(entries and file_digest(args.answers) == pin, "missing or unstable predictions")
    src = ROOT/"julia"/"TddESCat"/"src"
    files = [Path(m.__file__) for m in (ref, ref.ref, lessons, lessons.source, trials, inv,
             lessons.arrivals, forks, lessons.source.base.controls)]
    files.extend(src/(name+".jl") for name in ("TransportReversal", "FiniteTransports", "ChangeExpressions",
                                                "TddESCat"))
    files.extend([Path(__file__), Path(ref.__file__).with_suffix(".jl"), Path(ref.ref.__file__).with_suffix(".jl"),
                  ROOT/"scripts"/"v21_adjacent_interventions.py"])
    agenda = dict(entries=entries, counts=counts, earlier=len(seen), missed=missing, prompts=len(prompts),
                  policy="Test B directly. For all two-sided witnesses test AB and BA despite any first miss.",
                  control=False, authority=False, formal_acceptance=False)
    protocol = dict(answers=pin, parent=args.seal, code={p.name: file_digest(p) for p in files},
                    exclusions=args.exclusions_seal, agenda=digest(agenda),
                    archive=old["archive"], arc_agi=old["arc_agi"], arcengine=old["arcengine"])
    return agenda, protocol, traces, seen


def score(stage, e, response):
    picture = inv.Picture(response["frame"][-1])
    require(list(picture.shape) == e["shape"], "shape changed")
    actual = lessons.source.cells(picture, e["mark"])
    w = e["witness"]
    offered = {}
    if stage == "B":
        offered["plain"] = e["direct"]
        if w is not None:
            offered["inverse"] = w["reverse"]
    elif stage == "AB":
        offered.update(plain=w["ordinary"], inverse=w["returned"])
    else:
        require(stage == "BA", "unknown order")
        offered["inverse"] = w["restored"]
    count = Counter(probes=1)
    for key, pred in offered.items():
        count[key+("_unknown" if pred is None else "_right" if pred == actual else "_wrong")] += 1
        if pred is not None:
            count[key+"_distance"] += len(set(actual) ^ set(pred))
    if w is not None and "plain" in offered and offered["plain"] is not None:
        if offered["plain"] != offered["inverse"]:
            count["distinguished"] += 1
            count["inverse_only"] += int(actual == offered["inverse"])
            count["plain_only"] += int(actual == offered["plain"])
    if stage != "B":
        count["restored_target"] += int(actual == e["origin"])
        count["restored_frame"] += int(picture.seal == e["frame"])
    return dict(counts=count, observed=actual, after=picture.seal)


def run(args):
    agenda, protocol, traces, seen = derive(args)
    root = args.out
    plan, reg = root/"agenda.json", root/"protocol.json"
    entries = agenda["entries"]
    if args.mode == "plan":
        root.mkdir(parents=True, exist_ok=False)
        save(plan, agenda)
        save(reg, protocol)
        print(agenda["counts"], len(entries), agenda["earlier"], file_digest(reg))
        return
    pin = file_digest(reg)
    require(json.loads(reg.read_bytes()) == protocol and json.loads(plan.read_bytes()) == agenda,
            "different experiment")
    if args.mode == "collect":
        require(args.bundle is not None, "offline bundle required")
    reports, follow, terminal = [], {}, {}
    totals, first = {}, {}
    for stage in ("B", "AB", "BA"):
        order, queries = [], []
        for e in entries:
            i = e["id"]
            if stage != "B" and e["witness"] is None:
                continue
            t = traces[tuple(e["key"][:2])]
            records = t if stage == "AB" else t[:-1]
            command = e["command"]
            if stage == "BA":
                if i not in follow:
                    reports.append(dict(id=i, stage=stage, status="no_continuation"))
                    continue
                records = [*records, dict(action=e["command"], response=follow[i])]
                command = e["original"]
            before = records[-1]["response"]
            if command[0] not in before["available_actions"]:
                reports.append(dict(id=i, stage=stage, status="unavailable"))
                continue
            key = (inv.Picture(before["frame"][-1]).seal, *command)
            queries.append(dict(id=i, key=list(key), first=key not in seen))
            seen.add(key)
            order.append((dict(id=i, command=command), e["game"], records))
        if not order:
            continue
        dest = root/stage
        frozen = dict(protocol=pin, stage=stage, prefix=digest(reports), planned=queries)
        if args.mode == "collect":
            dest.mkdir()
            forks.collect_arms(dest, args.bundle, frozen, order)
        seal, end, proofs, replies = forks.inspect_arms(dest, frozen, order, len(order))
        totals[stage], first[stage] = Counter(), Counter()
        for test in queries:
            i = test["id"]
            proof = proofs[i]
            record = dict(id=i, stage=stage, status=proof["status"], proof=proof, first=test["first"],
                          frozen=seal, closed=file_digest(end))
            if proof["status"] == "aligned":
                record.update(score(stage, entries[i], replies[i]))
                totals[stage].update(record["counts"])
                if test["first"]:
                    first[stage].update(record["counts"])
                if stage == "B":
                    follow[i] = replies[i]
                else:
                    terminal[i, stage] = record
            reports.append(record)
    pairs = Counter()
    for e in entries:
        i = e["id"]
        if (i, "AB") in terminal and (i, "BA") in terminal:
            a, b = terminal[i, "AB"], terminal[i, "BA"]
            pairs["both"] += 1
            pairs["same_frame"] += int(a["after"] == b["after"])
            pairs["both_restore"] += int(a["observed"] == b["observed"] == e["origin"])
    result = dict(reports=reports, totals=totals, first=first, pairs=pairs, protocol=pin, formal_acceptance=False,
                  control=False, authority=False)
    require(file_digest(reg) == pin and json.loads(plan.read_bytes()) == agenda and derive(args)[1] == protocol,
            "changed evidence")
    if args.mode == "collect":
        save(root/"results.json", result)
    else:
        require(json.loads((root/"results.json").read_bytes()) == result, "unverified reversal")
    print(dict(totals))
    print(dict(first))
    print(dict(pairs))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=("plan", "collect", "inspect"))
    cli.add_argument("root", type=Path)
    cli.add_argument("seal")
    for name in ("site", "followup", "intervals", "exclusions"):
        cli.add_argument(name, type=Path)
    cli.add_argument("exclusions_seal")
    cli.add_argument("answers", type=Path)
    cli.add_argument("out", type=Path)
    cli.add_argument("--bundle", type=Path)
    args = cli.parse_args()
    require(not args.out.resolve().is_relative_to(ROOT), "external output required")
    run(args)


if __name__ == "__main__":
    main()
