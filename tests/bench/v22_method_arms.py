"""Pair validated method ablations by the original, frozen issue."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path

from scripts.v22_operational import digest, require

COMPARISONS = {
    "typed_without_recheck": ("parent_only", "latest_only"),
    "restore_earlier_from_parent_only": ("parent_only", "parent_rebind"),
    "restore_earlier_from_latest_only": ("latest_only", "active"),
    "typed_after_recheck": ("parent_rebind", "active"),
    "combined": ("parent_only", "active"),
}


def observation(row):
    result = row["result"]["outcome"]
    packet = row["packet"]
    answer = packet["answer"]
    certificate = dict(answer["certificate"], charged=0, checks=0)
    return digest([row["id"], row["ordinary"], packet["parent"], packet["epoch"], packet["roots"],
                   packet["counts"], packet["authority"], dict(answer, certificate=certificate),
                   result["offered"], result["correct"]])


def compare(paths):
    stats = {name: Counter() for name in COMPARISONS}
    affected = {name: set() for name in COMPARISONS}
    keyed = set()
    with ExitStack() as stack:
        streams = [map(json.loads, stack.enter_context(p.open())) for p in paths.values()]
        for raw in zip(*streams, strict=True):
            require(len({observation(r) for r in raw}) == 1, "different request, answer or receipt")
            key = tuple(raw[0]["id"])
            require(key not in keyed, "duplicate opportunity")
            keyed.add(key)
            rows = dict(zip(paths, raw, strict=True))
            for name, (before, after) in COMPARISONS.items():
                old, new = rows[before], rows[after]
                cost, current = [r["packet"]["answer"]["certificate"]["charged"] for r in (old, new)]
                same_first = old["result"]["first"] and new["result"]["first"]
                stats[name].update(prior=cost, after=current, decreased=cost > current,
                                   increased=current > cost, saved=max(0, cost-current),
                                   added=max(0, current-cost), unchanged=cost == current)
                if cost != current:
                    affected[name].add(new["packet"]["parent"])
                    if same_first:
                        stats[name].update(first_changed=1, first_correct=new["result"]["outcome"]["correct"],
                                           first_saved=max(0, cost-current), first_added=max(0, current-cost))
    require(keyed, "empty archive")
    return dict(events=len(keyed), comparisons=stats, parents={k: sorted(v) for k, v in affected.items()},
                hashes={k: sha256(p.read_bytes()).hexdigest() for k, p in paths.items()})


if __name__ == "__main__":
    parser = ArgumentParser()
    for name in ("parent-only", "latest-only", "parent-rebind", "active"):
        parser.add_argument("--"+name, type=Path, required=True)
    print(json.dumps(compare(vars(parser.parse_args())), sort_keys=True))
