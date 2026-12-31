"""Independent reconstruction of each recorded producer and descendant."""
from argparse import ArgumentParser
from copy import deepcopy
import json
from pathlib import Path

from scripts.v22_finite_methods import induce
from scripts.v22_operational import digest, require
from tests.python.test_v22_finite_methods import solve


def check(records):
    verified = []
    for i, row in enumerate(records):
        method = None
        if row["method"]:
            require(i >= 3, "method before parents")
            method = induce(verified[0], verified[1])
            if row["method"]["program"]["passes"] == 2:
                require(i >= 6, "descendant before parents")
                method = induce(verified[3], verified[4], ancestor=method)
        trial = solve(row["counts"], row["ordinal"], method, row["invalid"], row["budget"])
        require(digest(row) == digest(trial), "unproved method receipt")
        verified.append(trial["receipt"]["lesson"])


def audit(records):
    check(records)
    for i in range(8):
        subset = deepcopy(records[:9])
        trial = subset[3]["trial"]
        if i == 0:
            subset[0]["receipt"]["lesson"]["drops"][0] = 0
        elif i == 1:
            subset[1]["receipt"]["lesson"]["args"][0] += 1
        elif i == 2:
            trial["roots"][0] = "foreign"
        elif i == 3:
            trial["answer"]["certificate"]["charged"] += 1
        elif i == 4:
            trial["usage"]["inequalities"] += 1
        elif i == 5:
            subset[6]["method"]["lineage"].clear()
        elif i == 6:
            subset[8]["method"]["program"]["passes"] += 1
        else:
            trial["authority"] = True
        try:
            check(subset)
        except ValueError:
            continue
        raise ValueError(f"accepted corrupted derivation {i}")
    return dict(issued=len(records), rejected=8)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--issued", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(audit([json.loads(s) for s in args.issued.read_text().splitlines()])))
