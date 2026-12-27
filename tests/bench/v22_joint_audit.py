"""Replay disjoint public tasks through both native preimage implementations."""
import argparse
from collections import Counter
from contextlib import ExitStack
import gzip
import json
from pathlib import Path
from statistics import median
import sys
import subprocess
from time import perf_counter_ns

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.v22_operational import digest, require
from tests.bench.v22_partition_audit import ROOT, kernel

BASE = "4649dc734fd8f31249fd01ae45e28bfd3c4e3245"


def reference(access, columns):
    n = len(access)
    require(n and columns and all(len(c) == n for c in columns)
            and all(v in (1, 2) for v in access) and all(v in (1, 2, 3) for c in columns for v in c),
            "invalid finite preimage")
    active = {i for i, k in enumerate(access, 1) if k == 2}
    accepts = [{i for i in active if c[i-1] == 3} for c in columns]
    rejects = [{i for i in active if c[i-1] == 1} for c in columns]
    selected = active.intersection(*accepts)
    unknown = active.difference(*rejects) - selected
    core = []
    if active and not selected and not unknown:
        keep = set(range(len(columns)))
        for j in reversed(range(len(columns))):
            if active == set().union(*(rejects[k] for k in keep-{j})):
                keep.remove(j)
        core = [k+1 for k in sorted(keep)]
    return [len(selected), len(unknown), len(core), *sorted(selected), *sorted(unknown), *core]


def split(path):
    tasks = [[], [], []]
    seen, events = set(), set()
    counts = Counter()
    with gzip.open(path, "rb") as f:
        rows = [json.loads(line) for line in f]
    games = sorted({r["game"] for r in rows}, key=lambda g: digest(["joint-v1", g]))
    for stage in range(3):
        for r in rows:
            g, step = r["game"], r["number"]
            if games.index(g) % 3 != stage:
                continue
            identity = g, step, r["call"]
            require(identity not in events and r["uses"] and len(r["report"]) == 64, "missing or repeated source")
            events.add(identity)
            access, columns = r["access"], r["columns"]
            for use in r["uses"]:
                require(len(use["rows"])+len(use["rivals"]) == len(access)
                        and set(use["owners"]) <= set(use["rows"]) and use["owners"]
                        and set(use["obligations"]) == set(range(1, len(columns)+1)), "lost inverse binding")
            counts.update(calls=1, uses=len(r["uses"]), commands=len(access))
            key = digest([access, columns])
            if key in seen:
                continue
            seen.add(key)
            tasks[stage].append(dict(source=identity, key=key, access=access, columns=columns,
                                     expected=reference(access, columns)))
    require(all(tasks), "no isolated computation")
    return tasks, dict(counts, games=games, distinct=len(seen))


def execute(ask, task):
    access, columns = task["access"], task["columns"]
    answer = ask(5, len(access), "preimage", [[-len(columns)], access, *columns])
    require(answer == task["expected"], f"incorrect selected, unknown or ordered core in {task['source']}")


def alterations(task):
    access, columns = task["access"], task["columns"]
    # Withdraw an eligible command, silence a reading, remove a column,
    # interchange witnesses and duplicate a command under new permission.
    yield [1, *access[1:]], columns
    yield access, [[2, *columns[0][1:]], *columns[1:]]
    if len(columns) > 1:
        yield access, columns[1:]
        yield access, columns[::-1]
    yield [*access, 1], [[*c, c[0]] for c in columns]
    yield [*access, 2], [[*c, c[0]] for c in columns]


def trial(settings, path, output, parent):
    def verify_parent():
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=parent, text=True).strip()
        dirty = subprocess.check_output(["git", "status", "--porcelain", "--", "gap/ActionCognition"], cwd=parent)
        require(head == BASE and not dirty, "changed parent kernel")

    verify_parent()
    sets, population = split(path)
    output.mkdir(parents=True, exist_ok=False)
    with ExitStack() as stack:
        services = [stack.enter_context(kernel(settings, root=e)) for e in (parent.resolve(), ROOT)]
        records = []
        for phase, tasks in zip(("discovery", "review", "reuse"), sets, strict=True):
            keys = [t["key"] for t in tasks]
            source = dict(phase=phase, keys=keys, events=[t["source"] for t in tasks],
                          answers=digest([t["expected"] for t in tasks]))
            (output/(phase+".json")).write_text(json.dumps(source, indent=2))
            for ask, _ in services:
                for task in tasks[:3]:
                    execute(ask, task)
            results = [[], []]
            for run in range(4):
                for variant in ([0, 1] if run % 2 == 0 else [1, 0]):
                    ask, work = services[variant]
                    before = work.copy()
                    start = perf_counter_ns()
                    for task in tasks:
                        execute(ask, task)
                    elapsed = perf_counter_ns()-start
                    results[variant].append(dict(total_ns=elapsed, **{k: work[k]-before[k]
                                                                    for k in ("runtime_ns", "sent", "received")}))
            marginal = []
            for entries in results:
                marginal.append(median(r["total_ns"] for r in entries))
            delta = dict(phase=phase, cases=len(tasks), source=digest(source), results=results,
                         median_ns=marginal, lower=marginal[0] > marginal[1])
            records.append(delta)
            print(phase, len(tasks), marginal, flush=True)
        changed = 0
        for tasks in sets:
            for task in tasks:
                for access, columns in alterations(task):
                    changed += 1
                    execute(services[1][0], dict(task, access=access, columns=columns,
                                                expected=reference(access, columns)))
        metrics = [dict(x) for _, x in services]
    verify_parent()
    report = dict(corpus=population, records=records, altered=changed, metrics=metrics,
                  parent=BASE, control=False)
    (output/"verification.json").write_text(json.dumps(report, indent=2))
    print("checked", changed, "changes")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("settings", type=Path)
    parser.add_argument("trace", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--parent", type=Path, required=True)
    opts = parser.parse_args()
    trial(opts.settings, opts.trace, opts.output, opts.parent)
