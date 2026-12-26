"""Issue two external arms against an unopened public control menu."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

from scripts.v21_dimension_program import encode, identify, require
from scripts.v21_rebound_actions import Rebound
from tests.bench.v21_rebound_sources import output, sources
from tests.bench.v21_unseen_protocol import Issue, RESET, events

ARMS = ("shared", "revised")


def restore(actions, conditions, family):
    return Rebound(family, actions["folds"][family]["programs"], conditions["folds"][family]["guards"])


def tables(action_path, condition_path):
    actions = json.loads(action_path.read_text())
    conditions = json.loads(condition_path.read_text())
    require(identify(actions) == conditions["parameters"], "conditions do not bind these programs")
    require(actions["folds"].keys() == conditions["folds"].keys(), "uncovered program folds")
    for fold in conditions["folds"].values():
        for guard in fold["guards"]:
            problem = conditions["diagrams"][guard["proof"]]
            require(identify(problem["differences"]) == guard["proof"] and
                    sorted(guard["when"]) == sorted(problem["dimensions"]) and
                    all(set(edge).intersection(guard["when"]) for edge in problem["differences"]),
                    "invalid guard proof")
    return actions, conditions


def application(item, row, command, arm, width):
    exchange = item["proposal"]
    role = exchange.role
    guard = item["guard"] if arm == "revised" else None
    proof = item["source"]
    sources = {tuple(s) for s in proof["sources"]}
    condition = dict(proof["conditions"])
    if guard is not None:
        condition.update(guard=guard["when"], cover=guard["proof"])
        for stream, game, step in guard["witnesses"]:
            sources.update((stream, game, i) for i in (step-1, step))
    binding = dict(proof["bindings"], stream=row["stream"], step=row["step"], command=command, arm=arm,
                   prefix=row["prefix"], reader=role.event, previous=role.command, offset=role.offset,
                   members=[(i % width, i // width) for i in role.members], transform=exchange.delta,
                   content=role.value, substrate=role.substrate)
    record = dict(family=proof["family"], sources=sorted(sources), bindings=binding, conditions=condition,
                  program=proof["id"], **{k: item[k] for k in ("first_program", "first_binding", "first_command")})
    return dict(record, id=identify(record))


def issue(model, row, prior, register):
    width, screen = prior.width, prior.image
    require(row["before"] == screen.hex() and row["extent"] == [prior.height, width]
            and sorted(row["menu"]) == sorted(prior.menu), "unbound target frame")
    pending = []
    result = {arm: dict(forecasts=[]) for arm in ARMS}
    for original in row["local"]["forecasts"]:
        cmd = tuple(original["command"])
        base = {y*width+x: b for _, x, y, _, b in original["edits"]+original["held"]}
        options = model.decisions(prior.menu, cmd, screen, width, base, protected=original["status"] == "hold")
        if cmd == tuple(row["action"]):
            pending = options
        for arm in ARMS:
            additions = {}
            ids, reads = [], set(original["reads"])
            for item in options:
                p = item["proposal"]
                if arm == "revised":
                    if item["guard"] is None:
                        continue
                    when = item["guard"]["when"]
                    if when.get("experienced", False):
                        seen = model.state.seen[cmd]
                        if seen < row["segment"] and seen not in reads:
                            continue
                        reads.add(seen)
                    if when.get("observed_here", False):
                        reads.add(model.state.here[cmd])
                require(row["segment"] <= p.role.event < row["step"], "crossed local support")
                for site, value in p.edits:
                    if site not in base:
                        require(additions.setdefault(site, value) == value, "divergent programs")
                reads.add(p.role.event)
                record = application(item, row, cmd, arm, width)
                register(record)
                ids.append(record["id"])
            if additions:
                extra = [[0, i % width, i // width, screen[i], v] for i, v in sorted(additions.items())]
                event = dict(original, status="write", edits=original["edits"]+extra, reads=sorted(reads), programs=ids)
            else:
                event = original
            result[arm]["forecasts"].append(event)
    answer = dict(game=row["game"], step=row["step"], prefix=row["prefix"], arms=result)
    return answer, pending


def freeze(root, public, action_path, condition_path, directory):
    actions, conditions = tables(action_path, condition_path)
    directory.mkdir(exist_ok=False, parents=True)
    stats = Counter()
    with gzip.open(public) as data, output(directory/"signed.jsonl.gz") as sink, \
            output(directory/"programs.jsonl.gz") as proofs:
        rows = map(json.loads, data)

        def register(record):
            stats[record["bindings"]["arm"]] += 1
            proofs.write((encode(record)+"\n").encode())

        for stream, batch, game, path in sources(root):
            if batch != "joint":
                continue
            model = restore(actions, conditions, game.split("-")[0])
            prior = None
            for item in events(path):
                if isinstance(item, Issue):
                    command = item.command
                    if command != RESET:
                        row = next(rows)
                        require((row["stream"], row["game"], row["step"], tuple(row["action"])) ==
                                (stream, game, item.step, command), "different public prefix")
                        signed, decisions = issue(model, row, prior, register)
                        sink.write((encode(signed)+"\n").encode())
                        stats["prefixes"] += 1
                    continue
                if command == RESET:
                    model.settle(item.step, command, (), b"", 0, False, item.image)
                else:
                    model.settle(item.step, command, prior.menu, prior.image, prior.width,
                                 item.aligned, item.image, decisions)
                prior = item
        require(next(rows, None) is None, "unused control menus")
    print(encode(stats))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", type=Path)
    parser.add_argument("public", type=Path)
    parser.add_argument("actions", type=Path)
    parser.add_argument("conditions", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    freeze(args.repository, args.public, args.actions, args.conditions, args.output)
