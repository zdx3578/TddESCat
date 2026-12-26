"""Create pre-dispatch features for unclaimed program domains and then attach receipts."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

from scripts.v21_dimension_program import encode, require
from scripts.v21_rebound_actions import Prefix, candidates, ports
from tests.bench.v21_rebound_sources import output, sources
from tests.bench.v21_unseen_protocol import Issue, RESET, events


def original(ticket, game, step, command, before):
    row = next(ticket)
    require((game, step, command) == (row["game"], row["number"], tuple(row["command"])),
            "unmatched historical proposal")
    h, w = before.height, before.width
    raw = bytes.fromhex(row["screen"])
    require(len(raw) == h*w and b"".join(raw[y::h] for y in range(h)) == before.image,
            "changed proposal input")
    forecast = row["ticket"]["forecast"]
    result = {}
    for phase, x, y, u, v in forecast["edits"]:
        if phase:
            continue
        k = y*w+x
        require(0 <= x < w and 0 <= y < h and before.image[k] == u and u != v and k not in result,
                "not an endpoint edit")
        result[k] = v
    return result, forecast["expects_empty"]


def prepare(stream, game, path, ticket):
    last = None
    state = Prefix()
    for item in events(path):
        if isinstance(item, Issue):
            command = item.command
            pending = []
            if command != RESET:
                menu = ports(last.menu)
                base, hold = original(ticket, game, item.step, command, last)
                if not hold and command[0] in menu and state.roles:
                    slots = {menu.index(r.command[0]) for r in state.roles if r.command[0] in menu}
                    for power in range(4):
                        table = {(s, menu.index(command[0])): power for s in slots}
                        for p in candidates(state.roles, menu, command, last.image, last.width, base, table):
                            pending.append((p, state.features(p, menu, command, last.image, last.width, base)))
            continue
        if item.aligned and pending:
            truth = {i: b for i, (a, b) in enumerate(zip(last.image, item.image, strict=True)) if a != b}
            for p, vector in pending:
                yield dict(source=(stream, game, item.step), role=p.ports, power=p.powers,
                           reads=vector, success=p.agrees(item.image), protected=base == truth)
        if command != RESET:
            state.settle(item.step, command, menu, last.image, last.width, item.aligned, item.image)
        else:
            state.settle(item.step, command, (), b"", 0, False, item.image)
        last = item


def main(root, batch, tickets, destination):
    scope = [(s, g, p) for s, b, g, p in sources(root) if b == batch]
    counts = Counter()
    with gzip.open(tickets) as archived, output(destination) as sink:
        items = map(json.loads, archived)
        for stream, game, path in scope:
            for entry in prepare(stream, game, path, items):
                counts[game] += 1
                sink.write((encode(entry)+"\n").encode())
        require(next(items, None) is None, "unused local proposals")
    print(batch, sum(counts.values()), len(counts))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", type=Path)
    parser.add_argument("batch")
    parser.add_argument("tickets", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    main(args.repository, args.batch, args.tickets, args.output)
