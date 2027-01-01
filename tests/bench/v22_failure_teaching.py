"""Method induction on counts of public members. No pixels used as target outputs."""
import argparse
from collections import Counter
from dataclasses import asdict, dataclass
from hashlib import sha1, sha256
from itertools import combinations
import json
from pathlib import Path

from scripts.v22_failure_algebra import (Diagram, Failure, closure, total_maps, failures,
                                         generalize, require, separate)
from tests.bench.v21_unseen_protocol import events, RESET

ORDER = ("final", "binding", "first", "second", "third", "relative")


def games(catalog):
    names = [sorted(name.split("-")[0] for name in catalog[batch]["files"]) for batch in ORDER]
    require(all(row == names[0] and len(set(row)) == len(row) == 25 for row in names),
            "game identities differ")
    return tuple(names[0])


def records(catalog, root, allowed):
    for batch in ORDER:
        entry = catalog[batch]
        for name, expected in sorted(entry["files"].items()):
            game = name.split("-")[0]
            if game not in allowed:
                continue
            path = root / entry["directory"] / name
            data = path.read_bytes()
            require(sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest() == expected,
                    "wrong public archive")
            yield batch, game, name, events(path)


def fingerprint(image):
    return sha256(image).hexdigest()


@dataclass(frozen=True)
class Lesson:
    game: str
    batch: str
    file: str
    step: int
    command: tuple
    frames: tuple
    roles: tuple
    obligation: Failure
    goals: tuple
    term: tuple
    size: int


def learn_one(sources, wanted):
    seen = set()
    for obstacle in failures(sources, wanted):
        left, right = obstacle.places
        result = separate(obstacle)
        if result is None or result[1] in seen:
            continue
        cost, term = result
        # The new distinction must actually solve the two paid obligations.
        sub = Diagram(obstacle.rows)
        goals = (wanted[left], wanted[right])
        mask = sub.evaluate(term)[1]
        require(goals not in total_maps(sub, closure(sub, [])), "false local obstruction")
        require(goals in total_maps(sub, closure(sub, [(mask, term)])), "unrepaired pair")
        seen.add(term)
        yield obstacle, goals, cost, term


def lessons(catalog, root, allowed):
    examples = {}
    counts = Counter()
    for batch, game, name, stream in records(catalog, root, allowed):
        stack = []
        for issue in stream:
            if issue.command == RESET:
                reply = next(stream)
                stack = [(Counter(reply.image), fingerprint(reply.image))]
                continue
            ready = len(stack) == 3
            if ready:
                labels = sorted(set().union(*(hist for hist, _ in stack)))
                sources = tuple(tuple(hist[label] for hist, _ in stack) for label in labels)
            reply = next(stream)
            counts["issued"] += 1
            image = reply.image
            current = (Counter(image), fingerprint(image))
            if not reply.aligned:
                stack = [current]
                continue
            if ready:
                counts["attempts"] += 1
                wanted = tuple(current[0][label] for label in labels)
                counts["unavailable_rows"] += sum(answer not in row for row, answer in
                                                  zip(sources, wanted, strict=True))
                for pair, goals, cost, term in learn_one(sources, wanted):
                    counts["repaired_pair_terms"] += 1
                    examples.setdefault((game, term), Lesson(
                        game, batch, name, issue.step, tuple(issue.command),
                        tuple(frame for _, frame in (*stack, current)),
                        tuple(labels[p] for p in pair.places), pair, goals, term, cost))
            stack = (stack + [current])[-3:]
    return tuple(examples.values()), counts


def derive(examples, withdrawn=()):
    families = {}
    for first, second in combinations(examples, 2):
        if first.game == second.game or {first.game, second.game}.intersection(withdrawn):
            continue
        if not set(first.frames).isdisjoint(second.frames):
            continue
        pattern = generalize(first.term, second.term)
        if pattern is not None:
            families.setdefault(pattern, []).append((first, second))
    return families


def discover(index, root, fold):
    training = games(index)[fold::2]
    examples, counts = lessons(index, root, training)
    families = derive(examples)
    result = []
    for pattern, paths in families.items():
        main = paths[0]
        removed = set(item.game for item in main)
        remaining = tuple(item for item in examples if item.game not in removed)
        support = set(frame for item in main for frame in item.frames)
        remaining = tuple(item for item in remaining if support.isdisjoint(item.frames))
        require(not derive(main, removed), "retired evidence remained active")
        rebuilt = derive(remaining).get(pattern, ())
        result.append(dict(pattern=pattern, parents=[asdict(item) for item in main],
                           paths=len(paths), rebuild=[asdict(item) for item in rebuilt[0]]
                           if rebuilt else []))
    return dict(training=training, counts=counts, roots=len(examples),
                contributors=sorted({item.game for item in examples}), methods=result,
                inspected=[asdict(item) for item in examples])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("index", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("fold", type=int, choices=(0, 1))
    args = parser.parse_args()
    print(json.dumps(discover(json.loads(args.index.read_text()), args.root, args.fold),
                     sort_keys=True))
