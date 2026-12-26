"""Finite, recursively updated public information states.

Labels are re-bound on every trajectory. A program never stores a game, a
location in a trace, an absolute screen address or the answer to a new issue.
"""
from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations, product

import numpy as np


def require(condition, message):
    if not condition:
        raise ValueError(message)


def signals(command, before, track):
    """Computed only at settlement. The next issue may read the new register."""
    width = before[0][3]
    raw = before[2]
    require(width > 0 and raw and len(raw) % width == 0 and track and len(track) % len(raw) == 0,
            "incomplete state observation")
    origin = np.frombuffer(raw, dtype=np.uint8)
    frames = np.frombuffer(track, dtype=np.uint8).reshape(-1, len(raw))
    visible = np.flatnonzero(origin != frames[-1])
    initial = int(np.count_nonzero(frames[0] != origin))
    edits = initial + int(np.count_nonzero(frames[1:] != frames[:-1]))
    values = set(zip(origin[visible].tolist(), frames[-1, visible].tolist()))
    y, x = divmod(visible, width)
    return dict(action=command[0], command=command, duration=len(frames), changed=len(visible),
                initial=initial, edits=edits, distinct=len(values), transient=int(not len(visible) and edits > 0),
                span_x=int(np.ptp(x))+1 if len(x) else 0, span_y=int(np.ptp(y))+1 if len(y) else 0)


READINGS = ("action", "command", "duration", "changed", "initial", "edits",
            "distinct", "transient", "span_x", "span_y")
EVENTS = ("change", "hold", "restore", "multiframe", "edit", "all")


def occurs(field, sample):
    if field == "all":
        return True
    if field == "change":
        return sample["changed"] > 0
    if field == "hold":
        return sample["edits"] == 0
    if field == "restore":
        return bool(sample["transient"])
    if field == "multiframe":
        return sample["duration"] > 1
    if field == "edit":
        return sample["edits"] > 0
    raise ValueError("unknown state event")


@dataclass(frozen=True, order=True)
class Register:
    """Immutable definition. None of the update operations reads the next command."""
    operation: str
    field: str
    size: int

    def __post_init__(self):
        op = self.operation
        require(type(self.size) is int and self.size > 0, "invalid memory bound")
        if op == "suffix":
            require(self.field in READINGS, "unknown delayed reading")
        else:
            require(self.field in EVENTS and op in ("phase", "age", "run", "seen")
                    and (op != "phase" or self.size > 1)
                    and (op != "seen" or self.size == 1), "invalid recurrent operation")

    def reset(self):
        if self.operation == "suffix":
            return ()
        return -1 if self.operation == "age" else 0

    def update(self, prior, sample):
        if self.operation == "suffix":
            return (*prior, sample[self.field])[-self.size:]
        fired = occurs(self.field, sample)
        if self.operation == "phase":
            return (prior + fired) % self.size
        if self.operation == "seen":
            return int(fired or prior)
        if self.operation == "run":
            return min(prior + 1, self.size) if fired else 0
        return 0 if fired else -1 if prior == -1 else min(prior + 1, self.size)

    def cost(self):
        if self.operation == "suffix":
            # A command has three scalar ports and a family has one.
            return 1 + self.size * (3 if self.field == "command" else 1)
        return 1 + (self.size - 1 if self.operation == "phase" else self.size).bit_length()


def advance(program, state, sample):
    return tuple(p.update(v, sample) for p, v in zip(program, state, strict=True))


def evaluate(program, stream):
    """Yield (prefix, successor) pairs. Each segment begins at a canonical empty register."""
    state = None
    for restart, sample in stream:
        if restart:
            state = tuple(p.reset() for p in program)
        require(state is not None, "missing start of information history")
        updated = advance(program, state, sample)
        yield state, updated
        state = updated


def witnesses(inputs, refined):
    """Only cross distinct native answer classes on the same input fiber."""
    groups = defaultdict(lambda: defaultdict(list))
    for i, (key, answer) in enumerate(zip(inputs, refined, strict=True)):
        if key is not None and answer is not None:
            groups[key][answer].append(i)
    for group in groups.values():
        for a, b in combinations(group.values(), 2):
            yield from product(a, b)


def canonical_labels(values):
    labels = {}
    return tuple(labels.setdefault(v, len(labels)+1) for v in values)


def candidates(stream, endpoints, depth, period):
    """Generate compact columns on demand. Deduplicate equal restricted partitions.

    Query depth and period are search budgets, never an assumption about the
    persistence of a past effect. All truncation is part of the report.
    """
    require(depth >= 1 and period >= 2, "missing state search budget")
    programs = [Register("suffix", field, size) for size in range(1, depth+1) for field in READINGS]
    for event in EVENTS:
        programs.append(Register("seen", event, 1))
        programs.extend(Register("phase", event, q) for q in range(2, period+1))
        if event != "all":
            programs.extend(Register(op, event, q) for op in ("age", "run") for q in range(1, depth+1))
    selected = set(endpoints)
    columns = {}
    require(selected and len(selected) == len(endpoints) and list(endpoints) == sorted(selected)
            and 0 <= min(selected) <= max(selected) < len(stream), "unbound state witnesses")
    # Skip the end of the last segment and all segments containing no witnesses.
    positions = []
    needed = False
    for i in range(max(selected), -1, -1):
        needed = needed or i in selected
        if needed:
            positions.append(i)
        if stream[i][0]:
            needed = False
    positions.reverse()
    require(positions and stream[positions[0]][0], "incomplete witness segment")
    for p in sorted(programs, key=lambda x: (x.cost(), x)):
        state = p.reset()
        values = []
        for i in positions:
            start, sample = stream[i]
            if start:
                state = p.reset()
            if i in selected:
                values.append(state)
            state = p.update(state, sample)
        labels = canonical_labels(values)
        if max(labels) > 1:
            columns.setdefault(labels, p)
    return tuple(columns.values()), tuple(columns), dict(generated=len(programs), retained=len(columns),
                                                        positions=len(positions), projected=len(selected))


def independently_minimize(cuts, costs, count, budget):
    """Direct check via bit sets. Return None when the independent search runs out of work."""
    require(len(cuts) == len(costs), "incomplete costs")
    full = 0
    unique = {}
    for i, bits in enumerate(cuts):
        full |= bits
        if bits:
            unique.setdefault(bits, i)
    members = [i for i in range(count) if full >> i & 1]
    cover = {i: tuple(j for bits, j in unique.items() if bits >> i & 1) for i in members}
    memo = {0: (0, 0, ())}
    spent = 0

    def best(mask):
        nonlocal spent
        if mask in memo:
            return memo[mask]
        pivot = min((i for i in members if mask >> i & 1), key=lambda i: len(cover[i]))
        winner = None
        for j in cover[pivot]:
            spent += 1
            if spent > budget:
                raise OverflowError
            submask = mask & ~cuts[j]
            if submask and winner is not None and winner[0] == 1:
                continue
            size, cost, subset = best(submask)
            trial = (size+1, cost+costs[j], tuple(sorted((*subset, j))))
            if winner is None or trial < winner:
                winner = trial
        memo[mask] = winner
        return winner

    try:
        return best(full), spent
    except (OverflowError, RecursionError):
        return None, spent


class EvidenceIndex:
    """Only an agreed complete process can license a forecast.

    A coarse input is retained in parallel to quantify any loss of coverage.
    On disagreement the fine cells can still be queried. Neither unknowns
    nor withdrawals are silently treated as evidence of a constant output.
    """

    def __init__(self, program=()):
        self.program = tuple(program)
        self.coarse = defaultdict(dict)
        self.fine = defaultdict(dict)
        self.reset()

    def reset(self):
        self.state = tuple(p.reset() for p in self.program)

    def offer(self, before, command):
        key = before, command
        base = self.coarse.get(key, {})
        bound = self.fine.get((key, self.state), {})

        def agreed(rows):
            return next(iter(rows)) if len(rows) == 1 else None
        return agreed(base), agreed(bound), len(base), len(bound)

    def settle(self, before, command, outcome, sample, source):
        key = before, command
        self.coarse[key].setdefault(outcome, source)
        self.fine[key, self.state].setdefault(outcome, source)
        self.state = advance(self.program, self.state, sample)

    @classmethod
    def rebuild(cls, program, records, stream):
        index = cls(program)
        for i, ((s, c, answer), (restart, sample)) in enumerate(zip(records, stream, strict=True)):
            if restart:
                index.reset()
            require(restart or i > 0, "incomplete information prefix")
            index.settle(s, c, answer, sample, i)
        return index
