"""Read verified finite partitions and count the price of distinguishing additional history.

Only compare tasks whose answers have the same definition before and after refinement.
Occurrences are counted without building lists of pairs.
"""

from collections import Counter, defaultdict
from pathlib import Path
import argparse
import gzip
import json

from tests.bench.v21_history_cap import digest, require, write_json


LINKS = (
    ("family", "bound"), ("bound", "previous_command"), ("previous_command", "previous_1"),
    ("previous_command", "commands_2"), ("commands_2", "commands_lengths_2"),
    ("commands_2", "preimages_2"), ("commands_2", "previous_1_plus_command"),
    ("previous_1", "previous_1_plus_command"), ("previous_1", "previous_2"),
    ("commands_lengths_2", "previous_2"), ("preimages_2", "previous_2"),
    ("previous_1_plus_command", "previous_2"), ("previous_2", "previous_4"), ("previous_4", "previous_8"),
)


def expand(size, repeated, purpose):
    """Omitted inputs are singleton keys. Omitted purpose columns have a single observed answer."""
    groups = list(range(size))
    refined = groups.copy()
    seen = set()
    for members, columns in repeated:
        labels = columns.get(purpose, [0] * len(members))
        require(len(members) > 1, "singleton in repeated partition")
        names = {}
        for member, label in zip(members, labels, strict=True):
            require(0 <= member < size and member not in seen, "invalid input partition")
            seen.add(member)
            groups[member] = members[0]
            refined[member] = names.setdefault(label, member)
    return groups, refined


def pairs(labels):
    return sum(n * (n - 1) // 2 for n in Counter(labels).values())


def separation(before, after):
    parent, old_answer = before
    child, new_answer = after
    require(len(parent) == len(child), "incompatible occurrence domains")
    for i, j in enumerate(child):
        require(parent[i] == parent[j], "child merged distinct parents")
        require(child[i] == child[new_answer[i]] and old_answer[i] == old_answer[new_answer[i]],
                "changed task answer")
    # The refined outcome classes must be precisely the intersection of old answers and child inputs.
    require(len(set(zip(child, old_answer, strict=True))) == len(set(new_answer)), "changed answer partition")
    mixed = {parent[i] for i, answer in enumerate(old_answer) if parent[i] != answer}
    unresolved = {parent[i] for i, answer in enumerate(new_answer) if child[i] != answer}
    require(unresolved <= mixed, "new conflict on a previously unambiguous key")
    lost = pairs(old_answer) - pairs(new_answer)
    broken = pairs(parent) - pairs(child) - lost
    return Counter(disagreements_separated=broken, agreements_separated=lost, previously_mixed=len(mixed),
                   fully_resolved=len(mixed - unresolved), still_mixed=len(unresolved))


def inspect(folder):
    manifest = json.loads((folder / "resources.json").read_bytes())
    for filename in ("partition.jsonl.gz", "findings.json"):
        require(digest(folder / filename) == manifest["files"][filename]["sha256"], "altered audit")
    report = json.loads((folder / "findings.json").read_bytes())
    result = {}
    with gzip.open(folder / "partition.jsonl.gz", "rb") as stream:
        for line in stream:
            item = json.loads(line)
            size = len(item["locations"])
            batches = [name for name, number in item["locations"]]
            for purpose in ("endpoint", "path", "length"):
                record = result.setdefault(purpose, dict(projected=defaultdict(Counter), links=defaultdict(Counter)))
                partitions = {}
                for level, rows in item["levels"].items():
                    keys, outputs = partitions[level] = expand(size, rows, purpose)
                    same = pairs(outputs)
                    different = pairs(keys) - same
                    within = pairs(zip(batches, keys, strict=True)) - pairs(zip(batches, outputs, strict=True))
                    record["projected"][level].update(agreements=same, disagreements=different,
                                                      within_capture_disagreements=within,
                                                      cross_capture_disagreements=different - within)
                for start, end in LINKS:
                    record["links"][f"{start}->{end}"].update(separation(partitions[start], partitions[end]))
    for purpose, record in result.items():
        for level, observed in record["projected"].items():
            expected = report["native_checked"][level][purpose]
            require(2 * observed["disagreements"] == expected["ordered_pairs"] - expected["equal_pairs"] and
                    2 * observed["agreements"] == expected["equal_pairs"] - expected["actions"],
                    "native pair count mismatch")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("review", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    write_json(args.output, inspect(args.review))


if __name__ == "__main__":
    main()
