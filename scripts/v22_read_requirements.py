"""Independent verification of the bounded colour requirements in ReadRequirements.jl.

A matrix contains one column per physical input. The final row is the
pre-dispatch reading. All preceding observations have labels. The catalogue
on complete colour columns at depth two permits equality followed by a
conditional colour choice. Only the first depth with solutions is entitled
to supply a program.
"""
from collections import Counter
from functools import lru_cache

import numpy as np


def _integer(x):
    return type(x) is int or isinstance(x, np.integer)


def _addresses(sites, table):
    sites = list(sites)
    if any(not _integer(i) or i < 0 for i in sites):
        raise ValueError("invalid address")
    addresses = list(map(int, sites))
    if (len(set(addresses)) != len(addresses) or not isinstance(table, np.ndarray) or table.ndim != 2
            or table.dtype != np.uint8 or not len(table) or table.shape[1] != len(addresses)):
        raise ValueError("unbound colour table")
    return addresses


def _program(witness):
    ports = sorted(set(witness))
    if len(witness) == 1:
        return dict(sites=ports, ops=[], root=1)
    a, b, left, right = (ports.index(site)+1 for site in witness)
    guard = len(ports)+1
    return dict(sites=ports, ops=[["equal_colour", sorted([a, b])],
                                 ["select_colour", [guard, left, right]]], root=guard+1)


def evaluate(program, sites, table):
    """Rebind a canonical witness to the supplied addresses, in any column order."""
    addresses = _addresses(sites, table)
    if type(program) is not dict or set(program) != {"sites", "ops", "root"}:
        raise ValueError("invalid read program")
    ports, ops, root = program["sites"], program["ops"], program["root"]
    if (type(ports) is not list or any(type(x) is not int for x in ports)
            or not 1 <= len(ports) <= 4 or ports != sorted(set(ports))
            or not set(ports).issubset(addresses) or type(ops) is not list or type(root) is not int):
        raise ValueError("unbound read program")
    data = [table[:, addresses.index(k)] for k in ports]
    if not ops and len(ports) == root == 1:
        return data[0].tolist()
    if len(ops) != 2 or root != len(ports)+2:
        raise ValueError("invalid read program depth")
    for node, (name, width) in zip(ops, (("equal_colour", 2), ("select_colour", 3))):
        if (type(node) is not list or len(node) != 2 or type(node[0]) is not str or node[0] != name
                or type(node[1]) is not list or len(node[1]) != width or any(type(i) is not int for i in node[1])):
            raise ValueError("invalid typed operation")
    a, b = ops[0][1]
    guard, left, right = ops[1][1]
    if a > b or guard != root-1 or {a, b, left, right} != set(range(1, guard)):
        raise ValueError("unbound operand")
    return np.where(data[a-1] == data[b-1], data[left-1], data[right-1]).tolist()


@lru_cache(maxsize=32)
def _pairs(count):
    # Column-major symmetric pairs, including the diagonal. Generate only
    # the prefix that fits, even when the full triangle would be enormous.
    left, right = [], []
    while len(left) < count:
        j = right[-1]+1 if right else 0
        extent = min(j+1, count-len(left))
        left.extend(range(extent))
        right.extend([j]*extent)
    return np.asarray(left, np.intp), np.asarray(right, np.intp)


class _Exhausted(Exception):
    pass


class _Search:
    def __init__(self, budget):
        self.budget = budget
        self.spent = 0
        self.calls = 0
        self.probes = set()
        self.ports = []
        self.counts = Counter()
        self.witness = {}

    def charge(self, amount):
        if amount > self.budget - self.spent:
            raise _Exhausted
        self.spent += amount

    def probe(self, key):
        self.charge(1)
        self.probes.add(key)

    def result(self, failure=None):
        complete = failure is None
        status = failure or ("no_match" if not self.counts else "agreed" if len(self.counts) == 1 else "split")
        return dict(status=status, spent=self.spent, calls=self.calls+len(self.probes),
                    classes=len(self.ports) if complete else None,
                    solutions=str(sum(self.counts.values())) if complete else None,
                    counts=[[v, str(self.counts[v])] for v in sorted(self.counts)] if complete else [],
                    program=_program(next(iter(self.witness.values()))) if status == "agreed" else None)

    def guards(self, columns):
        """Bind distinct truth vectors, their physical weights and first inputs."""
        size, width = columns.shape
        total = size*(size+1)//2
        count = min(total, (self.budget-self.spent)//width)
        self.charge(count*width)
        i, j = _pairs(count)
        u, v = columns[i], columns[j]
        pairs = (u.astype(np.uint16) << 8) | v
        self.calls = int(np.count_nonzero(np.bincount(pairs.ravel())))
        if count != total:
            raise _Exhausted
        guards = {}
        bits = np.packbits(u == v, axis=1, bitorder="little")
        for x, y, column in zip(i.tolist(), j.tolist(), bits):
            mask = int.from_bytes(column, "little")
            nx, ny = len(self.ports[x]), len(self.ports[y])
            ways = nx*(nx+1)//2 if x == y else nx*ny
            if mask in guards:
                guards[mask][0] += ways
            else:
                guards[mask] = [ways, self.ports[x][0], self.ports[y][0]]
        return guards

    def first(self, ids):
        return self.ports[(ids & -ids).bit_length()-1][0]

    def weight(self, ids):
        total = 0
        while ids:
            bit = ids & -ids
            total += len(self.ports[bit.bit_length()-1])
            ids ^= bit
        return total

    def select(self, columns, answers, guards):
        # A pending branch denotes sets of possible arguments, never a
        # product. Probe the condition first. Restrict just the argument
        # actually demanded by it. Visiting by first producing column also
        # fixes which call is charged at a budget boundary.
        full = (1 << len(columns))-1
        pending = [(list(guards), full, full)]
        for row, values in enumerate(zip(*columns)):
            after = []
            partitions = {}
            for k, value in enumerate(values):
                partitions[value] = partitions.get(value, 0) | (1 << k)
            bit = 1 << row
            for options, left, right in pending:
                self.probe((None, None))
                self.charge(len(options))
                choices = {}
                for mask in options:
                    choices.setdefault(bool(mask & bit), []).append(mask)
                for truth, group in choices.items():
                    self.probe((truth, None))
                    domain = left if truth else right
                    self.charge(domain.bit_count())
                    active = [(value, mask & domain) for value, mask in partitions.items() if mask & domain]
                    active.sort(key=lambda item: item[1] & -item[1])
                    for value, ports in active:
                        self.probe((truth, value))
                        lhs, rhs = (ports, right) if truth else (left, ports)
                        if row < len(answers):
                            if answers[row] == value:
                                after.append((group, lhs, rhs))
                            continue
                        multiplicity = sum(guards[g][0] for g in group)
                        self.counts[value] += multiplicity*self.weight(lhs)*self.weight(rhs)
                        if value not in self.witness:
                            _, a, b = guards[group[0]]
                            self.witness[value] = [a, b, self.first(lhs), self.first(rhs)]
            pending = after
            if not pending:
                break

    def run(self, sites, table, answers):
        if table.size > self.budget:
            return self.result("incomplete")
        if not sites or not answers:
            return self.result("unknown")
        self.charge(table.size)
        groups = {}
        for site, column in zip(sites, np.ascontiguousarray(table.T)):
            groups.setdefault(bytes(column), []).append(site)
        self.ports = list(groups.values())
        for column, aliases in groups.items():
            if column[:-1] == answers:
                self.counts[column[-1]] += len(aliases)
                self.witness[column[-1]] = [aliases[0]]
        if not self.counts:
            columns = list(groups)
            matrix = np.frombuffer(b"".join(columns), np.uint8).reshape(len(groups), len(table))
            self.select(columns, answers, self.guards(matrix))
        return self.result()


def solve(sites, table, answers, budget=65536):
    """Recompute the colour fragment, including charges for an interrupted search."""
    addresses = _addresses(sites, table)
    if (type(budget) is not int or budget <= 0 or len(answers)+1 != len(table)
            or any(not _integer(x) or not 0 <= x <= 255 for x in answers)):
        raise ValueError("invalid requirement budget or labels")
    search = _Search(budget)
    try:
        return search.run(addresses, table, bytes(map(int, answers)))
    except _Exhausted:
        return search.result("incomplete")
