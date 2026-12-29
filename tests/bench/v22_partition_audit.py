"""Exhaustive reference for finite distinctions. Uses the public wire only."""
from collections import defaultdict
from contextlib import contextmanager
from hashlib import sha256
from itertools import combinations
from pathlib import Path
from time import perf_counter_ns
import argparse
import gzip
import json
import resource
import random
import subprocess
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[2]
FRONTIER = ROOT / "docs/changelog/2026-12-26-V21共同程序与参照系/evidence/frontier"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def canonical(objects):
    mapping = {}
    return tuple(mapping.setdefault(item, len(mapping)+1) for item in objects)


def powerset(width):
    for size in range(width+1):
        yield from map(frozenset, combinations(range(width), size))


def independent(columns, length):
    out = {}
    groups = defaultdict(set)
    for recipe in powerset(len(columns)):
        key = canonical(tuple(columns[j][i] for j in sorted(recipe)) for i in range(length))
        out[recipe] = key
        if not any(other < recipe for other in groups[key]):
            groups[key].add(recipe)
    return out, groups


@contextmanager
def kernel(settings, *, root=ROOT):
    sys.path.insert(0, str(root))
    try:
        from scripts.v22_protocol import PACKAGE, parse
        contract = parse((root/PACKAGE/"protocol.tsv").read_text())
    finally:
        sys.path.pop(0)
    version = str(contract.version)
    config = tomllib.loads(settings.read_text())
    binary = config["executable"]
    command = [binary, "-l", ";".join(config["package_roots"]), "-b", "-q", "-r", "-A",
               "--quitonbreak", "--alwaystrace", str(root/"gap/ActionCognition/bin/serve.g")]
    start = perf_counter_ns()
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as process:
        session = process.pid
        sequence = 0
        metrics = dict(sent=0, received=0, runtime_ns=0)

        def talk(op, length, tag, body):
            nonlocal sequence
            sequence += 1
            header = f"{version} {session} {sequence} {op} {length}\n"
            payload = header + "".join(" ".join(map(str, row))+"\n" for row in body)
            before = perf_counter_ns()
            process.stdin.write(payload)
            process.stdin.flush()
            line = process.stdout.readline()
            metrics["runtime_ns"] += perf_counter_ns()-before
            metrics["sent"] += len(payload)
            metrics["received"] += len(line)
            fields = line.split()
            require(fields[:4] == [tag, version, str(session), str(sequence)], "wrong kernel response")
            values = list(map(int, fields[4:]))
            require(values[0] == len(values)-1, "wrong answer width")
            return values[1:]

        try:
            print(version, session, "0 0 0", file=process.stdin, flush=True)
            ready = process.stdout.readline().split()
            expected = [config["versions"][k] for k in ("gap", "cap", "finsets_for_cap")]
            require(ready[:7] == ["ready", version, str(session), "0", *expected]
                    and ready[7].split(",") == list(contract.operations), "unsealed partition kernel")
            metrics["startup_ns"] = perf_counter_ns()-start
            yield talk, metrics
            print(version, session, sequence+1, "0 0", file=process.stdin, flush=True)
            process.stdin.close()
            end = process.stdout.read().split()
            require(len(end) == 6 and end[:4] == ["finished", version, str(session), str(sequence+1)]
                    and process.wait(timeout=30) == 0, "unclean kernel termination")
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=30)


def restore(answer, width, length):
    total, recipes, constructed, ledger_size = answer[:4]
    cursor = 4
    graph = {frozenset(): 1}
    for j in range(width):
        size = answer[cursor]
        edges = answer[cursor+1:cursor+1+size]
        cursor += size+1
        require(len(set(graph.values())) == size, "missing extension origin")
        graph.update({key | {j}: edges[parent-1] for key, parent in graph.items()})
    require(cursor == 4+ledger_size and len(graph) == 2**width, "incomplete paths")
    definitions = {}
    nodes = []
    for _ in range(total):
        key = tuple(answer[cursor:cursor+length])
        cursor += length
        require(key == canonical(key) and key not in definitions, "duplicate or noncanonical node")
        nodes.append(key)
        count = answer[cursor]
        cursor += 1
        minimal = set()
        for _ in range(count):
            size = answer[cursor]
            cursor += 1
            recipe = frozenset(x-1 for x in answer[cursor:cursor+size])
            require(len(recipe) == size and recipe not in minimal, "duplicate definition")
            minimal.add(recipe)
            cursor += size
        definitions[key] = minimal
    require(cursor == len(answer) and sum(map(len, definitions.values())) == recipes, "lost definitions")
    require(all(1 <= i <= total for i in graph.values()), "invalid graph reference")
    return {key: nodes[i-1] for key, i in graph.items()}, definitions, constructed


def verify_minima(answer, columns, targets, full=None):
    count, queued, pruned, nodes, requests, constructed, tested = answer[:7]
    require(0 <= pruned <= queued and int(queued > 0) <= tested <= nodes <= constructed+1 <= requests+1,
            "inconsistent expansion ledger")
    if full is None:
        full, _ = independent(columns, len(targets))
    wanted = set()
    for recipe, partition in full.items():
        assignments = {}
        if not any(k < recipe for k in wanted) and all(
                assignments.setdefault(x, t) == t for x, t in zip(partition, targets, strict=True)):
            wanted.add(recipe)
    cursor, seen = 7, set()
    for _ in range(count):
        size = answer[cursor]
        cursor += 1
        indices = [v-1 for v in answer[cursor:cursor+size]]
        cursor += size
        recipe = frozenset(indices)
        require(recipe in wanted and recipe not in seen and len(recipe) == size, "invalid minimal definition")
        seen.add(recipe)
        for j in indices:
            a, b = (v-1 for v in answer[cursor:cursor+2])
            cursor += 2
            require(0 <= a < b < len(targets) and targets[a] != targets[b] and
                    {k for k in recipe if columns[k][a] != columns[k][b]} == {j}, "invalid deletion witness")
    require(cursor == len(answer) and seen == wanted, "incomplete minimal explanations")
    return dict(solutions=count, queued=queued, pruned=pruned, nodes=nodes, constructed=constructed,
                checked=tested, calls=requests)


def review(path, talk):
    src = json.loads(gzip.decompress(path.read_bytes()))
    rows = src["vectors"]
    columns = [canonical(json.dumps(entry, sort_keys=True) for entry in c) for c in zip(*rows, strict=True)]
    origins = [item[0] for _, item in src["edges"]]
    require(set(origins) == set(range(len(rows))), "missing original binding")
    start = perf_counter_ns()
    full, minimal = independent(columns, len(rows))
    reference_ns = perf_counter_ns()-start
    body = [[len(columns)], *columns]
    start = perf_counter_ns()
    raw = talk(10, len(rows), "partitions", body)
    elapsed = perf_counter_ns()-start
    start = perf_counter_ns()
    restored, definitions, constructed = restore(raw, len(columns), len(rows))
    require(restored == full and definitions == minimal, "shared graph differs from exhaustive projection")
    for recipe, key in restored.items():
        require(all(full[recipe][i] == key[i] for i in origins), "original binding order lost")
    targets = full[frozenset(range(len(columns)))]
    verification_ns = perf_counter_ns()-start
    search = verify_minima(talk(9, len(rows), "minima", [body[0], [0, 1, 0], targets, *columns]), columns, targets, full)
    return dict(source=sha256(path.read_bytes()).hexdigest(), rows=len(rows), bindings=len(origins),
                subsets=len(full), distinct=len(definitions), minimal=sum(map(len, definitions.values())),
                constructed=constructed, exhaustive_ns=reference_ns, graph_and_transport_ns=elapsed,
                recheck_ns=verification_ns, search=search)


def verify_updates(talk, stats):
    rng = random.Random(220102)
    counters = {side: dict(sent=0, received=0, runtime_ns=0, checked=0, constructed=0)
                for side in ("incremental", "fresh")}
    samples = 0
    for w in range(7):
        for scenario in range(6):
            size = 20
            # Repeated inputs, hidden conflicts, redundant axes, ties, empty languages.
            columns = [canonical(rng.randrange(1+(j % 4)) for _ in range(size)) for j in range(w)]
            targets = canonical((rng.randrange(3) if scenario % 2 else
                                 tuple(col[i] for col in columns[scenario::2])) for i in range(size))
            if w > 1 and scenario == 1:
                columns[0] = columns[-1]
            for version in range(1, size+1):
                n = version
                prefix = [col[:n] for col in columns]
                y = targets[:n]
                full, _ = independent(prefix, n)
                for name, row, head in (("incremental", 1, [1, n, int(n > 1)]),
                                        ("fresh", n, [0, 1, 0])):
                    before = stats.copy()
                    out = talk(9, row, "minima", [[w], head, y[-row:], *(c[-row:] for c in prefix)])
                    result = verify_minima(out, prefix, y, full)
                    for k in counters[name]:
                        counters[name][k] += result[k] if k in result else stats[k]-before[k]
                samples += 1
    return dict(prefixes=samples, **counters)


def run(settings):
    with kernel(settings) as (talk, stats):
        samples = {name: review(FRONTIER/(name+".json.gz"), talk)
                   for name in ("initial", "extended", "withdrawn")}
        updates = verify_updates(talk, stats)
    return dict(samples=samples, updates=updates, wire=stats,
                child_maxrss_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
                verifier_maxrss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("settings", type=Path)
    print(json.dumps(run(parser.parse_args().settings), indent=2))
