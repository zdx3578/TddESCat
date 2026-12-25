"""Read public frames. Output the two observed booleans per state and command."""
import gzip
import hashlib
import json
import sys
from collections import defaultdict


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def main(original, branches):
    with gzip.open(original) as stream:
        parent = next(stream)
    samples = {}
    trials = defaultdict(list)
    with gzip.open(branches) as stream:
        experiment = json.loads(next(stream))
        require(hashlib.sha256(parent).hexdigest() == experiment["parent_line_sha256"], "plan mismatch")
        for row in map(json.loads, stream):
            if row["kind"] == "sample":
                require(row["sample"] not in samples, "duplicate sample")
                samples[row["sample"]] = row
            elif row["kind"] == "occurrence":
                history = trials[row["trial"]]
                require(len(history) + 1 == row["step"], "unordered branch")
                history.append(row["sample"])

    model, = [entry["model"] for entry in json.loads(parent)["models"]
              if entry["model"]["anchor"] == experiment["anchor"]]
    targets = set(model["targets"])
    commands = {tuple(law["command"]) for law in model["laws"]}

    def occupancy(image):
        occupied = set()
        for site, members in enumerate(model["members"]):
            colors = {image[vertical][horizontal] for horizontal, vertical in members}
            require(len(colors) == 1, "ambiguous site")
            if model["color"] in colors:
                occupied.add(site)
        return frozenset(occupied)

    records, prefixes = {}, {}
    require(set(trials) == set(range(len(experiment["plans"]))), "missing branch")
    for trial, plan in enumerate(experiment["plans"]):
        cut = plan["cut"]
        ids = trials[trial]
        require(0 < cut < len(ids), "missing observation")
        before = occupancy(samples[ids[cut - 1]]["images"][-1])
        require(prefixes.setdefault(before, ids[:cut]) == ids[:cut], "nonidentical history")
        response = samples[ids[cut]]
        after = occupancy(response["images"][0])
        echo = response["header"]["action_input"]
        command = (echo["id"], echo["data"]["x"], echo["data"]["y"])
        require(command in commands and (before, command) not in records, "unexpected command")
        protected, = before.intersection(targets)
        records[before, command] = (protected in after, before != after)

    require(len(records) == len(commands) * len(prefixes), "nonrectangular observations")
    print(len(prefixes), len(commands))
    for state in sorted(prefixes, key=sorted):
        for command in sorted(commands):
            print(*map(int, records[state, command]))


if __name__ == "__main__":
    main(*sys.argv[1:])
