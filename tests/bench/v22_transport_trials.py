"""Freeze a whole orbit before the first of its official commands."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from scripts.v21_capture_identity import ROOT, file_digest
from scripts.v21_collect import save
from scripts.v22_operational import require, digest
from tests.bench import v22_finite_transports as ref
from tests.bench import v22_guard_forks as forks
from tests.bench import v22_inverse_reads as inv
from tests.bench import v22_response_arrivals as arrivals
from tests.bench import v22_transport_lessons as inputs


def additional_seen(folder, seal, parent):
    path = folder/"results.json"
    paid = json.loads(path.read_bytes())
    agenda = folder/"plan.json"
    require(file_digest(path) == seal and file_digest(agenda) == paid["plan"]
            and json.loads(agenda.read_bytes())["parent"] == parent, "wrong earlier interval trial")
    seen = set()
    for r in paid["reports"]:
        if "frozen" not in r:
            continue
        stage = folder/f"step-{r['step']}"/"arms"/"frozen.json"
        require(file_digest(stage) == r["frozen"], "changed earlier interval command")
        values = [t["key"] for t in json.loads(stage.read_bytes())["trials"] if t["id"] == r["id"]]
        require(len(values) == 1, "missing interval command")
        seen.add(tuple(values[0]))
    return seen


def translate(indices, shape, delta):
    if delta is None or indices is None:
        return None
    h, w = shape
    result = []
    for n in indices:
        y, x = divmod(n-1, w)
        u, v = x+delta[0], y+delta[1]
        if not (0 <= u < w and 0 <= v < h):
            return None
        result.append(1+v*w+u)
    return result


def question(item, decision):
    src = item["rows"][-1]["after"]
    latest = decision["latest"]
    old, forecasts = src, []
    for expected in decision["steps"]:
        continued = translate(src, item["shape"], latest)
        old = translate(old, item["shape"], latest)
        forecasts.append(dict(sites=expected, unchanged=src, original=old, single=continued,
                              differs=continued is not None and expected != continued))
        src = expected
    return dict(mark=item["mark"], lesson=item["lesson"], scope=item["shape"], latest=latest,
                carriers=decision["carriers"], status=decision["cycle"], steps=forecasts)


def derive(args):
    work, replies, seen, previous = inputs.history(args)
    paid, meta, schedule, _ = previous
    seen.update(additional_seen(args.arrivals, args.arrivals_seal, args.result))
    decisions = file_digest(args.answers)
    counts, proposed = Counter(), defaultdict(list)
    with args.answers.open() as stream:
        for item, result in zip(work, map(json.loads, stream), strict=True):
            require(digest(result) == digest(ref.derive(item)), "independent transport disagrees")
            counts[result["status"]] += 1
            if result["steps"]:
                proposed[item["id"][0]].append(question(item, result))
    require(file_digest(args.answers) == decisions, "changed answers")
    entries = []
    used = set()
    for i, topics in proposed.items():
        e = schedule["entries"][i]
        cmd = e["command"]
        frame = inv.Picture(replies[i]["frame"][-1])
        key = (frame.seal, *cmd)
        if cmd[0] not in replies[i]["available_actions"]:
            counts["unavailable"] += 1
        elif key in seen or key in used:
            counts["already_seen"] += 1
        else:
            used.add(key)
            roles = {t["mark"]: t for t in topics}
            require(all(t == roles[t["mark"]] for t in topics), "ambiguous duplicate role")
            entries.append(dict(id=i, game=e["game"], command=cmd, before=frame.seal,
                                receipt=paid["reports"][i]["proof"]["receipt"],
                                roles=list(roles.values())))
    files = [Path(m.__file__) for m in (ref, inputs, inputs.base, inv, arrivals, forks)]
    src = ROOT/"julia"/"TddESCat"/"src"
    files.extend(src/(name+".jl") for name in ("FiniteTransports", "ChangeExpressions", "TddESCat"))
    files.extend([Path(__file__), Path(ref.__file__).with_suffix(".jl"),
                  ROOT/"scripts"/"v21_adjacent_interventions.py"])
    agenda = dict(counts=counts, lessons=len(work), entries=entries, earlier=len(seen),
                  policy="repeat the same full command until return, ambiguity, discontinuity or unavailability",
                  control=False, authority=False, formal_acceptance=False)
    protocol = dict(answers=decisions, parent=args.result, arrivals=args.arrivals_seal,
                    code={p.name: file_digest(p) for p in files}, agenda=digest(agenda),
                    archive=meta["archive"], arc_agi=meta["arc_agi"], arcengine=meta["arcengine"])
    return agenda, protocol, previous, seen

def settle(role, step, previous, actual):
    b = role["mark"]
    forecast = role["steps"][step-1]
    observed = inputs.cells(actual, b)
    source = inputs.cells(previous, b)
    # The open-loop predictions were recorded before step one. This
    # separate baseline uses the last *observed* support and frozen shift.
    count = Counter(questions=1, total_sites=len(actual.pixels))
    keys = ("sites", "unchanged", "original", "single")
    estimates = {k: forecast[k] for k in keys}
    estimates["persistence"] = source
    estimates["recent"] = translate(source, role["scope"], role["latest"])
    for name, reply in estimates.items():
        if reply is None:
            count[name+"_unknown"] += 1
        else:
            count[name+("_right" if reply == observed else "_wrong")] += 1
            count[name+"_mismatch"] += len(set(reply) ^ set(observed))
    if forecast["differs"]:
        count["breaks"] += 1
        count["break_right"] += int(observed == forecast["sites"])
    return dict(mark=b, observed=observed, counts=count)


def run(args):
    agenda, protocol, previous, seen = derive(args)
    root = args.out
    path, reg = root/"agenda.json", root/"protocol.json"
    entries = agenda["entries"]
    require(entries, "no discriminating transport")
    if args.mode == "plan":
        root.mkdir(parents=True, exist_ok=False)
        save(path, agenda)
        save(reg, protocol)
        print(agenda["counts"], len(entries), agenda["earlier"], file_digest(reg))
        return
    pin = file_digest(reg)
    require(json.loads(reg.read_bytes()) == protocol and json.loads(path.read_bytes()) == agenda,
            "different experiment")
    if args.mode == "collect":
        require(args.bundle is not None, "public bundle required")
    paid, _, schedule, captures = previous
    histories, active = {}, {}
    for e in entries:
        i = e["id"]
        histories[i] = arrivals.captured(args.study, schedule["entries"][i], i, paid["reports"][i]["proof"],
                                         paid["seal"], captures)
        active[i] = e
    reports = []
    total, novel = Counter(), Counter()
    step = 0
    while active:
        step += 1
        order, identity = [], []
        for i, e in active.items():
            cmd = e["command"]
            prior = histories[i][-1]["response"]
            if cmd[0] not in prior["available_actions"]:
                reports.append(dict(id=i, step=step, status="unavailable"))
                continue
            key = (inv.Picture(prior["frame"][-1]).seal, *cmd)
            identity.append(dict(id=i, key=list(key), first=key not in seen))
            seen.add(key)
            order.append((dict(id=i, command=cmd), e["game"], histories[i]))
        if not order:
            break
        dest = root/f"step-{step}"
        frozen = dict(protocol=pin, step=step, prefix=digest(reports), planned=identity)
        if args.mode == "collect":
            dest.mkdir()
            forks.collect_arms(dest, args.bundle, frozen, order)
        seal, end, proofs, replies = forks.inspect_arms(dest, frozen, order, len(order))
        remaining = {}
        for test in identity:
            i = test["id"]
            e, proof = active[i], proofs[i]
            record = dict(id=i, step=step, status=proof["status"], proof=proof, first=test["first"],
                          frozen=seal, closed=file_digest(end))
            if proof["status"] == "aligned":
                after = inv.Picture(replies[i]["frame"][-1])
                before = inv.Picture(histories[i][-1]["response"]["frame"][-1])
                require(before.shape == after.shape and all(role["scope"] == list(before.shape)
                        for role in e["roles"]), "changed scope")
                results = []
                for role in e["roles"]:
                    if len(role["steps"]) < step:
                        continue
                    result = settle(role, step, before, after)
                    total.update(result["counts"])
                    if test["first"]:
                        novel.update(result["counts"])
                    results.append(result)
                    if len(role["steps"]) > step:
                        remaining[i] = e
                record.update(roles=results)
                histories[i].append(dict(action=e["command"], response=replies[i]))
            reports.append(record)
        active = remaining
    result = dict(reports=reports, totals=total, first=novel, protocol=pin, formal_acceptance=False,
                  control=False, authority=False)
    require(file_digest(reg) == pin and json.loads(path.read_bytes()) == agenda
            and derive(args)[1] == protocol, "changed evidence")
    if args.mode == "collect":
        save(root/"results.json", result)
    else:
        require(json.loads((root/"results.json").read_bytes()) == result, "unverified cycle")
    print(dict(total))
    print(dict(novel))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=("plan", "collect", "inspect"))
    inputs.parents(cli)
    cli.add_argument("arrivals", type=Path)
    cli.add_argument("arrivals_seal")
    cli.add_argument("answers", type=Path)
    cli.add_argument("out", type=Path)
    cli.add_argument("--bundle", type=Path)
    args = cli.parse_args()
    require(not args.out.resolve().is_relative_to(ROOT), "trial output must be external")
    run(args)


if __name__ == "__main__":
    main()
