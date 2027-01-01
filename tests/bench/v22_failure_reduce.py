"""Second elimination. Reduce failed executions, solve the reduced goal end to end.

No point-pair predicate, prescribed number of examples, target feature, or
operator sequence. The grammar and the use of minimal failure cores remain given.
"""
import argparse
from collections import Counter
from dataclasses import asdict, dataclass
from functools import lru_cache
from itertools import product
import json
from pathlib import Path
from unittest.mock import patch

from scripts.v22_failure_algebra import (Diagram, PRIMITIVES, closure, enumerate_terms,
    indices, require, total_maps)
from tests.bench.v21_unseen_protocol import RESET
from tests.bench.v22_failure_teaching import derive, fingerprint, games, records


def unanswerable(rows, success, universe):
    alive = universe
    for index in rows:
        alive &= success[index]
    return alive == 0


def cores(success, size):
    """All inclusion-minimal failing subsets, up to identical test outcomes."""
    universe = (1 << size) - 1
    distinct = tuple(dict.fromkeys(success))
    first = tuple(success.index(mask) for mask in distinct)
    pending, seen, returned = [first], set(), set()
    while pending:
        group = pending.pop()
        if group in seen:
            continue
        seen.add(group)
        if not unanswerable(group, success, universe):
            continue
        core = group
        for index in group:
            rest = tuple(key for key in core if key != index)
            if unanswerable(rest, success, universe):
                core = rest
        if core not in returned:
            returned.add(core)
            yield core
        for index in core:
            pending.append(tuple(key for key in group if key != index))


def normalize(row, goal):
    # Pure alpha-renaming on one execution. A new goal has no input occurrence.
    names = {value: index for index, value in enumerate(dict.fromkeys(row))}
    return tuple(names[value] for value in row), names.get(goal, len(names))


@lru_cache(maxsize=None)
def old_programs(width):
    diagram = Diagram(product(range(width), repeat=width))
    return tuple(closure(diagram, []).values())


@lru_cache(maxsize=None)
def passed(normalized):
    row, goal = normalized
    sample = Diagram((row,))
    return sum(1 << index for index, program in enumerate(old_programs(len(row)))
               if sample.output(sample.evaluate(program)[1]) == (goal,))


def subterms(term):
    yield term
    if term[0] != "slot":
        for part in term[1:]:
            yield from subterms(part)


def size(term):
    return sum(1 for _ in subterms(term))


@lru_cache(maxsize=None)
def repair(normalized):
    rows, goals = zip(*normalized)
    sample = Diagram(rows)
    for cost, sort, value, program in enumerate_terms(sample, PRIMITIVES):
        if sort == "point" and sample.output(value) == goals:
            require(size(program) == cost, "cost mismatch")
            # Retain a shortest reusable fragment which restores the entire failed task.
            for fragment in sorted(dict.fromkeys(subterms(program)), key=size):
                kind, produced = sample.evaluate(fragment)
                if kind != "point":
                    continue
                solutions = total_maps(sample, closure(sample, [(produced, fragment)]))
                if goals in solutions:
                    return program, fragment, solutions[goals]
            raise AssertionError("full program lost")
    return None


@dataclass(frozen=True)
class Trace:
    game: str
    batch: str
    file: str
    step: int
    command: tuple
    frames: tuple
    roles: tuple
    rows: tuple
    goals: tuple
    complete: tuple
    term: tuple
    reused: tuple
    deletion: tuple


def solve(rows, goals):
    tasks = tuple(normalize(row, answer) for row, answer in zip(rows, goals, strict=True))
    success = tuple(map(passed, tasks))
    width = len(old_programs(len(rows[0])))
    for core in cores(success, width):
        deletion = []
        for removed in core:
            alive = (1 << width) - 1
            for item in core:
                if item != removed:
                    alive &= success[item]
            require(alive, "nonminimal failure")
            deletion.append(next(indices(alive)))
        yield core, tuple(deletion), repair(tuple(tasks[index] for index in core))


def train(catalog, root, fold):
    training = games(catalog)[fold::2]
    examples, summary, refusals = {}, Counter(), {}
    for batch, game, name, stream in records(catalog, root, training):
        stack = []
        for issue in stream:
            if issue.command == RESET:
                image = next(stream).image
                stack = [(Counter(image), fingerprint(image))]
                continue
            ready = len(stack) == 3
            if ready:
                labels = sorted(set().union(*(counts for counts, _ in stack)))
                rows = tuple(tuple(hist[label] for hist, _ in stack) for label in labels)
            reply = next(stream)
            summary["issued"] += 1
            current = Counter(reply.image), fingerprint(reply.image)
            if not reply.aligned:
                stack = [current]
                continue
            if ready:
                summary["opportunities"] += 1
                goals = tuple(current[0][label] for label in labels)
                ok = True
                for core, deletion, result in solve(rows, goals):
                    ok = False
                    key = ("solved/" if result else "unresolved/") + str(len(core))
                    summary[key] += 1
                    inputs = tuple(rows[index] for index in core)
                    desired = tuple(goals[index] for index in core)
                    roles = tuple(labels[index] for index in core)
                    if result is None:
                        refusals.setdefault(key, dict(inputs=inputs, desired=desired, roles=roles,
                                                      batch=batch, file=name, step=issue.step))
                        continue
                    program, method, rebuilt = result
                    examples.setdefault((game, method), Trace(game, batch, name, issue.step,
                        tuple(issue.command), tuple(frame for _, frame in (*stack, current)),
                        roles, inputs, desired, program, method, rebuilt, deletion))
                summary["old_total"] += int(ok)
            stack = (stack + [current])[-3:]
    retained = tuple(examples.values())
    result = []
    for pattern, paths in derive(retained).items():
        original = paths[0]
        blocked = set(item.game for item in original)
        prior = set(frame for item in original for frame in item.frames)
        require(not derive(original, blocked), "removed instruction still supported")
        independent = tuple(item for item in retained if item.game not in blocked
                            and prior.isdisjoint(item.frames))
        # Recompute from retained independent traces, with no cached solution.
        repair.cache_clear()
        passed.cache_clear()
        old_programs.cache_clear()
        for item in independent:
            normalized = tuple(normalize(row, answer) for row, answer
                               in zip(item.rows, item.goals, strict=True))
            require(repair(normalized) == (item.complete, item.term, item.reused),
                    "cold reconstruction mismatch")
        new = derive(independent).get(pattern, ())
        result.append(dict(pattern=pattern, parents=[asdict(item) for item in original],
                           paths=len(paths), rebuild=[asdict(item) for item in new[0]] if new else []))
    return dict(training=training, counts=summary, methods=result,
                refusal_examples=refusals, inspected=[asdict(item) for item in retained])


def forbid(*args, **kwargs):
    raise AssertionError("withdrawn discovery path used")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("index", type=Path)
    cli.add_argument("root", type=Path)
    cli.add_argument("fold", type=int, choices=(0, 1))
    args = cli.parse_args()
    with patch("tests.bench.v22_failure_teaching.learn_one", forbid), \
         patch("scripts.v22_failure_algebra.failures", forbid), \
         patch("scripts.v22_failure_algebra.separate", forbid):
        report = train(json.loads(args.index.read_text()), args.root, args.fold)
    print(json.dumps(report, sort_keys=True))
