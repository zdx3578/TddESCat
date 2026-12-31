"""Compare independent executions and enumerate the complete small integer layer."""
from argparse import ArgumentParser
from copy import deepcopy
from itertools import accumulate, product
import json
from operator import add, floordiv, mul
from pathlib import Path
from time import perf_counter_ns

from scripts.v22_finite_discovery import rebuild
from scripts.v22_operational import digest, require

ARITHMETIC = {"plus": add, "times": mul, "quotient": floordiv}


def exhaustive(values, bound):
    # No interval arithmetic or learned projection used by this oracle.
    if len(set(values)) == 1:
        return [dict(goal=1, port=0, word=[], args=[values[0]], answer=values[0])], [0, 0]
    trace = list(accumulate(values))
    sources = [list(range(1, len(values)+2)), [0]+trace]
    for radius in range(1, bound+1):
        for size in range(4):
            layer = []
            for goal, target in enumerate([values, trace], 1):
                for slot, inputs in enumerate(sources, 1):
                    for word in product(ARITHMETIC, repeat=size):
                        ranges = [range(1 if op == "plus" else 2, radius+1) for op in word]
                        for parameters in product(*ranges):
                            if max(parameters, default=1) != radius:
                                continue
                            transforms = [(ARITHMETIC[op], c) for op, c in zip(word, parameters, strict=True)]

                            def prediction(x):
                                for operation, k in transforms:
                                    x = operation(x, k)
                                return x

                            if all(prediction(x) == y for x, y in zip(inputs[:-1], target, strict=True)):
                                answer = prediction(inputs[-1]) - (trace[-1] if goal == 2 else 0)
                                layer.append(dict(goal=goal, port=slot, word=word, args=parameters, answer=answer))
            if layer:
                return layer, [radius, size]
    return [], []


def verify(row, *, direct=False):
    blocks = row["blocks"]
    answer = rebuild(blocks, extent=row["extent"], frame=row["frame"], budget=row["budget"])
    require(digest(answer) == digest(row["result"]), "integer, guard, order or certificate drift")
    cert = answer["certificate"]
    if direct and (cert["layer"] or cert["reason"] == "integer"):
        lengths = list(map(len, blocks))
        bound = max(2*len(blocks), max(lengths))
        if cert["layer"]:
            bound = max(1, cert["layer"][0])
        if bound <= 12:
            terms, layer = exhaustive(lengths, bound)
            require(layer == cert["layer"] and sorted(map(digest, cert["terms"])) == sorted(map(digest, terms)),
                    "missing a tied solution or earlier layer")
            return True
    return False


def audit(rows):
    start = perf_counter_ns()
    checked = sum(verify(row, direct=True) for row in rows)
    faults = []
    for field in ("input", "orders", "guards", "output", "terms", "charged", "layer"):
        altered = deepcopy(rows[0])
        altered["result"]["certificate"][field] = None
        try:
            verify(altered)
        except ValueError:
            faults.append(field)
    require(len(faults) == 7 and checked >= 10, "unverified removal")
    return dict(cases=len(rows), exhaustive=checked, rejected=faults, elapsed_ns=perf_counter_ns()-start)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--issued", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(audit([json.loads(line) for line in args.issued.read_text().splitlines()])))
