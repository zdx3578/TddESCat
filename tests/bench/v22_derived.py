"""Recover every derived program, answer and withdrawal from its original definitions."""
import argparse
from collections import defaultdict
from itertools import chain
import json
from pathlib import Path
import sys
from time import monotonic_ns

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/"python/src"), str(ROOT), str(ROOT/"scripts")]

from scripts.v22_operational import digest, require
from tests.bench.v22_partition_audit import canonical, kernel
from tests.bench.v22_reader_audit import frozen, question_matrix, run, words
from tests.bench.v22_task_cut import recover


def role(op):
    # Only instructions with identical argument/result types can be
    # parameters in the reader grammar. This list is verifier-owned.
    if op in (4, 5, 6, 7):
        return "cost"
    if op in (10, 11, 14, 15, 17):
        return "project"
    return op


def shape(program):
    return tuple((role(op), a, b) for op, a, b in program)


def derive(talk, programs, roots):
    body = []
    for graph in programs:
        body.extend([[len(graph)], list(chain.from_iterable(graph))])
    for causes in roots:
        body.extend([[len(causes)], causes])
    raw = iter(talk(21, len(programs), "derive", body))
    generation, n = next(raw), next(raw)
    expected = defaultdict(list)
    for i, code in enumerate(programs, 1):
        expected[shape(code)].append(i)
    require(len(expected) == n and generation > 0, "incorrect template count")
    families = []
    for pattern, indices in expected.items():
        size, length, parameters, distinct = (next(raw) for _ in range(4))
        require((size, length) == (len(indices), len(pattern)) and [next(raw) for _ in indices] == indices,
                "lost defining instances")
        abstract = [tuple(next(raw) for _ in range(3)) for _ in range(length)]
        values = [[next(raw) for _ in range(parameters)] for _ in indices]
        require(len({tuple(v) for v in values}) == distinct, "duplicate programs promoted")
        variables = {}
        for j, (op, a, b) in enumerate(abstract):
            column = tuple(programs[i-1][j][0] for i in indices)
            tag = column[0] if len(set(column)) == 1 else variables.setdefault(column, -len(variables)-1)
            require(op == tag and (a, b) == pattern[j][1:], "non-minimal parameter or edge")
        require(len(variables) == parameters, "unbound parameter")
        for i, assignment in zip(indices, values, strict=True):
            original = [tuple(j) for j in programs[i-1]]
            concrete = [(assignment[-op-1] if op < 0 else op, a, b) for op, a, b in abstract]
            require(concrete == original, "lost correlated binding")
        families.append(dict(providers=indices, template=abstract, parameters=parameters,
                             bindings=values, distinct_definitions=distinct))
    require(next(raw, None) is None, "trailing template data")
    return generation, families


def union_size(programs):
    nodes = set()
    for graph in programs:
        expressions = [None]
        for op, a, b in graph:
            expressions.append((op, expressions[a], expressions[b]))
            nodes.add(expressions[-1])
    return len(nodes)


def consume(talk, generation, requested, programs, queries):
    require(all(set(q) <= {"members", "click", "before"} for q in queries), "posterior binding")
    # Use the same pre-action serialization as an ordinary program.
    groups, data = question_matrix(queries)
    body = [[generation, groups, len(requested)], requested, *data]
    raw = iter(talk(22, len(queries), "consume", body))
    version, n, unique, total, used = (next(raw) for _ in range(5))
    concrete = [programs[k-1] for k in requested]
    mapping = canonical((tuple(map(tuple, q["members"])), tuple(q["click"])) for q in queries)
    require((version, n, unique, total, used) == (generation, len(requested), max(mapping),
                                                 sum(map(len, concrete)), union_size(concrete)),
            "missing dependency or hidden expansion")
    require(tuple(next(raw) for _ in queries) == mapping and [next(raw) for _ in requested] == requested,
            "changed origin or supplier")
    outputs = [[tuple(next(raw) for _ in range(next(raw))) for _ in requested] for _ in range(unique)]
    require(next(raw, None) is None, "trailing rebound results")
    columns = [tuple(outputs[k-1][j] for k in mapping) for j in range(n)]
    return columns, dict(expanded=total*len(queries), executed=used*unique, requested=n,
                         questions=len(queries), unique=unique, shared_nodes=used)


def retire(talk, generation, removed):
    version, n, *lost = talk(23, len(removed), "retire", [[generation], removed])
    require(version == generation and n == len(lost), "wrong revocation response")
    return lost


def exercise(ask, metrics):
    cut = recover()
    model = frozen(ask, cut["train"]["rows"])
    sufficient = [q for q in model["recipes"] if q["sufficient"]]
    questions = [{k: v for k, v in q.items() if k != "answer"} for q in cut["historical"]]
    codes = [q["code"] for q in sufficient]
    # Distinct supports are injected only for the revocation check below.
    # The real definitions all depend on the same training experiment.
    roots = [[1] for _ in codes]

    def snapshot():
        return dict(**{k: metrics[k] for k in ("sent", "received", "runtime_ns")}, wall_ns=monotonic_ns())

    def elapsed(mark):
        return {k: v-mark[k] for k, v in snapshot().items()}

    mark = snapshot()
    ordinary = [run(ask, code, questions) for code in codes]
    solo = elapsed(mark)
    mark = snapshot()
    generation, templates = derive(ask, codes, roots)
    construction = elapsed(mark)
    requested = list(range(1, len(codes)+1))
    mark = snapshot()
    actual, cost = consume(ask, generation, requested, codes, questions)
    shared = elapsed(mark)
    require(actual == ordinary and all(value == words(questions, q["key"])
                                       for q, value in zip(sufficient, actual, strict=True)), "unequal outputs")
    require(cost["executed"] < cost["expanded"] and any(t["parameters"] for t in templates),
            "no reusable subprogram")
    for ids in ([len(codes)], [2, 1], requested[::-1]):
        subset, _ = consume(ask, generation, ids, codes, questions+questions)
        require(subset == [ordinary[i-1]*2 for i in ids], "widened purpose or lost source")
    require(retire(ask, generation, [1]) == requested and retire(ask, generation, [1]) == [],
            "withdrawing original source failed")
    probe = [codes[0], codes[0], codes[-1]]
    second, injected = derive(ask, probe, [[1], [2], [1, 3]])
    require(second == generation+1 and retire(ask, second, [1]) == [1, 3], "bad descendant withdrawal")
    survivor, _ = consume(ask, second, [2], probe, questions)
    require(survivor == ordinary[:1], "independent justification lost")
    require(retire(ask, second, [2]) == [2], "last surviving source not revoked")
    return dict(definitions=[r["definition"] for r in sufficient], families=templates, original=solo,
                construction=construction, shared=shared, cost=cost, concrete=digest(actual),
                withdrawal=dict(injected=injected, retired=[1, 3], independent=[2], last=[2]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("settings", type=Path)
    args = parser.parse_args()
    with kernel(args.settings) as (ask, metrics):
        result = exercise(ask, metrics)
    print(json.dumps(dict(result=result, metrics=metrics), indent=2))
