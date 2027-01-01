"""Independent evaluation only. No decoder tables from prior work are read."""
import argparse
from collections import Counter
from itertools import combinations, product
import json
from pathlib import Path

from scripts.v22_failure_algebra import Diagram, require
from tests.bench.v22_failure_sets import freeze


def comparison(row):
    return tuple(first == second for first, second in combinations(row, 2))


def assess(model, width=3):
    # Any new target needs a visible payload. At most one known class may be omitted.
    inputs = tuple(product(range(width + 2), repeat=width))
    domain = Diagram(inputs)
    outputs = []
    for entry in model["maps"]:
        sort, bits = domain.evaluate(freeze(entry["program"]))
        recovered = domain.output(bits)
        require(sort == "point" and recovered is not None, "invalid totality on fresh values")
        outputs.append(recovered)
    classes = {}
    for row in inputs:
        signature = comparison(row)
        classes.setdefault(signature, row)
    # Source positions, not class names, serve only to generate test specifications.
    choices = []
    for sample in classes.values():
        choices.append((None, *(sample.index(value) for value in dict.fromkeys(sample))))
    counter = Counter()
    for omit in product(*choices):
        policy = dict(zip(classes, omit, strict=True))
        selected = [(index, row[policy[comparison(row)]]) for index, row in enumerate(inputs)
                    if policy[comparison(row)] is not None]
        found = next((out for out in outputs if all(out[index] == target
                                                    for index, target in selected)), None)
        if found is None:
            counter["missing"] += 2**width
            continue
        absent = dict(selected)
        for mask in range(1 << width):
            fields = tuple(slot for slot in range(width) if mask & (1 << slot))
            for index, row in enumerate(inputs):
                stored = tuple(row[slot] for slot in fields)
                for target in range(width + 2):
                    token = None if absent.get(index) == target else (*stored, target)
                    decoded = found[index] if token is None else token[-1]
                    require(decoded == target, "decode failure")
                    counter["rows"] += 1
            counter["recovered"] += 1
    return counter


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("confirmed", type=Path)
    args = parser.parse_args()
    report = json.loads(args.confirmed.read_text())
    print(json.dumps([{key: assess(fold[key]) for key in ("old", "generated", "rebuilt")}
                      for fold in report["native"]["folds"]], sort_keys=True))
