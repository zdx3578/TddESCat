"""Withdraw and restore edges in the audited finite graph. No extra game actions."""
import argparse
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from random import Random
import subprocess

if __package__:
    from .v21_inverse_review import digest, require, save
else:
    from v21_inverse_review import digest, require, save


def evidence(plans, audit):
    with gzip.open(plans) as stream:
        source = json.load(stream)
    report = json.loads(audit.read_bytes())
    require(report["inputs"]["seal"] == digest(plans), "different plans")
    graph = source["studies"]["joint"]["graph"]
    targets, states = set(graph["targets"]), graph["states"]
    probes = source["plans"]["held"]
    ids = {s: i+1 for i, s in enumerate(sorted({p["state"] for p in probes}))}
    table, attrs = {i: [None]*len(graph["moves"]) for i in ids.values()}, {}
    for trial, s, key, dest, _, _ in report["holding"]["trace"]:
        covered, = set(states[s]) & targets
        target = -1 if covered not in states[dest] else 0 if targets == set(states[dest]) else ids[dest]
        i = ids[s]
        require((i, key) not in attrs and (s, key) == (probes[trial]["state"], probes[trial]["choice"]),
                "wrong branch binding")
        table[i][key] = target
        attrs[i, key] = probes[trial]["attrs"]
    require(len(attrs) == len(ids)*len(graph["moves"]), "incomplete intervention graph")
    return table, attrs


def edits(table):
    order = [(s, k, t) for s, row in table.items() for k, t in enumerate(row)]
    for seed in (1, 7, 11):
        random = Random(seed)
        random.shuffle(order)
        for s, k, _ in order:
            yield s, k, -2
        random.shuffle(order)
        yield from order


def wire(table, attrs):
    items = [[len(table), len(table[1])], *table.values()]
    items.extend(map(int, attrs[key]) for key in sorted(attrs))
    items.extend([s, k+1, t] for s, k, t in edits(table))
    return "".join(" ".join(map(str, row))+"\n" for row in items).encode()


def recompute(table, attrs):
    """Read the current relation alone, without the incremental cache."""
    incoming = defaultdict(set)
    for s, row in table.items():
        for t in row:
            incoming[t].add(s)

    def backward(root):
        distances, queue = {root: 0}, [root]
        for t in queue:
            for s in incoming[t]:
                if s not in distances:
                    distances[s] = distances[t]+1
                    queue.append(s)
        return distances

    steps = backward(0)
    pending = set(backward(-2)) - {-2}
    best = {(s, k) for s, row in table.items() for k, t in enumerate(row)
            if t in steps and steps[t]+1 == steps.get(s)}
    masks = [sum(1 << k for k in range(len(row)) if (s, k) in best) for s, row in table.items()]
    labels, rounds = dict.fromkeys(table, 1), [1]
    while True:
        groups = defaultdict(list)
        for s, row in table.items():
            groups[tuple(labels.get(t, t) for t in row)].append(s)
        if len(groups) == rounds[-1]:
            break
        labels = {s: min(group) for group in groups.values() for s in group}
        rounds.append(len(groups))
    known = {i for i in attrs if i[0] not in pending}
    positives = known & best
    columns = [{i for i in attrs if attrs[i][k]} for k in range(4)]
    status = "no_positive"
    if positives:
        result = known.copy()
        for col in columns:
            if positives <= col:
                result.intersection_update(col)
        status = "closed" if result == positives else "conflict"
    return ([steps.get(s, -1) for s in table], masks, sorted(pending),
            {tuple(g) for g in groups.values()}, rounds, len(known), len(positives),
            [len(c & known) for c in columns], [len(c) for c in columns], status)


def check(table, attrs, output):
    rows = {s: list(row) for s, row in table.items()}
    previous = recompute(rows, attrs)
    stream = StringIO(output.decode())
    version = next(stream).strip()
    stats, first, recoveries = Counter(), None, []
    for n, (line, (s, key, to)) in enumerate(zip(stream, edits(table), strict=True), 1):
        *parts, status = line.strip().split("|")
        header, steps, masks, unknown, labels, rounds, changed, support, raw = [
            list(map(int, field.split())) for field in parts]
        number, source, action, target, examined, known, pending, positive = header
        require((n, s, key+1, to) == (number, source, action, target), "out-of-order graph update")
        rows[s][key] = to
        groups = defaultdict(list)
        for i, label in enumerate(labels, 1):
            groups[label].append(i)
        expected = recompute(rows, attrs)
        actual = (steps, masks, unknown, {tuple(g) for g in groups.values()}, rounds,
                  known, positive, support, raw, status)
        require(actual == expected and known+pending == len(attrs), f"stale graph or concept at update {n}")
        necessary = {j+1 for j in range(len(table)) if previous[0][j] != steps[j] or previous[1][j] != masks[j]}
        require(necessary <= set(changed), "predecessor change not reported")
        if support != raw and first is None:
            first = dict(update=n, known=known, unknown=pending, support=support, raw_support=raw)
        stats.update(dict(changes=1, edited_rows=len(changed), distance_labels=len(steps), examined=examined,
                          unknown_examples=pending, support_differs=int(support != raw)))
        stats[status] += 1
        previous = expected
        if n % (2*len(attrs)) == 0:
            require(rows == table, "incomplete restoration")
            recoveries.append(n)
    return dict(julia=version, stats=dict(stats), first=first, restored_at=recoveries)


def main(args):
    table, attrs = evidence(args.plans, args.audit)
    data = wire(table, attrs)
    folder = args.output
    log = folder/"output.txt.gz"
    if args.verify:
        report = json.loads((folder/"review.json").read_bytes())
        require(digest(log) == report["output"] and sha256(data).hexdigest() == report["input"],
                "different revision input or log")
        result = check(table, attrs, gzip.decompress(log.read_bytes()))
        require(result == report["result"], "corrupt revision summary")
    else:
        require(args.julia and args.source, "native Julia and ControlRelations.jl required")
        folder.mkdir()
        script = Path(__file__).with_suffix(".jl")
        source = digest(args.source)
        command = [args.julia, "--startup-file=no", "--history-file=no", "--compiled-modules=no",
                   "-O0", script, args.source.resolve(strict=True)]
        raw = subprocess.run(command, input=data, stdout=subprocess.PIPE, check=True).stdout
        log.write_bytes(gzip.compress(raw, mtime=0))
        require(source == digest(args.source), "changed production source")
        result = check(table, attrs, raw)
        save(folder/"review.json", dict(input=sha256(data).hexdigest(), source=source, script=digest(script),
                                       output=digest(log), result=result))
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("plans", "audit", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--julia", type=Path)
    parser.add_argument("--source", type=Path)
    main(parser.parse_args())
