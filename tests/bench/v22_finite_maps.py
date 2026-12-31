"""Cross-check issued positional equations and all small membership functions."""
from argparse import ArgumentParser
from copy import deepcopy
from itertools import combinations, permutations, product
import json
from pathlib import Path

from scripts.v22_finite_maps import discover
from scripts.v22_operational import digest, require


def exhaustive(before, after):
    def occ(frame):
        return {(x, y): c for y, line in enumerate(frame) for x, c in enumerate(line)}

    a, b = occ(before), occ(after)
    alphabet = sorted(set(a.values()) | set(b.values()))
    solutions = set()
    for ports in permutations((1, 2)):
        for size in range(1, len(alphabet)+1):
            for values in combinations(alphabet, size):
                left = {p for p, tag in a.items() if tag in values}
                right = {p for p, tag in b.items() if tag in values}
                if left == right or len(left) != len(right):
                    continue
                moved = {(p[ports[0]-1], p[ports[1]-1]) for p in left}
                for (x, y), (u, v) in product(moved, right):
                    if {(i+u-x, j+v-y) for i, j in moved} == right:
                        solutions.add((ports, (u-x, v-y), values))
    return {(p, s, g) for p, s, g in solutions if not any(
        heads == p and shifts == s and set(small) < set(g) for heads, shifts, small in solutions)}


def verify(record):
    before, after = record["before"], record["after"]
    replay = discover(before, after, origin=record["origin"], budget=record["budget"])
    require(digest(replay) == digest(record["result"]), "map certificate not reproducible")
    if replay["state"] != "pending":
        found = {(c["ports"], c["step"], tuple(c["colors"])) for c in replay["candidates"]}
        require(found == exhaustive(before, after), "wrong minimal support, transform or omission")


def audit(records):
    for record in records:
        verify(record)
    example = next(r for r in records if any(c["shared"] and not c["copy"]
                                             for c in r["result"]["candidates"]))
    for i in range(8):
        changed = deepcopy(example)
        result = changed["result"]
        cert = result["certificate"]
        if i == 0:
            changed["origin"] += "!"
        elif i == 1:
            changed["before"][0][0] += 1
        elif i == 2:
            result["candidates"].pop()
        elif i == 3:
            cert["requests"][0]["excluded"].append(1)
        elif i == 4:
            cert["answers"][0]["projection"][0] += 1
        elif i == 5:
            cert["answers"][0]["forest"].append(1)
        elif i == 6:
            result["candidates"][0]["shared"] = not result["candidates"][0]["shared"]
        else:
            result["authority"] = True
        try:
            verify(changed)
        except ValueError:
            continue
        raise AssertionError(f"accepted mutated candidate {i}")
    return dict(issued=len(records), pending=sum(x["result"]["state"] == "pending" for x in records),
                rejected=8)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--issued", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(audit([json.loads(line) for line in args.issued.read_text().splitlines()])))
