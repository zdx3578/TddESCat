"""After-payment audit only. Relax actual key constraints on missing input values."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from scripts.v22_failure_algebra import require
from tests.bench.v21_unseen_protocol import RESET
from tests.bench.v22_failure_teaching import records, games


class Locations:
    def __init__(self):
        self.any = set()
        self.rows = set()
        self.columns = set()

    def add(self, row, column):
        self.any.add((row, column))
        self.rows.add(row)
        self.columns.add(column)

    def losses(self, row, column, past):
        if not self.any:
            return
        if (row, column) in self.any:
            yield past
        else:
            if row in self.rows:
                yield past | {"column"}
            if column in self.columns:
                yield past | {"row"}
            if row not in self.rows and column not in self.columns:
                yield past | {"column", "row"}


def insert(table, image, width):
    for position, value in enumerate(image):
        row, column = divmod(position, width)
        table[value].add(row, column)


def relative_sources(recent, older, row, column):
    supports = set(older.losses(row, column, frozenset({"window"})))
    for index in recent:
        supports.update(index.losses(row, column, frozenset()))
    return tuple(sorted("+".join(sorted(option)) for option in supports
                        if not any(other < option for other in supports)))


def inspect(frames, history, target, width):
    result = Counter()
    for position, row in enumerate(zip(*(image for image, _ in frames), target, strict=True)):
        value = row[-1]
        if value in row[:-1]:
            continue
        line, column = divmod(position, width)
        recent = tuple(index[value] for _, index in frames)
        old = history[value]
        earlier_here = (line, column) in old.any
        elsewhere = any(index.any for index in recent)
        if elsewhere and earlier_here:
            category = "both"
        elif elsewhere:
            category = "recent_elsewhere"
        elif earlier_here:
            category = "older_here"
        elif old.any:
            category = "older_elsewhere_only"
        else:
            category = "absent"
        options = relative_sources(recent, old, line, column)
        require(bool(options) == (category != "absent") and "" not in options,
                "contradictory source audit")
        result["cells"] += 1
        result[category] += 1
        result["alternatives/" + ("|".join(options) if options else "none")] += 1
    return result


def study(catalog, root):
    totals = defaultdict(Counter)
    seen = set()
    for batch, game, name, stream in records(catalog, root, games(catalog)):
        frames, history = [], defaultdict(Locations)
        for issue in stream:
            if issue.command != RESET:
                key = frames[-1][0], tuple(issue.command)
                fresh = key not in seen
                seen.add(key)
            receipt = next(stream)
            if issue.command == RESET or not receipt.aligned:
                frames, history = [], defaultdict(Locations)
            if len(frames) == 3:
                if fresh:
                    result = inspect(frames, history, receipt.image, receipt.width)
                    if result:
                        result["frames"] += 1
                        result["unseen_frames"] += int(bool(result["absent"]))
                        result["outside_recent_frames"] += int(any(result[key] for key in
                            ("older_here", "older_elsewhere_only", "absent")))
                        for label in ("all", "game/" + game, "action/" + str(issue.command[0])):
                            totals[label].update(result)
                old, _ = frames.pop(0)
                insert(history, old, receipt.width)
            index = defaultdict(Locations)
            insert(index, receipt.image, receipt.width)
            frames.append((receipt.image, index))
    return totals


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("index", type=Path)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    print(json.dumps(study(json.loads(args.index.read_text()), args.root), sort_keys=True))
