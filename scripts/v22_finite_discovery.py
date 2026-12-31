"""Independent replay of typed integer, order and finite projection synthesis.

No task-specific spatial or temporal operator is imported or registered.
Only the exact, finite program layer named in the certificate is compared.
"""
from itertools import chain, product
from numbers import Integral

from scripts.v22_operational import digest, require

LANGUAGE = "finite/int/order/v1"
OPERATORS = ("plus", "times", "quotient")
# The role indexes are the caller's public tuple interface, starting at 1.
SORTS = ("integer", "integer", "label", "label")


class Incomplete(Exception):
    pass


class Budget:
    def __init__(self, allowance):
        self.allowance = allowance
        self.calls = 0
        self.rows = 0

    def charge(self):
        if self.calls >= self.allowance:
            raise Incomplete
        self.calls += 1

    def fit(self, point, expected):
        self.rows += 1
        return point == expected


def number(x):
    require(isinstance(x, Integral) and not isinstance(x, bool) and 0 <= x <= 2147483647, "unbound ordinal")
    return int(x)


def normalized(blocks, extent, frame):
    if frame is not None:
        size = [len(frame), len(frame[0])]
        require(all(len(row) == size[1] for row in frame), "ragged frame")
        if extent is None:
            extent = size
        require(list(extent) == size, "unproved extent")
    if extent is not None:
        extent = list(map(number, extent))
        require(len(extent) == 2 and min(extent) > 0, "empty finite domain")
    result = []
    for block in blocks:
        rows = []
        seen = set()
        for entry in block:
            x, y, old, new = map(number, entry)
            require((x, y) not in seen and old != new, "not an edit occurrence")
            if extent is not None:
                require(x < extent[1] and y < extent[0], "edit escaped observed domain")
            seen.add((x, y))
            rows.append((x, y, old, new))
        result.append(sorted(rows, key=lambda r: (r[1], r[0])))
    return result, extent


def orderings(rows, work):
    # Candidate orders are induced by any injective integer projection.
    # A total order is useful only if it preserves every observed block.
    choices = []
    for axis, kind in enumerate(SORTS):
        if kind != "integer" or len({r[axis] for _, r in rows}) != len(rows):
            continue
        for sign in (1, -1):
            work.charge()
            indexes = sorted(range(len(rows)), key=lambda i: sign*rows[i][1][axis])
            ordered = [rows[i] for i in indexes]
            if any(t > u for (t, _), (u, _) in zip(ordered, ordered[1:])):
                continue
            roles = []
            for target, sort in enumerate(SORTS):
                functions = []
                for source, other in enumerate(SORTS):
                    if sort != other:
                        continue
                    work.charge()
                    # Only integer ports admit subtraction. Labels may
                    # be transported, never treated as signed offsets.
                    c = ordered[1][1][target]-ordered[0][1][source] if sort == "integer" else 0
                    if all(work.fit(a[source]+c, b[target])
                           for (_, a), (_, b) in zip(ordered, ordered[1:])):
                        functions.append((source+1, c))
                if not functions:
                    break
                roles.append(functions)
            if len(roles) == len(SORTS):
                choices.append(dict(axis=axis+1, sign=sign, order=[i+1 for i in indexes], roles=roles))
    return choices


def application(x, operations, args):
    for op, a in zip(operations, args, strict=True):
        if op == "plus":
            x += a
        elif op == "times":
            x *= a
        elif op == "quotient":
            x //= a
        else:
            raise ValueError("unknown integer operation")
    return x


def boxes(word, radius):
    # Strata partition the parameter cube by the *first* occurrence
    # of its largest parameter. Each point is examined at most once.
    for first in range(len(word)):
        bounds = [(radius if j == first else 1 if op == "plus" else 2,
                   radius-int(j < first)) for j, op in enumerate(word)]
        if all(lo <= hi and (op == "plus" or lo > 1) for (lo, hi), op in zip(bounds, word, strict=True)):
            yield bounds


def parameters(work, word, box, source, target):
    """All operators are monotone on nonnegative input; division reverses its parameter."""
    work.charge()
    lo, hi = zip(*box, strict=True)
    probes = [("quotient" == op) for op in word]
    lower = tuple(b if q else a for q, a, b in zip(probes, lo, hi, strict=True))
    upper = tuple(a if q else b for q, a, b in zip(probes, lo, hi, strict=True))
    for i in chain((len(target)-1,), range(len(target)-1)):
        work.rows += 1
        x, goal = source[i], target[i]
        if not application(x, word, lower) <= goal <= application(x, word, upper):
            return
    if lo == hi:
        yield lo
        return
    widest = max(range(len(box)), key=lambda i: hi[i]-lo[i])
    mid = (lo[widest]+hi[widest])//2
    for interval in ((lo[widest], mid), (mid+1, hi[widest])):
        smaller = box.copy()
        smaller[widest] = interval
        yield from parameters(work, word, smaller, source, target)


def integer_terms(values, work, extra=None):
    cumulative = [0]
    for size in values:
        cumulative.append(cumulative[-1]+size)
    if len(set(values)) == 1:
        work.charge()
        return [dict(goal=1, port=0, word=[], args=[values[0]], answer=values[0])], [0, 0]
    inputs = [list(range(1, len(values)+2)), cumulative]
    targets = [values, cumulative[1:]]
    eligible = [i for i, seq in enumerate(targets) if all(a <= b for a, b in zip(seq, seq[1:]))]
    for radius in range(1, max(2*len(values), max(values))+1):
        for depth in range(0 if radius == 1 else 1, 4):
            matched = []
            for goal in eligible:
                for port, source in enumerate(inputs):
                    for word in product(OPERATORS, repeat=depth):
                        if not word:
                            work.charge()
                            witnesses = [()] if all(work.fit(a, b) for a, b in
                                                   zip(source[:-1], targets[goal], strict=True)) else []
                        elif extra is not None and extra.accepts(goal+1, port+1, word):
                            if extra.skip(work, radius):
                                continue
                            witnesses = (a for box in boxes(word, radius)
                                         for a in extra.parameters(work, box, source, targets[goal]))
                        else:
                            witnesses = (a for box in boxes(word, radius)
                                         for a in parameters(work, word, box, source, targets[goal]))
                        for args in witnesses:
                            y = application(source[-1], word, args)
                            delta = y if goal == 0 else y-cumulative[-1]
                            matched.append(dict(goal=goal+1, port=port+1, word=word, args=args, answer=delta))
            if matched:
                return matched, [radius, depth]
    return [], []


def continuation(ordered, rows, amount, extent, frame, work, guards):
    prior = rows[ordered["order"][-1]-1][1]
    result = []
    for _ in range(amount):
        work.charge()
        projected = [{prior[i-1]+d for i, d in role} for role in ordered["roles"]]
        if any(len(s) != 1 for s in projected):
            return "conflict", []
        prior = tuple(next(iter(s)) for s in projected)
        x, y, old, new = prior
        if old == new or x < 0 or y < 0 or (extent and (x >= extent[1] or y >= extent[0])):
            return "domain", []
        if frame is not None:
            observed = number(frame[y][x])
            guards.append((x, y, observed))
            if observed != old:
                return "guard", []
        result.append(prior)
    if len({r[:2] for r in result}) != len(result):
        return "duplicate", []
    return "ok", sorted(result, key=lambda v: (v[1], v[0]))


def rebuild(blocks, *, extent=None, frame=None, budget=65536):
    """Construct prospective edits from a paid public prefix. Grants no control."""
    return search(blocks, None, extent=extent, frame=frame, budget=budget)


def search(blocks, accelerator, *, extent, frame, budget):
    require(type(budget) is int and budget >= 0, "bad search allowance")
    canonical, extent = normalized(blocks, extent, frame)
    rows = [(i, r) for i, block in enumerate(canonical, 1) for r in block]
    work = Budget(budget)
    orders, terms, layer, guards = [], [], [], []

    def finish(state, reason, edits=None):
        out = edits or []
        proof = dict(language=LANGUAGE, input=digest(canonical), extent=extent, guarded=frame is not None,
                     blocks=len(canonical), occurrences=len(rows), orders=orders, terms=terms, layer=layer,
                     guards=guards, budget=budget, charged=work.calls, checks=work.rows, reason=reason, output=digest(out))
        return dict(state=state, edits=out, certificate=proof, authority=False)

    if len(rows) < 3 or len(canonical) < 2:
        return finish("unknown", "evidence")
    try:
        orders = orderings(rows, work)
        if not orders:
            return finish("unknown", "order")
        counts = list(map(len, canonical))
        bounds = accelerator.bind(orders, counts) if accelerator is not None else None
        terms, layer = integer_terms(counts, work, bounds)
        if not terms:
            return finish("unknown", "integer")
        counts = {t["answer"] for t in terms}
        if len(counts) != 1:
            return finish("conflict", "integer")
        amount = counts.pop()
        if amount < 0:
            return finish("unknown", "negative")
        accepted = None
        for order in orders:
            code, result = continuation(order, rows, amount, extent, frame, work, guards)
            if code == "conflict":
                return finish("conflict", "role")
            if code != "ok":
                return finish("unknown", code)
            if accepted is not None and result != accepted:
                return finish("conflict", "order")
            accepted = result
        return finish("solved", "unique", accepted)
    except Incomplete:
        return finish("pending", "budget")
