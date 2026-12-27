"""Compare only observed commands, with the frozen composition as a separate baseline."""
from collections import Counter
import argparse
import gzip
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests.bench.v22_role_prefix import EXPERIMENT, records, require


def observed(row, prior, after):
    result = set()
    hits = []
    for offer in row["offers"]:
        if not row["comparable"] or offer["command"] != row["action"]:
            continue
        group = tuple(sorted(map(tuple, offer["targets"])))
        require(group and len({(x, y) for x, y, _, _ in group}) == len(group), "unbound member")
        require(all(0 <= y < len(prior) and 0 <= x < len(prior[y]) and prior[y][x] == original
                    for x, y, original, _ in group), "wrong initial condition")
        hits.append(all(after[y][x] == value for x, y, _, value in group))
        result.add(group)
    require(row["matched_hits"] == hits, "different receipt")
    return result


def compare(left, right, prior, after, composition):
    full = {(x, y): v for x, y, old, v in composition}
    require(len(full) == len(composition) and all(
        0 <= y < len(prior) and 0 <= x < len(prior[y]) and prior[y][x] == old
        for x, y, old, _ in composition), "ambiguous composition")
    entries = []
    totals = Counter()
    for kind, side, other in (("added", right, left), ("removed", left, right)):
        peers = set().union(*map(set, other))
        cells = set()
        for group in sorted(side-other):
            hit = all(after[y][x] == v for x, y, _, v in group)
            covered = sum(full.get((x, y), old) == v for x, y, old, v in group)
            totals[kind + ("_hit" if hit else "_miss")] += 1
            totals[kind + "_covered"] += int(covered == len(group))
            entries.append(dict(kind=kind, hit=hit, covered=covered, targets=group))
            cells.update(group)
        # Count a given (site,old,new) at most once per decision. A
        # missing write is only a default endpoint, never a hold proof.
        for x, y, old, v in cells - peers:
            k = kind + ("_hold" if old == v else "_write")
            if (x, y) in full:
                k += "_duplicate" if full[x, y] == v else "_conflict"
            else:
                k += "_unwritten"
            totals[k + ("_hit" if after[y][x] == v else "_miss")] += 1
    return entries, totals


def audit(old, new):
    source = EXPERIMENT/"final"
    manifest = json.loads((source/"summary.json").read_bytes())
    changes = []
    totals = Counter()
    with gzip.open(old) as a, gzip.open(new) as b:
        for game, checksum in sorted(manifest["captures"].items()):
            records_it = records(source/"public"/(game+".jsonl.gz"), checksum)
            step = 0
            for issue in records_it:
                result = next(records_it)["value"]
                aligned = next(records_it)["value"]["aligned"]
                if issue["kind"] == "reset":
                    before = result
                    continue
                step += 1
                totals.update(steps=1, comparable=int(aligned))
                prior, after = before["frame"][-1], result["frame"][-1]
                groups = []
                for stream in (a, b):
                    row = json.loads(next(stream))
                    require((row["game"], row["step"], row["comparable"], row["action"]) ==
                            (game, step, aligned, issue["value"]["action"]), "unmatched action prefix")
                    groups.append(observed(row, prior, after))
                before = result
                if groups[0] == groups[1]:
                    continue
                decision = issue["value"]["decision"]
                require(aligned and decision["command"] == issue["value"]["action"], "foreign composition")
                entries, counts = compare(*groups, prior, after, decision["composed"])
                changes.append(dict(game=game, step=step, changes=entries))
                totals.update(counts)
            require(step == 50, "incomplete action budget")
        require(not a.read(1) and not b.read(1), "trailing decisions")
    require(totals["steps"] == 1250 and totals["comparable"] == 1235, "incomplete paired replay")
    return dict(counts=totals, events=changes)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for name in ("old", "new"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.old, args.new), separators=(",", ":")))
