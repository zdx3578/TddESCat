"""Recompute the disagreements before dispatch. Probe only actions not seen on that image."""
import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
import gzip
from importlib.metadata import version
import json
from pathlib import Path

from scripts.v21_capture_identity import ROOT, file_digest
from scripts.v21_collect import save
from scripts.v22_operational import digest, require
from tests.bench import v22_guard_forks as forks
from tests.bench import v22_inverse_reads as inv


class Questions:
    def __init__(self):
        self.rows = defaultdict(list)
        self.asked = defaultdict(set)
        self.cache = {}

    def observe(self, command, frame, targets, event, after):
        require(inv.legal(command) and frame.shape == after.shape, "broken trial history")
        key = tuple(command)
        seen = set()
        for n, value in targets:
            frame.at(n)
            require(n not in seen and type(value) is int and 0 <= value <= 255, "bad prior request")
            seen.add(n)
            old = frame.pixels[n-1]
            if old != value:
                self.asked[key, old, value].add(n)
        self.rows[key].append(inv.Occurrence(event, frame, after))
        for k in [k for k in self.cache if k[0] == key]:
            del self.cache[k]

    def model(self, key):
        cmd, old, target = key
        rows = self.rows[cmd]
        test = inv.Distinction(old, target).fit(rows)
        if test.third or not test.rechecked or not test.domain:
            return None
        yes = no = 0
        for r in rows:
            yes |= r.before.role(old) & r.after.role(target)
            no |= r.before.role(old) & r.after.role(old)
        return None if yes & no else (test, yes, no)

    def offers(self, frame):
        # Both answers must be determined on the observation. In particular
        # an unseen cell is not negative evidence for a fixed set.
        for key in sorted(self.asked):
            if key not in self.cache:
                self.cache[key] = self.model(key)
            if self.cache[key] is None:
                continue
            cmd, old, target = key
            test, yes, no = self.cache[key]
            current = frame.role(old)
            unknown = (current & ~(yes | no)).bit_count()
            outside = ambiguous = 0
            predictions = []
            for bit in inv.indices(current & (yes | no)):
                n = frame.site(bit)
                value = test.query(frame, n)
                if value == "outside":
                    outside += 1
                    continue
                if value == "ambiguous":
                    ambiguous += 1
                    continue
                require(value in ("agrees", "restore"), "unsupported relative prediction")
                fixed = target if yes >> bit & 1 else old
                relative = target if value == "agrees" else old
                predictions.append([n, fixed, relative, int(n in self.asked[key])])
            if any(a != b for n, a, b, _ in predictions):
                yield dict(command=list(cmd), prior=old, target=target, predictions=predictions,
                           unsupported=unknown, outside=outside, ambiguous=ambiguous,
                           positive=yes.bit_count(), offsets=[list(z) for z in inv.offset_list(test.domain, frame)],
                           teachers=[r.event for r in self.rows[cmd]])


def scan(game, horizon, seal, actions, native, answers, offset, seen, counts):
    review = Questions()
    path, prior, frame = digest([game]), None, None
    number = 0
    for i, item in enumerate(actions):
        src = next(native)
        if src["op"] == "start":
            require(item["action"] == [0, -1, -1] and src["game"] == game
                    and src["frame"] == item["response"]["frame"][-1], "different reset")
            review = Questions()
            frame = inv.Picture(src["frame"])
        else:
            require(src["op"] == "issue" and frame is not None, "unknown operation")
            number += 1
            trials = list(review.offers(frame))
            require(digest(next(answers)) == digest(dict(step=offset+number, trials=trials)),
                    "missing or wrong Julia trial catalogue")
            grouped = defaultdict(list)
            for trial in trials:
                cmd = tuple(trial["command"])
                if prior["state"] == "NOT_FINISHED" and cmd[0] in prior["available_actions"]:
                    grouped[cmd].append(trial)
                else:
                    counts["unavailable_roles"] += 1
            # Opening the signed order can only exclude its own command.
            paid = src["command"]
            require(paid == item["action"] and paid[0] in prior["available_actions"], "replaced dispatch")
            seen.add((frame.seal, *paid))
            counts["steps"] += 1
            for cmd, roles in grouped.items():
                if list(cmd) == paid:
                    counts["same_command"] += 1
                    continue
                points = [p[0] for r in roles for p in r["predictions"]]
                require(len(set(points)) == len(points), "overlapping role claims")
                yield dict(game=game, horizon=horizon, index=i, number=number, prefix=path,
                           command=list(cmd), paid=paid, frame=frame.seal, roles=roles)
            close, data = next(native), item["response"]
            event = digest([seal, i])
            continuous = (paid[0] != 7 and not data["full_reset"] and
                          prior["levels_completed"] == data["levels_completed"] and
                          prior["state"] == data["state"] == "NOT_FINISHED")
            require(close["op"] == "close" and close["event"] == event and close["frame"] == data["frame"][-1]
                    and close["continuous"] is continuous, "changed teacher or trajectory")
            after = inv.Picture(close["frame"])
            if continuous:
                review.observe(paid, frame, src["targets"], event, after)
            else:
                review = Questions()
            frame = after
        prior = item["response"]
        path = digest([path, item["action"], prior])
    require(number == horizon, "incomplete prefix population")


def schedule(candidates, seen):
    # This post-filter has no input from the model or any result of a
    # proposed action. It can only remove known photographs and repetitions.
    selected, keys, contexts = [], set(), set()
    counts = Counter()
    for t in candidates:
        key = (t["frame"], *t["command"])
        context = (t["game"], t["prefix"], *t["command"])
        if key in seen:
            counts["seen_input"] += 1
            continue
        if context in contexts:
            counts["repeat_prefix"] += 1
            continue
        selected.append(dict(t, first=key not in keys))
        keys.add(key)
        contexts.add(context)
    counts.update(inputs=len(keys), candidates=len(candidates), probes=len(selected))
    return selected, counts


def derive(long, short, parents):
    sources = list(forks.sources(long, short))
    counts, candidates, earlier, pins = Counter(), [], set(), {}
    for horizon, directory, answer in parents:
        frozen, summary = directory/"frozen.json", directory/"summary.json"
        inputs, index = (json.loads(p.read_bytes()) for p in (frozen, summary))
        catalog = {g: s for g, n, p, s in sources if n == horizon}
        require(index["registration"] == file_digest(frozen) and inputs["horizon"] == horizon
                and inputs["sources"] == catalog and inputs["control"] is False
                and inputs["scope"] == "issued_terminal_sites" and len(catalog) == 25, "wrong study")
        data = directory/"native.jsonl.gz"
        pinned = {p: file_digest(p) for p in (summary, frozen, answer, data)}
        require(pinned[data] == index["outputs"][data.name], "changed original observations")
        pins[str(horizon)] = {p.name: v for p, v in pinned.items()}
        with ExitStack() as stack:
            native = iter(map(json.loads, stack.enter_context(gzip.open(data))))
            checked = iter(map(json.loads, stack.enter_context(answer.open("rb"))))
            offset = 0
            for game, n, path, seal in sources:
                if n != horizon:
                    continue
                candidates.extend(scan(game, n, seal, forks.records(path, n, seal), native, checked,
                                       offset, earlier, counts))
                offset += horizon
            require(next(native, None) is None and next(checked, None) is None and
                    offset == index["totals"]["events"], "trailing order or decision")
        require(all(file_digest(p) == h for p, h in pinned.items()), "changed sources")
    require(set(pins) == {"50", "300"} and len(parents) == 2, "both horizons required")
    tests, cut = schedule(candidates, earlier)
    counts.update(cut)
    return dict(inputs=pins, counts=dict(counts), seen=len(earlier), entries=tests,
                policy="two determined opposing answers; one fresh command per distinct prefix",
                authority=False, formal_acceptance=False)


def prefixes(value, long, short):
    plans = defaultdict(list)
    for i, row in enumerate(value["entries"]):
        plans[row["game"], row["horizon"]].append((i, row))
    for game, n, path, seal in forks.sources(long, short):
        if (game, n) not in plans:
            continue
        rows = list(forks.records(path, n, seal))
        chain = [digest([game])]
        for r in rows:
            chain.append(digest([chain[-1], r["action"], r["response"]]))
        for i, r in plans[game, n]:
            k, cmd = r["index"], r["command"]
            require(0 < k < len(rows) and r["prefix"] == chain[k] and cmd != rows[k]["action"]
                    and inv.legal(cmd) and cmd[0] in rows[k-1]["response"]["available_actions"]
                    and r["frame"] == inv.Picture(rows[k-1]["response"]["frame"][-1]).seal
                    and any(item["action"] == cmd for item in rows[:k]), "unavailable probe")
            yield dict(id=i, command=cmd), game, rows[:k]


def payment(entry, proof, reply):
    measured = Counter(probes=1)
    measured[proof["status"]] += 1
    rows = []
    if proof["status"] != "aligned":
        return measured, rows
    actual = inv.Picture(reply["frame"][-1])
    require(proof["receipt"] == digest(reply), "foreign physical receipt")
    seen = set()
    for pair in entry["roles"]:
        require(pair["command"] == entry["command"], "foreign command")
        a, b = pair["prior"], pair["target"]
        measured.update(unsupported=pair["unsupported"], ambiguous=pair["ambiguous"], outside=pair["outside"])
        for n, fixed, relative, issued in pair["predictions"]:
            actual.at(n)
            require(n not in seen and fixed in (a, b) and relative in (a, b), "overlapping position")
            seen.add(n)
            value = actual.pixels[n-1]
            measured["positions"] += 1
            measured["fixed_correct"] += int(fixed == value)
            measured["relative_correct"] += int(relative == value)
            if fixed == relative:
                measured["agreement_correct" if fixed == value else "agreement_wrong"] += 1
                continue
            winner = "relative" if relative == value else "fixed" if fixed == value else "neither"
            measured[winner] += 1
            measured[("requested_" if issued else "other_")+winner] += 1
            measured[("single_" if pair["positive"] == 1 else "multiple_")+winner] += 1
            measured[("restore_" if relative == a else "change_")+winner] += 1
            rows.append(dict(site=n, prior=a, target=b, fixed=fixed, relative=relative, requested=bool(issued),
                             actual=value, result=winner))
    require(rows, "empty disagreement")
    measured["disagreements"] = len(rows)
    for mode in ("fixed", "relative"):
        measured[mode+"_all"] = int(measured[mode] == len(rows))
    measured["mixed"] = int(bool(measured["fixed"] and measured["relative"]))
    return measured, rows


def inspect(out, meta, entries, cases):
    seal, end, proofs, replies = forks.inspect_arms(out, meta, cases, len(entries))
    games, commands = defaultdict(Counter), defaultdict(Counter)
    totals, first, reports = Counter(), Counter(), []
    for i, entry in enumerate(entries):
        receipt, reply = proofs[i], replies[i]
        k, rows = payment(entry, receipt, reply)
        totals.update(k)
        games[entry["game"]].update(k)
        commands[entry["command"][0]].update(k)
        if entry["first"]:
            first.update(k)
        reports.append(dict(id=i, proof=receipt, disagreements=rows, counts=k))
    largest = max(games, key=lambda g: games[g]["relative"]-games[g]["fixed"])
    remaining = totals.copy()
    remaining.subtract(games[largest])
    save(out/"results.json", dict(seal=seal, closed=file_digest(end), totals=totals,
                                 largest=largest, without_largest=remaining, first=first,
                                 games=dict(games), commands=dict(commands), reports=reports,
                                 authority=False, formal_acceptance=False))
    print(totals)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("collect", "inspect"))
    for name in ("long", "short", "out", "long_run", "short_run", "long_answers", "short_answers"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--bundle", type=Path)
    args = parser.parse_args()
    root = args.out.resolve()
    require(not root.is_relative_to(ROOT), "results must be outside the source tree")
    parents = [(50, args.short_run, args.short_answers), (300, args.long_run, args.long_answers)]
    derived = derive(args.long, args.short, parents)
    entries = derived["entries"]
    require(entries, "no distinguishable public opportunity")
    cases = prefixes(derived, args.long, args.short)
    index = root/"discovery.json"
    if args.mode == "collect":
        require(args.bundle is not None, "missing offline bundle")
        root.mkdir(parents=True, exist_ok=False)
        save(index, derived)
    require(digest(json.loads(index.read_bytes())) == digest(derived), "replaced frozen predictions")
    bench = Path(__file__).parent
    files = [Path(__file__), Path(__file__).with_suffix(".jl"), Path(inv.__file__), Path(forks.__file__),
             bench/"v22_inverse_sites.jl", bench/"v22_inverse_reads.jl",
             ROOT/"scripts"/"v21_adjacent_interventions.py"]
    meta = dict(discovery=file_digest(index), archive=file_digest(forks.PINS),
                arc_agi=version("arc-agi"), arcengine=version("arcengine"),
                code={p.name: file_digest(p) for p in files}, scope="opposing site and relative predictions on unseen input-command pairs",
                control=False, authority=False, formal_acceptance=False)
    print(derived["counts"], derived["seen"], meta["discovery"], flush=True)
    if args.mode == "collect":
        forks.collect_arms(root, args.bundle, meta, cases)
    else:
        inspect(root, meta, entries, cases)
    require(file_digest(index) == meta["discovery"] and all(file_digest(p) == meta["code"][p.name] for p in files),
            "changed evidence or checks during intervention")


if __name__ == "__main__":
    main()
