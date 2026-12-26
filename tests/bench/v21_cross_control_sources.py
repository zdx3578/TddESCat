"""Bind source folds and unresolved public questions to original, ordered events."""

import argparse
from collections import Counter
from hashlib import sha256
from pathlib import Path

from tests.bench.v21_control_cap_inputs import REGISTER, read, records, writer
from tests.bench.v21_unseen_protocol import (
    BATCHES, Issue, canonical, combine, development, digest, events, require, save,
)


def catalog(project, register):
    require(digest(register) == REGISTER, "different four-batch registration")
    source = read(register)["source"]
    game_list = source["games"]
    for n, batch in enumerate(BATCHES):
        root = development(project, batch)
        for j, game in enumerate(game_list, 1):
            path = root/(game+".jsonl.gz")
            require(digest(path) == source["history"][batch][path.name], "different training source")
            yield n*len(game_list)+j, game, batch, path


def unresolved(row):
    """A retained-role forecast can affect only unresolved cells not already explicitly written."""
    width = row["extent"][1]
    targets = {x+width*y for x, y, _, _ in row["target"]}
    pending = []
    for j, f in enumerate(row["local"]["forecasts"], 1):
        if f["status"] == "hold":
            continue
        edits = {x+width*y for _, x, y, _, _ in f["edits"]}
        held = {x+width*y for _, x, y, _, _ in f["held"]}
        needed = sorted(targets-edits-held)
        if needed:
            pending.append(dict(index=j, command=f["command"], sites=needed, written=sorted(edits)))
    return pending


def prepare(project, register, public, output):
    output.mkdir(parents=True)
    positions = records(public)
    counts = Counter()
    files = {}
    names = {}
    for stream, game, batch, path in catalog(project, register):
        name = str(stream)+".jsonl.gz"
        names[stream] = game
        prefix = b""
        before = None
        entry = None
        with writer(output/name) as write:
            write(dict(game=game, stream=stream, batch=batch))
            for value in events(path):
                if isinstance(value, Issue):
                    require(entry is None, "a command is already pending")
                    entry = value
                    live = value.command[0] != 0
                    pending = []
                    if live:
                        counts["dispatch"] += 1
                        if batch == "joint":
                            question = next(positions)
                            require((question["game"], question["stream"], question["step"], question["before"],
                                     question["image"], question["action"], question["menu"]) ==
                                    (game, stream, value.step, before.image.hex(), sha256(before.image).hexdigest(),
                                     list(value.command), list(before.menu)), "wrong candidate prefix")
                            pending = unresolved(question)
                            counts.update(issues=1, queries=len(pending), groups=int(bool(pending)))
                    root = combine(prefix, canonical(value.command)).hex()
                    write(dict(kind="issue", step=value.step, command=value.command, root=root, queries=pending))
                else:
                    require(entry is not None, "unbound reply")
                    prefix = combine(prefix, canonical([entry.command, value.current, value.menu, value.aligned]),
                                     value.pixels)
                    write(dict(kind="reply", step=value.step, menu=value.menu, width=value.width, height=value.height,
                               image=value.image.hex(), continuous=value.aligned))
                    counts.update(replies=1, continuous=int(value.aligned))
                    entry = None
                    before = value
        require(entry is None, "unterminated source")
        files[name] = digest(output/name)
        if stream % 10 == 0:
            print(stream, dict(counts), flush=True)
    require(next(positions, None) is None, "unbound opportunities")
    save(output/"inputs.json", dict(source=digest(Path(__file__)), register=REGISTER, public=digest(public),
                                    names=names, counts=counts, files=files))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("project", "register", "public", "output"):
        parser.add_argument(key, type=Path)
    options = parser.parse_args()
    prepare(options.project, options.register, options.public, options.output)
