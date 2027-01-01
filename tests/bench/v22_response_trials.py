"""Compare retaining, recomposing and inventing reads on a later official action."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from scripts.v21_capture_identity import ROOT, file_digest
from scripts.v21_collect import save
from scripts.v22_operational import digest, require
from tests.bench import v22_guard_forks as forks
from tests.bench import v22_inverse_reads as inv
from tests.bench import v22_member_responses as members
from tests.bench import v22_response_bundles as bundles
from tests.bench import v22_response_lessons as lessons
from tests.bench import v22_site_trials as trials


METHODS = ("fixed", "relative", "retained", "observed", "revised", "composed")


def arrival(counts):
    """Bound the first future tick without consulting any future picture."""
    n = len(counts)
    total = sum(counts)
    require(total > 0, "no observed route")
    possible = set()
    for k in range(1, n//2+1):
        if counts[k:] == counts[:-k]:
            possible.add(1+counts[-k:].index(1))
    for d in range(1, 2*n+1):
        for r in range(max(0, (total*d-d+n)//n), ((total+1)*d-1)//n+1):
            low, high, s = 0, d-1, 0
            for i, v in enumerate(counts, 1):
                s += v
                low = max(low, s*d-i*r)
                high = min(high, (s+1)*d-1-i*r)
                if low > high:
                    break
            if low <= high:
                require(r > 0, "unbounded clock")
                for phase in (low, high):
                    possible.add(((total+1)*d-phase+r-1)//r-n)
    require(possible and min(possible) > 0, "empty clock")
    return [min(possible), max(possible)]


def continuation(plan, prior, frame):
    if not plan:
        return None
    k = sum(plan["counts"])
    points = sorted([x+k*dx, y+k*dy] for x, y, dx, dy in plan["routes"])
    if len(set(map(tuple, points))) != len(points) or any(
            not (1 <= x <= frame.width and 1 <= y <= frame.height) for x, y in points):
        return None
    return dict(interval=arrival(plan["counts"]), prior=prior, extra=plan["extra"],
                sites=sorted(x+(y-1)*frame.width for x, y in points))


def shortlist(entries, replies, questions, blocked):
    used, selected, counts = set(), [], Counter()
    for i, entry in enumerate(entries):
        if i not in replies:
            counts["unverified"] += 1
            continue
        frame = inv.Picture(replies[i]["frame"][-1])
        cmd = entry["command"]
        key = (frame.seal, *cmd)
        if cmd[0] not in replies[i]["available_actions"]:
            counts["unavailable"] += 1
        elif key in blocked:
            counts["seen"] += 1
        elif key in used:
            counts["repeated"] += 1
        else:
            roles = questions[i]
            require(roles and len(roles) == len(entry["roles"]), "missing teacher or trial")
            used.add(key)
            counts["selected"] += 1
            selected.append(dict(parent=i, frame=frame.seal, game=entry["game"], prefix=entry["prefix"],
                                 receipt=digest(replies[i]), command=cmd, roles=roles))
    return selected, counts


def derive(args):
    source, runtime, blocked, items, replies = lessons.recover(args)
    questions, costs, modes = defaultdict(list), Counter(), Counter()
    julia = file_digest(args.checked)
    with args.checked.open("rb") as stream:
        for item, row in zip(items, map(json.loads, stream), strict=True):
            i, j = item["id"]
            frozen = source["entries"][i]["roles"][j]
            result = bundles.composed(item, costs)
            require(digest(row) == digest(dict(id=item["id"], lesson=item["lesson"], result=result))
                    and digest(frozen["offsets"]) == digest(result["old"]), "unverified decision")
            modes[result["mode"]] += 1
            costs["positions"] += len(result["predictions"])
            frame = inv.Picture(item["rows"][-1]["after"])
            future = continuation(result["plan"], result["prior"], frame)
            questions[i].append(dict(result, continuation=future, lesson=item["lesson"]))
    require(file_digest(args.checked) == julia, "changed independent forecasts")
    entries, counts = shortlist(source["entries"], replies, questions, blocked)
    require(entries, "empty follow-up")
    schedule = dict(entries=entries, counts=counts, previous=len(blocked), modes=modes, work=costs,
                    policy="same complete command once more on new input; preserve all unknowns",
                    methods=list(METHODS), authority=False, formal_acceptance=False)
    files = [Path(p.__file__) for p in (forks, inv, members, trials, lessons, lessons.controls, bundles)]
    files.extend([Path(__file__), Path(members.__file__).with_suffix(".jl"), ROOT/"scripts"/"v21_adjacent_interventions.py"])
    files.extend(ROOT/"julia"/"TddESCat"/"src"/f"{p}.jl" for p in
                 ("MemberResponses", "ResponseBundles", "MotionRevisions", "ResidualClocks", "GeneratedReads"))
    files.append(Path(inv.__file__).with_suffix(".jl"))
    code = {p.name: file_digest(p) for p in files}
    require(all(code[k] == runtime["code"][k] for k in code.keys() & runtime["code"].keys()),
            "different parent derivation")
    meta = dict(parent=args.seal, decisions=julia, archive=runtime["archive"],
                schedule=digest(schedule), arc_agi=runtime["arc_agi"], arcengine=runtime["arcengine"],
                code=code, scope="immediate reuse of a counterexample on a new input",
                control=False, authority=False, formal_acceptance=False)
    return schedule, meta, source, replies


def cases(schedule, source, replies, long, short):
    bindings = {e["parent"]: (j, e) for j, e in enumerate(schedule["entries"])}
    for arm, game, prefix in trials.prefixes(source, long, short):
        i = arm["id"]
        if i not in bindings:
            continue
        j, item = bindings[i]
        reply = replies[i]
        require(game == item["game"] and item["command"] == arm["command"]
                and digest(reply) == item["receipt"] and inv.Picture(reply["frame"][-1]).seal == item["frame"],
                "wrong first arm")
        yield dict(id=j, command=item["command"]), game, [*prefix, dict(action=item["command"], response=reply)]

def settle(role, frame, outcome):
    a = role["prior"]
    rows = role["predictions"]
    counts, failures = Counter(positions=len(rows)), []
    require(outcome.shape == frame.shape and [row[0] for row in rows] == [
        frame.site(bit) for bit in inv.indices(frame.role(a))], "partial new population")
    for n, *pred in rows:
        actual = outcome.pixels[n-1]
        values = dict(zip(METHODS, pred, strict=True))
        for method, v in values.items():
            require(type(v) is int and -1 <= v <= 255, "untyped response")
            counts[method+("_unknown" if v == -1 else "_right" if v == actual else "_wrong")] += 1
        delta = pred[0] != pred[1] and -1 not in pred[:2]
        if delta:
            counts["disagreements"] += 1
            for m, v in values.items():
                counts["diff_"+m+("_unknown" if v == -1 else "_right" if v == actual else "_wrong")] += 1
        v = values["composed"]
        for m, prev in list(values.items())[:-1]:
            key = m+"_vs_composed_"
            if prev == v:
                counts[key+("both_unknown" if v == -1 else "same")] += 1
            elif prev == -1:
                counts[key+("added_right" if v == actual else "added_wrong")] += 1
            elif v == -1:
                counts[key+("lost_right" if prev == actual else "lost_wrong")] += 1
            else:
                counts[key+("gain" if actual == v else "loss" if actual == prev else "neither")] += 1
        if v >= 0 and actual != v:
            failures.append([n, *pred, actual])
    result = dict(counts=counts, failures=failures, mode=role["mode"])
    plan = role["continuation"]
    if plan:
        paid = [frame.site(i) for i in inv.indices(frame.role(a) & outcome.role(plan["extra"]))]
        expected = plan["sites"] if plan["interval"][0] == 1 else []
        require(plan["interval"][0] > 1 or plan["interval"] == [1, 1], "ambiguous next forecast")
        result.update(secondary=paid, secondary_right=paid == expected)
    return result


def review(out, schedule, meta, source, replies, long, short):
    entries = schedule["entries"]
    seal, end, proofs, actual = forks.inspect_arms(out, meta, cases(schedule, source, replies, long, short),
                                                  len(entries))
    groups, games, reports, total = defaultdict(Counter), defaultdict(Counter), [], Counter()
    for i, entry in enumerate(entries):
        proof, game = proofs[i], entry["game"]
        counts, results = Counter(orders=1), []
        counts[proof["status"]] += 1
        if proof["status"] == "aligned":
            frame = inv.Picture(replies[entry["parent"]]["frame"][-1])
            after = inv.Picture(actual[i]["frame"][-1])
            for role in entry["roles"]:
                report = settle(role, frame, after)
                group = "bundle" if role["plan"] else role["mode"]
                groups[group].update(report["counts"])
                groups[group]["roles"] += 1
                counts.update(report["counts"])
                results.append(report)
        games[game].update(counts)
        total.update(counts)
        reports.append(dict(id=i, parent=entry["parent"], proof=proof, roles=results, counts=counts))
    largest = max(games, key=lambda g: games[g]["positions"])
    other = total.copy()
    other.subtract(games[largest])
    save(out/"results.json", dict(seal=seal, closed=file_digest(end), totals=total, reports=reports,
                                 games=dict(games), modes=dict(groups), largest=largest, without_largest=other,
                                 control=False, authority=False, formal_acceptance=False))
    print({k: v for k, v in total.items() if "vs_composed" not in k})


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=("plan", "collect", "inspect"))
    lessons.parent_args(cli)
    for key in ("checked", "long", "short", "out"):
        cli.add_argument(key, type=Path)
    cli.add_argument("--bundle", type=Path)
    args = cli.parse_args()
    require(not args.out.resolve().is_relative_to(ROOT), "external evidence required")
    schedule, meta, source, replies = derive(args)
    print(schedule["counts"], schedule["modes"], schedule["work"], meta["schedule"], flush=True)
    dest = args.out/"schedule.json"
    if args.mode == "plan":
        args.out.mkdir(parents=True, exist_ok=False)
        save(dest, schedule)
        save(args.out/"protocol.json", meta)
        print(file_digest(args.out/"protocol.json"), flush=True)
        return
    sealed = file_digest(args.out/"protocol.json")
    require(digest(json.loads(dest.read_bytes())) == meta["schedule"] and
            json.loads((args.out/"protocol.json").read_bytes()) == meta, "changed trial schedule")
    if args.mode == "collect":
        require(args.bundle is not None, "public bundle required")
        forks.collect_arms(args.out, args.bundle, meta, cases(schedule, source, replies, args.long, args.short))
    else:
        review(args.out, schedule, meta, source, replies, args.long, args.short)
    require(file_digest(args.out/"protocol.json") == sealed and
            digest(json.loads(dest.read_bytes())) == meta["schedule"] and
            derive(args)[1] == meta, "modified forecasts or input")


if __name__ == "__main__":
    main()
