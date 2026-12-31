"""Independent observation-space oracle. Keep actual sets and refine by
continuations, without consuming the native supports or their partition.
"""
from dataclasses import dataclass
from collections import defaultdict

from scripts.v22_operational import require


def labels(rows):
    names = {}
    return [names.setdefault(value, len(names)+1) for value in rows]


@dataclass(frozen=True)
class Interface:
    states: list
    paths: list
    members: list
    partition: list
    trace: list
    strict: list
    work: int

    def decompose(self, i):
        return [self.members[p][0] for p in self.paths[i]]


def interface(sample, column, use="exists", budget=None):
    require(column in (1, 2, 3) and use in ("exists", "count", "identity") and len(sample.windows)
            and sample.prior.size, "invalid whole consumer")
    groups = defaultdict(list)
    for site, word in sorted(sample.words.items()):
        require(0 < site <= sample.prior.size and word, "unbound member")
        groups[frozenset(row[column-1] for row in word)].append(site)
    if len(sample.words) < sample.prior.size:
        groups[frozenset()] = [next(i for i in range(1, sample.prior.size+1) if i not in sample.words)]
    universe = (frozenset(range(1, len(sample.windows)+1)) if column == 1
                else frozenset().union(*groups))
    # Descending tuples compare by the highest differing witness. This
    # reproduces the ordinal order independently of the packed encoding.
    letters = sorted(groups, key=lambda item: sorted(item, reverse=True))
    states = [universe]
    paths = [()]
    known = {universe: 0}
    transitions = []
    work = 0
    for origin, state in enumerate(states):
        if state:
            work += len(letters)
            if budget is not None and work > budget:
                return None
        result = []
        for slot, letter in enumerate(letters):
            value = state & letter
            if value not in known:
                known[value] = len(states)
                states.append(value)
                paths.append(paths[origin]+(slot,))
            result.append(known[value])
        transitions.append(result)
    observe = {"exists": bool, "count": len, "identity": frozenset}[use]
    partition = labels(map(observe, states))
    trace = [max(partition)]
    while True:
        new = labels((partition[i], tuple(partition[j] for j in destinations))
                     for i, destinations in enumerate(transitions))
        if partition == new:
            break
        require(max(new) > trace[-1], "unstable refinement")
        partition = new
        trace.append(max(new))
    representatives = {}
    for i, key in enumerate(partition):
        representatives.setdefault(key, i)
    strict = [i for i in representatives.values() if states[i] and len(paths[i]) >= 2]
    return Interface(states, paths, [groups[k] for k in letters], partition, trace, strict, work)
