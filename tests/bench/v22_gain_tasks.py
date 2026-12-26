"""Closed, disjoint public tasks for calculating separating reads.

Only the independent driver knows the archive identity, party, event
numbers, prefix cut, decision arguments and absolute addresses.
"""
from collections import Counter
from dataclasses import dataclass
from itertools import combinations
import json

from scripts.v21_capture_identity import file_digest
from scripts.v22_operational import digest, require
from tests.bench.v22_partition_audit import canonical
from tests.bench.v22_task_cut import EXPERIMENT, assign, records


@dataclass(frozen=True)
class Observation:
    step: int
    commands: tuple
    before: bytes
    answer: tuple


def population():
    path = EXPERIMENT/"final"/"summary.json"
    captures = json.loads(path.read_bytes())["captures"]
    checksum = file_digest(path)
    return dict(archive=checksum, captures=captures, rounds=assign(captures, checksum))


def cells(frame):
    # Julia's public cell order, row varying first.
    return bytes(v for column in zip(*frame, strict=True) for v in column)


def windows(game, checksum, counts):
    """After each closed five-step cut and at the tail, ask for a refinement.

    An unaligned settlement ends the task. No intervention, level boundary
    or undo is silently interpreted as a repeated holding observation.
    """
    path = EXPERIMENT/"final"/"public"/(game+".jsonl.gz")
    stream = records(path, checksum)
    previous = image = size = None
    rows, cut = [], 0
    for issue in stream:
        reply, settlement = next(stream), next(stream)
        require(reply["kind"] == "receipt" and settlement["kind"] == "settlement", "open command")
        observation = reply["value"]
        frame = observation["frame"][-1]
        end = cells(frame)
        if issue["kind"] == "reset":
            command = 0
        else:
            require(issue["kind"] == "dispatch", "bad issue")
            command = issue["value"]["action"][0]
            counts["paid"] += 1
        continuous = settlement["value"]["aligned"]
        counts["aligned"] += int(continuous)
        if not continuous or command in (0, 7):
            if len(rows) > cut:
                yield tuple(rows)
            previous = None
            rows, cut = [], 0
        else:
            require(image is not None and size == (len(frame), len(frame[0])), "incompatible observation")
            if previous is not None:
                changes = tuple((i, a, b) for i, (a, b) in enumerate(zip(image, end, strict=True)) if a != b)
                rows.append(Observation(counts["paid"], (command, previous), image, changes))
                counts["rows"] += 1
            previous = command
            if counts["paid"] % 5 == 0 and len(rows) > cut:
                yield tuple(rows)
                cut = len(rows)
        image, size = end, (len(frame), len(frame[0]))
    if len(rows) > cut:
        yield tuple(rows)


def separation(group, answer, rows):
    # This exhaustive verifier is intentionally separate from the online
    # two-representative search for a differing input.
    conflicts = 0
    for i, j in combinations(range(len(group)), 2):
        if group[i] != group[j] or answer[i] == answer[j]:
            continue
        conflicts += 1
        left, right = rows[i].before, rows[j].before
        if left != right:
            sites = tuple(k for k, (a, b) in enumerate(zip(left, right, strict=True)) if a != b)
            return (i, j), sites
    return None, conflicts


def pair_table(group, readings, answer):
    """Literal enumeration for each distinct column. All four obligations."""
    pairs = [(i, j, answer[i] == answer[j]) for i, j in combinations(range(len(group)), 2)
             if group[i] == group[j]]
    target_same = sum(t for _, _, t in pairs)
    for column in readings:
        equal = both = 0
        for i, j, same in pairs:
            if column[i] == column[j]:
                equal += 1
                both += same
        yield [len(pairs), equal, target_same, both]


def bind(readings):
    symbols = {}
    aliases = [symbols.setdefault(canonical(col), len(symbols)+1) for col in readings]
    return list(symbols), aliases


def problem(group, answer, rows):
    witness, sites = separation(group, answer, rows)
    if witness is None:
        return None, sites
    columns, origin = bind(tuple(row.before[k] for row in rows) for k in sites)
    return dict(group=group, answer=answer, witness=witness, sites=sites, columns=columns, origin=origin), 0


def consume(question, gain):
    require(len(gain) == len(question["sites"]) and max(gain) > 0, "no separating program")
    top = max(gain)
    ties = [i for i, g in enumerate(gain) if g == top]
    selected = ties[0]
    col = question["columns"][question["origin"][selected]-1]
    result = canonical(zip(question["group"], col, strict=True))
    require(len(set(result)) > len(set(question["group"])), "gain did not refine the answer")
    i, j = question["witness"]
    require(result[i] != result[j], "winner missed the generating obstruction")
    return result, dict(address=question["sites"][selected], gain=top, ties=[question["sites"][i] for i in ties],
                        partition=result)


def tasks(games, checksums, compute, report):
    """A generated program determines the evidence actually consumed next."""
    for game in games:
        counts = Counter()
        for rows in windows(game, checksums[game], counts):
            group = canonical(row.commands for row in rows)
            answer = canonical(row.answer for row in rows)
            trace = []
            while True:
                question, conflicts = problem(group, answer, rows)
                if question is None:
                    break
                program = compute(question)
                group, used = consume(question, program["gains"])
                counts.update(programs=1, definitions=len(question["sites"]),
                              readings=len(question["columns"]), ties=len(used["ties"]))
                trace.append(dict(question=digest(question), program=program, consumed=used))
            counts.update(windows=1, unresolved=conflicts, factored=int(conflicts == 0))
            report(dict(game=game, capture=checksums[game], support=[row.step for row in rows], trace=trace,
                        partition=group, unresolved=conflicts))
        yield game, dict(counts)
