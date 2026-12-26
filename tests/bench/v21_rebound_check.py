"""Reconstruct every historical dispatch independently of the generator and its counters."""
import argparse
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
from pathlib import Path

from scripts.v21_dimension_program import encode, identify, require
from tests.bench.v21_rebound_sources import sources
from tests.bench.v21_unseen_protocol import Issue, RESET, events

ARMS = ("local", "shared", "revised")


def expand(entry, record, previous, screen, width, menu, command):
    """Recompute both read and write legs from the two public input frames."""
    step, action, prior = previous
    require(step == entry["reader"] and tuple(entry["command"]) == action, "unbound observation")
    indices, vector, u, v = entry["role"]
    require(action[1:] == command[1:] == (-1, -1) and u != v and screen.count(u) <= screen.count(v),
            "invalid role")
    now = [i for i, (a, b) in enumerate(zip(prior, screen, strict=True)) if a == v and b == u]
    was = [i for i, (a, b) in enumerate(zip(prior, screen, strict=True)) if a == u and b == v]
    require(indices and now == indices and len(now) == len(was) and
            all([j % width-i % width, j//width-i//width] == vector for i, j in zip(was, now, strict=True)),
            "unexplained source binding")
    legal = sorted(k for k in menu if 1 <= k <= 5)
    a, b = legal.index(action[0]), legal.index(command[0])
    c = entry["power"]
    require(entry["ports"] == [a, b] and record["bindings"] == dict(old_port=a, new_port=b, quarter_turns=c)
            and c in range(4), "unbound transformation")
    x, y = vector
    dx, dy = ((x, y), (-y, x), (-x, -y), (y, -x))[c]
    result = {i: v for i in indices}
    for i in indices:
        j = i + dx + dy*width
        require(0 <= i % width+dx < width and 0 <= j < len(screen)
                and screen[j] == v and j not in result, "unmeasured destination")
        result[j] = u
    require(sorted(map(list, result.items())) == entry["proposal"], "altered output")
    return set(result.items())


def score(actual, original, predicted):
    """Use an exact set intersection on position and final colour."""
    additions = predicted-original
    return Counter(steps=1, writes=len(predicted), actual=len(actual), correct=len(predicted & actual),
                   exact=int(bool(actual) and predicted == actual), nonempty=int(bool(actual)),
                   new_correct=len(additions & actual), new_wrong=len(additions-actual),
                   false_empty=int(not actual and bool(predicted)), changed=int(predicted != original),
                   gained=int(bool(actual) and predicted == actual != original),
                   lost=int(bool(actual) and predicted != actual == original),
                   new_false_empty=int(not actual and bool(predicted) and not original))


def check(root, batch, folder, programs, filters, unique):
    summary = json.loads((folder/"summary.json").read_text())
    by_arm = defaultdict(Counter)
    totals = Counter()
    with gzip.open(folder/"issued.jsonl.gz") as f:
        issued = map(json.loads, f)
        for stream, name, game, source in sources(root):
            if name != batch:
                continue
            family = game.split("-")[0]
            policy = {p["id"]: p for p in programs["folds"][family]["programs"]}
            guards = filters["folds"][family]["guards"]
            history = sha256(game.encode())
            prior = previous = None
            experienced = set()
            for event in events(source):
                if isinstance(event, Issue):
                    command = event.command
                    history.update(encode(command).encode())
                    if command == RESET:
                        continue
                    row = next(issued)
                    totals["issued"] += 1
                    require((row["game"], row["stream"], row["step"], tuple(row["command"]), row["width"]) ==
                            (game, stream, event.step, command, prior.width), "wrong dispatch")
                    original = set(map(tuple, row["local"]))
                    current = {arm: original.copy() for arm in ARMS}
                    for x in row["extensions"]:
                        require(previous is not None and not row["protected"] and
                                x["input"]["experienced"] == (command in experienced), "lost prior context")
                        record = policy[x["parameter"]]
                        require(record["family"] == family and
                                all(g.split("-")[0] != family for _, g, _ in record["sources"]), "label leak")
                        writes = expand(x, record, previous, prior.image, prior.width, prior.menu, command)
                        current["shared"].update(writes)
                        if x["guard"]:
                            require(any(g["proof"] == x["guard"] and g["when"] == x["when"] and
                                        all(x["input"][k] == v for k, v in g["when"].items()) and
                                        all(t.split("-")[0] != family for _, t, _ in g["witnesses"])
                                        for g in guards), "unauthorised guard")
                            current["revised"].update(writes)
                    for edits in current.values():
                        require(len(dict(edits)) == len(edits) and all(0 <= i < len(prior.image) and
                                prior.image[i] != v for i, v in edits), "invalid write")
                    continue
                if event.aligned:
                    actual = {(k, b) for k, (a, b) in enumerate(zip(prior.image, event.image, strict=True)) if a != b}
                    for arm, edits in current.items():
                        marks = score(actual, original, edits)
                        by_arm[arm].update(marks)
                        if arm != "local" and edits != original:
                            prefix = history.hexdigest()
                            value = (family, event.step, marks, sorted(original), sorted(edits), sorted(actual))
                            require(unique[arm].setdefault(prefix, value) == value, "identical prefix diverged")
                    previous = (event.step, command, prior.image)
                    experienced.add(command)
                else:
                    if command != RESET:
                        totals["isolated" if command[0] == 7 else "boundary"] += 1
                    previous = None
                history.update(encode((event.current, sorted(event.menu), len(event.pixels))).encode())
                history.update(event.pixels)
                prior = event
        require(next(issued, None) is None and by_arm == summary["metrics"]["all"]
                and totals == summary["totals"], "unaccounted dispatch")
    return dict(by_arm)


def audit(root, directory, parameters, conditions):
    programs = json.loads(parameters.read_text())
    guards = json.loads(conditions.read_text())
    require(identify(programs) == guards["parameters"], "unbound parameters")
    unique = defaultdict(dict)
    totals = {name: check(root, name, directory/name, programs, guards, unique)
              for name in sorted({s[1] for s in sources(root)})}
    costs = defaultdict(lambda: defaultdict(Counter))
    for arm, prefixes in unique.items():
        for family, _, marks, *_ in prefixes.values():
            for section in ("all", family):
                costs[arm][section].update(marks)
    print(encode(dict(batches=totals, unique_changed_prefixes=costs)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("repository", "directory", "parameters", "conditions"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    audit(args.repository, args.directory, args.parameters, args.conditions)
