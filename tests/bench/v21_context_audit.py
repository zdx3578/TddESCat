"""Verify per-step context improvements against frozen public reference traces."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path

from v21_effect_audit import HISTORY, PRIOR, SUITE, reference_rows, require, verify_conflicts


def reference(batch):
    if batch == "fresh":
        yield from reference_rows(batch, HISTORY / batch)
        return
    with gzip.open(HISTORY / "effects" / batch / "effects.tsv.gz", "rt") as stream:
        yield from csv.DictReader(stream, delimiter="\t")


def check_step(row, old):
    game = row.pop("capture")
    source = row.pop("source")
    values = {key: int(value) for key, value in row.items()}
    require(old["capture"] == game and all(int(old[key]) == values[key] for key in
            ("step", "action", "column", "row", "changed")), "command or receipt differs")
    require(all(int(old[key]) == values["original_"+key] for key in ("hits", "wrong", "exact")),
            "baseline forecast differs")
    require(not source or 0 < int(source) < values["step"], "future source")
    require(0 <= values["original_hits"] <= values["hits"] <= values["changed"] and
            0 <= values["original_wrong"] <= values["wrong"], "invalid endpoint scores")
    require(0 <= values["recovered"] <= values["separated"] <= values["mixed"]
            <= values["opposed"] <= values["tested"], "invalid candidate partition")
    if values["guards"]:
        require(values["positives"] >= 2 and values["negatives"] and values["recovered"],
                "no withheld positive or no contradiction")
    else:
        require(values["negatives"] == 0, "negative example without guard")
    for metric in ("hits", "wrong"):
        require(values[metric] == values["original_"+metric] + values["spatial_"+metric]
                + values["local_"+metric], "unattributed edit")
        require(values["guarded_"+metric] == (values["spatial_"+metric] if values["guards"] else 0),
                "unexplained guarded edit")
    require(source or not (values["spatial_hits"] + values["spatial_wrong"]), "unwitnessed shift")
    count = values["changed"]
    full = int(count > 0 and values["hits"] == count and values["wrong"] == 0)
    previous = int(count > 0 and values["original_hits"] == count and values["original_wrong"] == 0)
    if count:
        require(values["exact"] == full and values["original_exact"] == previous, "wrong full count")
    require(values["gained"] == int(full > previous) and values["lost"] == int(full < previous),
            "bad gains/losses")
    stats = Counter({key: values[key] for key in (
        "changed", "original_hits", "original_wrong", "hits", "wrong", "spatial_hits", "spatial_wrong",
        "local_hits", "local_wrong", "tested", "opposed", "mixed", "separated", "recovered",
        "guarded_hits", "guarded_wrong", "conflicts", "disputed", "gained", "lost", "ties", "ambiguous")})
    moved = bool(values["horizontal"] or values["vertical"])
    stats.update(comparable=1, nonempty=int(count > 0), full=full, original_full=previous,
                 multiple=int(count > 1), multiple_full=full*int(count > 1),
                 original_multiple_full=previous*int(count > 1), shifted_hits=values["spatial_hits"]*moved,
                 shifted_wrong=values["spatial_wrong"]*moved, guarded_selected=int(values["guards"] > 0),
                 empty_mispredicted=int(count == 0 and values["wrong"] > 0))
    return game, values, stats


def audit(root, batch):
    folder = root / batch
    baseline = HISTORY / "sequence" / batch if batch in PRIOR else HISTORY / batch
    problems = verify_conflicts(folder, baseline, batch not in PRIOR)
    stream = reference(batch)
    totals = Counter()
    actions = defaultdict(Counter)
    seen = set()
    path = folder / "context.tsv.gz"
    with gzip.open(path, "rt") as source:
        for row in csv.DictReader(source, delimiter="\t"):
            game, values, stats = check_step(row, next(stream))
            key = (game, values["step"])
            require(key not in seen and values["action"] in range(1, 7), "duplicate or invalid step")
            seen.add(key)
            totals.update(stats)
            actions["ACTION"+str(values["action"])].update(stats)
    require(next(stream, None) is None and {game for game, _ in seen} == set(SUITE), "prefix missing")
    return dict(totals=totals, actions=actions, problems=problems, sha256=sha256(path.read_bytes()).hexdigest())


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    directory = parser.parse_args().root
    print(json.dumps({name: audit(directory, name) for name in (*PRIOR, "frontier", "integrated", "fresh")},
                     indent=2, sort_keys=True))
