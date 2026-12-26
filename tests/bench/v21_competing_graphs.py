"""Finite control with fixed unknown permutations. Public sites are one based."""

from collections import Counter, deque
from dataclasses import dataclass
from hashlib import sha256
from itertools import combinations
from math import comb, factorial, prod
from pathlib import Path
import subprocess
import time

from tests.bench.v21_control_cap_inputs import stamp
from tests.bench.v21_unseen_protocol import require


def normalize(blocks):
    return tuple(sorted((tuple(sorted(a)), tuple(sorted(b))) for a, b in blocks if len(a) > 1 or set(a) != set(b)))


def layout(plan):
    index = {tuple(site): i for i, site in enumerate(plan["sites"], 1)}
    controls = []
    for rule, move in zip(plan["rules"], plan["moves"], strict=True):
        ids = [index[tuple(p)] for p in rule["sites"]]
        groups = []
        for record in rule["blocks"]:
            a, b = [[ids[j-1] for j in record[key]] for key in ("sources", "targets")]
            require(a and len(a) == len(b) and sorted(move[i-1] for i in a) == sorted(b), "inconsistent block")
            groups.append((a, b))
        require(sorted(i for x, _ in groups for i in x) == sorted(i for _, y in groups for i in y) ==
                sorted(set(ids)), "incomplete local diagram")
        require(all(i in ids or i == j for i, j in enumerate(move, 1)), "unproved transfer outside local support")
        op = normalize(groups)
        require(str(mass(op)) == rule["alternatives"], "changed evidence count")
        controls.append(op)
    return tuple(controls)


def mass(operation):
    return prod(factorial(len(x)) for x, _ in operation)


def images(operation, reading, limit):
    """Distinct *observable* outcomes of one command, grouped before expansion.

    The number of permutations in each child is the product of factorials
    of its refined block sizes. No unobserved assignment becomes evidence.
    """
    pieces = []
    count = 1
    for left, right in operation:
        groups = {}
        for i in left:
            groups.setdefault(reading[i-1], []).append(i)
        available = len(right)
        for ids in groups.values():
            count *= comb(available, len(ids))
            available -= len(ids)
        if count > limit:
            return None
        pieces.append((tuple(groups.items()), right))
    board = list(reading)
    out = {}

    def emit(parts, j):
        if j == len(pieces):
            result = tuple(board)
            require(result not in out, "duplicated conditional image")
            out[result] = normalize(parts)
            return
        groups, supplies = pieces[j]

        def choose(i, more, available):
            if i == len(groups):
                emit(more, j+1)
                return
            color, cells = groups[i]
            for chosen in combinations(available, len(cells)):
                for k in chosen:
                    board[k-1] = color
                choose(i+1, [*more, (cells, chosen)], tuple(v for v in available if v not in chosen))
        choose(0, parts, supplies)
    emit([], 0)
    require(len(out) == count and mass(operation) == sum(map(mass, out.values())), "lost matching")
    return out


def extreme(operation, occupied):
    """For each block transfer its occupied count to both extremal target subsets."""
    remaining = set(occupied)
    low, high = [], []
    for members, targets in operation:
        used = remaining.intersection(members)
        if used:
            n = len(used)
            low.extend(targets[:n])
            high.extend(targets[-n:])
            remaining.difference_update(used)
            if not remaining:
                break
    return tuple(sorted([*remaining, *low])), tuple(sorted([*remaining, *high]))


def unique(operation, occupied):
    # Independent test. A partially occupied block has at least two images.
    moved = set()
    rest = set(occupied)
    for x, y in operation:
        cnt = sum(i in rest for i in x)
        if 0 < cnt < len(x):
            return None
        if cnt:
            rest.difference_update(x)
            moved.update(y)
    return tuple(sorted(moved | rest))


def distances(reverse, destination, scope):
    known = {destination: 0}
    todo = deque([destination])
    layers = []
    while todo:
        preceding = set()
        for _ in range(len(todo)):
            v = todo.popleft()
            for i in reverse[v]:
                preceding.add(i)
                if i not in known and (scope is None or i in scope):
                    known[i] = known[v]+1
                    todo.append(i)
        layers.append(sorted(preceding))
    return [known.get(i, -1) for i in range(len(reverse))], layers


@dataclass
class Graph:
    states: list
    index: dict
    columns: list
    goal: tuple
    domain: tuple

    def wire(self):
        n = len(self.states)
        header = [n, len(self.columns), len(self.goal)]
        rows = [header]
        for side in (0, 1):
            rows.append([column[i][side]+1 for i in range(n) for column in self.columns])
        rows.extend([[i+1 for i in s] for s in self.domain])
        return "".join(" ".join(map(str, row))+"\n" for row in rows)

    def direct(self):
        n = len(self.states)
        reverse = [set() for _ in range(n)]
        allowed = []
        for i in range(n):
            for j, column in enumerate(self.columns):
                a, b = column[i]
                if a == b:
                    reverse[a].add(i)
                    allowed.append(i*len(self.columns)+j+1)
        joint = self.index[self.goal]
        scopes = [None, *self.domain] if len(self.domain) > 1 else [None]
        return allowed, [distances(reverse, joint, scope) for scope in scopes]


@dataclass
class Policy:
    key: str
    graph: Graph
    distance: list
    hold: list

    def shortest(self, occupied, preference=()):
        origin = self.graph.index[occupied]
        if self.distance[origin] < 0:
            return None
        states = self.graph.states
        projected = [origin]
        selected = []
        target = self.graph.goal
        preference = tuple(preference)
        remaining = self.distance[origin]
        candidates = {origin: ()}
        stable = None
        # Search only descending edges. Stop as soon as a shortest suffix can
        # preserve one covered target through completion.
        if len(target) > 1:
            for depth in range(remaining+1):
                options = [(site, keys, i, k) for i, keys in candidates.items()
                           for k, site in enumerate(target) if self.hold[k][i] == remaining-depth]
                if options:
                    site, keys, now, slot = min(options)
                    stable = dict(site=site, at=depth)
                    selected = list(keys)
                    break
                nxt = {}
                for v, keys in candidates.items():
                    for j, column in enumerate(self.graph.columns):
                        a, b = column[v]
                        if a == b and self.distance[a] == remaining-depth-1:
                            nxt.setdefault(a, keys+(j,))
                candidates = nxt
            require(stable is not None, "no held suffix")
            route = self.hold[slot]
        else:
            now = origin
            route = self.distance
        while route[now] > 0:
            options = []
            for j, column in enumerate(self.graph.columns):
                a, b = column[now]
                if a == b and route[a] == route[now]-1:
                    options.append(j)
            p = len(selected)
            j = preference[p]-1 if p < len(preference) and preference[p]-1 in options else min(options)
            selected.append(j)
            now = self.graph.columns[j][now][0]
        for j in selected:
            projected.append(self.graph.columns[j][projected[-1]][0])
        require(len(selected) == remaining and states[projected[-1]] == target, "inconsistent shortest path")
        return dict(graph=self.key, keys=[j+1 for j in selected],
                    occupied=[list(states[i]) for i in projected[1:]], stable=stable)


def parse_lines(text):
    for line in text.splitlines():
        tag, *xs = line.split()
        yield tag, [int(x) for x in xs]


def check(graph, text, costs):
    """Compare all GAP projections, every universal preimage and the hold domains."""
    it = parse_lines(text)

    def values(label):
        tag, ns = next(it)
        require(label == tag, "wrong CAP transcript")
        return ns

    rows, direct = graph.direct()
    require(sorted(values("agreement")) == rows, "incomplete successor equalizer")
    costs["agreement_equalizers"] += 1
    costs["agreement_rows"] += len(rows)
    selected = list(graph.domain[0])
    for other in graph.domain[1:]:
        left = values("left")
        right = values("right")
        require(all(1 <= i <= len(selected) for i in left) and all(1 <= j <= len(other) for j in right),
                "invalid pullback projection")
        a = [selected[i-1] for i in left]
        b = [other[j-1] for j in right]
        require(a == b and sorted(a) == sorted(set(selected).intersection(other)), "bad pullback")
        selected = sorted(a)
        costs["pullbacks"] += 1
    require(selected == [graph.index[graph.goal]] and values("joint") == [selected[0]+1], "different goal")
    validated = []
    for expected, levels in direct:
        for layer in levels:
            require(values("preimage") == [i+1 for i in layer], "wrong preimage")
            costs["preimage_equalizers"] += 1
        result = values("distances")
        require(result == expected, "wrong CAP distances")
        costs["checked"] += len(result)
        costs["negative"] += result.count(-1)
        validated.append(result)
    require(values("complete") == [] and next(it, None) is None, "trailing GAP result")
    return validated


class Proof:
    """One native process. An offline reader consumes the same wire in dispatch order."""

    def __init__(self, emit, lookup=None):
        self.emit = emit
        self.lookup = lookup
        self.cost = Counter()
        self.process = None

    def start(self, gap, root, versions):
        cmd = [gap, "-l", root, "-K", "640m", "-o", "576m", "-b", "-q", "-r", "-A", "--quitonbreak", "--alwaystrace",
               Path(__file__).with_name("v21_competing_control.g")]
        self.process = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        require(self.process.stdout.readline().split() == ["versions", *versions], "unexpected GAP")

    def finish(self):
        if self.process is not None:
            self.process.stdin.write("0\n")
            self.process.stdin.flush()
            require(self.process.stdout.readline().strip() == "done" and self.process.wait() == 0, "unfinished GAP")
            self.process.stdin.close()
            self.process.stdout.close()
        else:
            require(next(self.lookup, None) is None, "trailing diagram")

    def solve(self, graph):
        wire = graph.wire()
        key = sha256(wire.encode()).hexdigest()
        if self.process is not None:
            ts = time.perf_counter_ns()
            self.process.stdin.write(wire)
            self.process.stdin.flush()
            lines = []
            while True:
                line = self.process.stdout.readline()
                require(line, "GAP stopped")
                lines.append(line)
                if line == "complete\n":
                    break
            text = "".join(lines)
            self.cost["native_ns"] += time.perf_counter_ns()-ts
            self.emit(dict(key=key, request=wire, reply=text))
        else:
            record = next(self.lookup)
            require(record["key"] == key and record["request"] == wire, "unknown diagram")
            text = record["reply"]
        results = check(graph, text, self.cost)
        self.cost.update(diagrams=1, sent=len(wire), received=len(text),
                         vertices=len(graph.states), rows=len(graph.states)*len(graph.columns))
        return Policy(key, graph, results[0], results[1:])


class Graphs:
    def __init__(self, proof, limit=65536):
        self.proof = proof
        self.limit = limit
        self.memberships = {}
        self.columns = {}
        self.policies = {}
        self.cost = Counter()

    def build(self, sites, goal, ops):
        require(goal and tuple(sorted(set(goal))) == goal and comb(sites, len(goal)) <= self.limit,
                "invalid or excessive occupation space")
        key = (sites, goal, ops)
        self.cost["requests"] += 1
        if key in self.policies:
            return self.policies[key]
        root = (sites, len(goal))
        if root not in self.memberships:
            states = list(combinations(range(1, sites+1), len(goal)))
            self.memberships[root] = states, {s: i for i, s in enumerate(states)}
        states, index = self.memberships[root]
        domains = tuple(tuple(i for i, s in enumerate(states) if p in s) for p in goal)
        entries = []
        for op in ops:
            ident = root, op
            if ident not in self.columns:
                column = []
                for s in states:
                    lo, hi = extreme(op, s)
                    require((lo if lo == hi else None) == unique(op, s), "inconsistent universal successor")
                    column.append((index[lo], index[hi]))
                self.cost["column_rows"] += len(column)
                self.columns[ident] = column
            entries.append(self.columns[ident])
        graph = Graph(states, index, entries, goal, domains)
        if self.proof is None:
            _, direct = graph.direct()
            value = Policy(stamp(key), graph, direct[0][0], [item[0] for item in direct[1:]])
        else:
            value = self.proof.solve(graph)
        self.policies[key] = value
        return value
