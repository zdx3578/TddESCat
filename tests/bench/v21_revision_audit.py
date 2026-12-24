"""Compare a frozen sequence of suggested edits with two prequential withdrawal policies."""
import argparse
from collections import Counter
import csv
import gzip
from hashlib import sha256
from itertools import zip_longest
import json
from pathlib import Path

from v21_cap_stream import require


def effects(path):
    with gzip.open(path, "rt") as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            yield row.pop("capture"), {name: int(value) for name, value in row.items()}


def compare(folder, baseline):
    require((folder / "conflicts.tsv").read_bytes() == (baseline / "conflicts.tsv").read_bytes(),
            "native decisions differ")
    path = folder / "effects.tsv.gz"
    totals = Counter()
    keys = ("step", "action", "column", "row", "changed", "base_hits", "base_wrong", "base_exact",
            "distance", "witnesses", "candidates")
    for left, right in zip_longest(effects(baseline/"effects.tsv.gz"), effects(path)):
        require(left and right and left[0] == right[0], "mismatched capture")
        original, revised = left[1], right[1]
        require(all(original[key] == revised[key] for key in keys), "different pre-action evidence")
        blocked = revised["withheld"]
        lost = revised["withheld_hits"]
        require(0 <= lost <= blocked and original["inserted"] == revised["inserted"] + blocked and
                original["hits"] == revised["hits"] + lost and
                original["wrong"] == revised["wrong"] + blocked - lost, "unexplained edit delta")
        if folder.parent.name == "guarded":
            require(original["disputed"] == revised["disputed"] + blocked and
                    original["disputed_hits"] == revised["disputed_hits"] + lost, "non-hold withdrawn")
        totals.update(continuous=1, affected=int(blocked>0), wrong_avoided=blocked-lost, hits_lost=lost,
                      hits=revised["hits"], wrong=revised["wrong"])
        if revised["changed"]:
            full = int(revised["hits"] == revised["changed"] and not revised["wrong"])
            require(full == revised["exact"], "invalid full score")
            totals.update(nonempty=1, full=full, gained=int(full>original["exact"]),
                          lost=int(full<original["exact"]), delta=full-original["exact"])
    return dict(counts=totals, sha256=sha256(path.read_bytes()).hexdigest())


def public_events(path):
    with gzip.open(path) as stream:
        for event in map(json.loads, stream):
            kind, value = event["kind"], event["value"]
            if kind in ("dispatch", "receipt", "reset"):
                yield kind, event["number"], value["action"] if kind=="dispatch" else value


def same_trajectory(baseline, other):
    counts = Counter()
    for game in json.loads((baseline/"identity.json").read_bytes())["games"]:
        name = game+".jsonl.gz"
        for left, right in zip_longest(public_events(baseline/name), public_events(other/name)):
            require(left and right and left == right, f"trajectory diverged in {game}")
            counts[left[0]] += 1
    require(counts["dispatch"] == 7500 and counts["receipt"] == counts["reset"]+7500, "missing events")
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--live", type=Path, help="Newly generated live run to compare against fresh")
    options = parser.parse_args()
    root = options.evidence
    if options.live:
        print(json.dumps(same_trajectory(root/"fresh", options.live), sort_keys=True))
    else:
        report = {policy: {batch: compare(root/"revision"/policy/batch, root/"effects"/batch)
                           for batch in ("first", "second", "third", "frontier", "integrated")}
                  for policy in ("review", "guarded")}
        print(json.dumps(report, indent=2, sort_keys=True))
