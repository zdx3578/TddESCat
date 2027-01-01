"""Learn missing operations from failed executions, without a branch vocabulary.

A point is an occurrence of one actual proposed value on one row. It can
belong to several attempts. Neither target labels nor row ids are terminals.
"""
from collections import defaultdict
from dataclasses import dataclass
from itertools import product


def require(value, reason):
    if not value:
        raise ValueError(reason)


def indices(mask):
    while mask:
        low = mask & -mask
        yield low.bit_length() - 1
        mask ^= low


class Diagram:
    def __init__(self, rows):
        self.rows = tuple(tuple(row) for row in rows)
        require(self.rows and self.rows[0], "missing executions")
        self.width = len(self.rows[0])
        columns = [0] * self.width
        owners, values, fibres = [], [], []
        for key, row in enumerate(self.rows):
            require(len(row) == self.width, "inconsistent execution schema")
            seen = {}
            for slot, value in enumerate(row):
                if value not in seen:
                    seen[value] = len(owners)
                    owners.append(key)
                    values.append(value)
                columns[slot] |= 1 << seen[value]
            fibres.append(sum(1 << index for index in seen.values()))
        self.columns = tuple(columns)
        self.owners = tuple(owners)
        self.values = tuple(values)
        self.fibres = tuple(fibres)

    def direct(self, points):
        return sum(1 << key for key, fibre in enumerate(self.fibres) if points & fibre)

    def inverse(self, rows):
        return sum(self.fibres[key] for key in indices(rows))

    def output(self, points):
        if any((points & fibre).bit_count() != 1 for fibre in self.fibres):
            return None
        return tuple(self.values[index] for index in indices(points))

    def evaluate(self, term):
        op, *args = term
        if op == "slot":
            require(len(args) == 1 and 0 <= args[0] < self.width, "unknown source")
            return "point", self.columns[args[0]]
        inputs = tuple(self.evaluate(arg) for arg in args)
        if op in ("union", "minus"):
            (sort, left), (other, right) = inputs
            require(sort == other, "mixed carriers")
            return sort, left | right if op == "union" else left & ~right
        ((sort, value),) = inputs
        if op == "image" and sort == "point":
            return "row", self.direct(value)
        if op == "inverse" and sort == "row":
            return "point", self.inverse(value)
        raise ValueError("unknown or ill-typed operation")


@dataclass(frozen=True)
class Failure:
    rows: tuple
    places: tuple
    decisions: tuple
    membership: tuple


def failures(rows, results):
    """Every union or relative difference preserves equality of membership.
    A pair that violates it is a finite certificate, even at unbounded depth.
    Only compare rows whose own output is attainable somewhere on that row.
    """
    buckets = defaultdict(dict)
    for number, (row, wanted) in enumerate(zip(rows, results, strict=True)):
        if wanted not in row:
            continue
        for value in dict.fromkeys(row):
            membership = tuple(item == value for item in row)
            decision = value == wanted
            buckets[membership].setdefault((decision, tuple(row)), (number, value))
    for membership, group in buckets.items():
        for (decision, row), (number, value) in group.items():
            if decision:
                for (other, peer), (ref, candidate) in group.items():
                    if not other:
                        yield Failure((row, peer), (number, ref), (value, candidate), membership)


def enumerate_terms(diagram, operations):
    """Typed bottom-up search in order of tree size. Stop only at saturation."""
    layers = defaultdict(list)
    known = set()
    pending = [("point", column, ("slot", slot))
               for slot, column in enumerate(diagram.columns)]
    weight = 1
    while weight <= 2 * max(layers, default=0) + 1:
        if weight > 1:
            pending = []
            for sort, mask, term in layers.get(weight - 1, ()):
                if "image" in operations and sort == "point":
                    pending.append(("row", diagram.direct(mask), ("image", term)))
                if "inverse" in operations and sort == "row":
                    pending.append(("point", diagram.inverse(mask), ("inverse", term)))
            for count in range(1, weight - 1):
                for sort, left, first in layers.get(count, ()):
                    for other, right, second in layers.get(weight - count - 1, ()):
                        if sort != other:
                            continue
                        if "minus" in operations:
                            pending.append((sort, left & ~right, ("minus", first, second)))
                        if "union" in operations and left <= right:
                            pending.append((sort, left | right, ("union", first, second)))
        for sort, mask, term in pending:
            if (sort, mask) not in known:
                known.add((sort, mask))
                layers[weight].append((sort, mask, term))
                yield weight, sort, mask, term
        weight += 1


PRIMITIVES = ("union", "minus", "image", "inverse")


def separate(obligation, operations=PRIMITIVES):
    diagram = Diagram(obligation.rows)
    points = tuple(next(index for index in indices(fibre) if diagram.values[index] == value)
                   for fibre, value in zip(diagram.fibres, obligation.decisions, strict=True))
    for point in points:
        require(tuple(bool(mask >> point & 1) for mask in diagram.columns)
                == obligation.membership, "broken obstruction")
    for weight, sort, mask, term in enumerate_terms(diagram, operations):
        if sort == "point" and (mask >> points[0] ^ mask >> points[1]) & 1:
            require(diagram.evaluate(term) == (sort, mask), "derivation not executable")
            return weight, term
    return None


def generalize(first, second):
    """Anti-unify role leaves. No hard-coded slot may survive a transfer."""
    names = {}
    def visit(left, right):
        if left[0] != right[0] or len(left) != len(right):
            return None
        if left[0] == 'slot':
            if left == right:
                return None
            return ("hole", names.setdefault((left[1], right[1]), len(names)))
        children = tuple(visit(a, b) for a, b in zip(left[1:], right[1:], strict=True))
        if None not in children:
            return (left[0], *children)
    result = visit(first, second)
    if result is None or not names:
        return None
    paths = tuple(zip(*names))
    if any(len(set(path)) != len(names) for path in paths):
        return None
    require(instantiate(result, paths[0]) == first and instantiate(result, paths[1]) == second,
            "bad abstraction")
    return result


def instantiate(pattern, assignment):
    if pattern[0] == "hole":
        return ("slot", assignment[pattern[1]])
    return (pattern[0], *(instantiate(child, assignment) for child in pattern[1:]))


def instances(pattern, width):
    def variables(term):
        if term[0] == "hole":
            yield term[1]
        else:
            for child in term[1:]:
                yield from variables(child)
    slots = set(variables(pattern))
    require(slots == set(range(len(slots))) and slots, "unbound method")
    for assignment in product(range(width), repeat=len(slots)):
        yield instantiate(pattern, assignment)


def closure(diagram, additional):
    """Only relative differences and unions. No new search for typed operations."""
    found = {}
    queue = []
    def add(mask, term):
        if mask not in found:
            found[mask] = term
            queue.append(mask)
    for index, mask in enumerate(diagram.columns):
        add(mask, ("slot", index))
    for mask, term in additional:
        require(diagram.evaluate(term) == ("point", mask), "invalid generated input")
        add(mask, term)
    for index, left in enumerate(queue):
        first = found[left]
        for right in queue[:index + 1]:
            second = found[right]
            add(left | right, ("union", first, second))
            add(left & ~right, ("minus", first, second))
            add(right & ~left, ("minus", second, first))
    return found


def total_maps(diagram, family):
    result = {}
    for mask, term in family.items():
        output = diagram.output(mask)
        if output is not None:
            require(diagram.evaluate(term) == ("point", mask), "unreplayable total map")
            result[output] = term
    return result
