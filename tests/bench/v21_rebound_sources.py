"""Derive reusable action programs from public receipts. Observations, never tickets."""
import argparse
from collections import Counter
from contextlib import contextmanager
import gzip
import json
from pathlib import Path

from scripts.v21_dimension_program import encode, require
from scripts.v21_rebound_actions import Measures, evidence, learned_roles, ports
from tests.bench.v21_unseen_protocol import BATCHES, Issue, RESET, development, digest, events


@contextmanager
def output(path):
    with path.open("xb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as stream:
            yield stream


def sources(root):
    seen = 0
    for group in BATCHES:
        for path in sorted(development(root, group).glob("*.jsonl.gz")):
            seen += 1
            yield seen, group, path.name.split(".")[0], path


def derive(path, measures, counts):
    previous, roles = None, ()
    for item in events(path):
        if isinstance(item, Issue):
            command = item.command
            continue
        if command != RESET:
            counts["issued"] += 1
        if item.aligned:
            counts["aligned"] += 1
            menu = ports(previous.menu)
            for vector, power, match in evidence(roles, menu, command, previous.image, previous.width,
                                                 item.image, measures):
                counts["offers"] += 1
                counts["matched"] += int(match)
                yield item.step, vector, power, match
            roles = (learned_roles(previous.image, item.image, item.width, item.step, command)
                     if command[0] in menu else ())
            counts["roles"] += len(roles)
        else:
            roles = ()
        previous = item


def main(root, directory):
    directory.mkdir(exist_ok=False, parents=True)
    measures = Measures()
    manifest = []
    total = Counter()
    for stream, group, game, path in sources(root):
        counts = Counter()
        target = directory/f"{stream}.jsonl.gz"
        with output(target) as sink:
            for record in derive(path, measures, counts):
                sink.write((encode(record)+"\n").encode())
        row = dict(stream=stream, group=group, game=game, source=digest(path), facts=digest(target), counts=counts)
        manifest.append(row)
        total.update(counts)
        print(stream, game, dict(counts), flush=True)
    doc = dict(sources=manifest, definitions=measures.catalog.export(), counts=total)
    (directory/"manifest.json").write_text(encode(doc)+"\n")
    print(total)


def read_training(directory, exclude):
    """Exclude *all* streams in the destination family before reading their materials."""
    require(exclude and "-" not in exclude, "expected a nonempty held-out family")
    summary = json.loads((directory/"manifest.json").read_text())
    require(summary["definitions"] == Measures().catalog.export(), "changed program vocabulary")
    for row in summary["sources"]:
        game, stream = row["game"], row["stream"]
        if game.split("-")[0] == exclude:
            continue
        path = directory/f"{stream}.jsonl.gz"
        require(digest(path) == row["facts"], "changed source material")
        with gzip.open(path) as data:
            for line in data:
                step, vector, turn, matched = json.loads(line)
                yield (stream, game, step), vector, turn, matched


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    main(args.repository, args.output)
