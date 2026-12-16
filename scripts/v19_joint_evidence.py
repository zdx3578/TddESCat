"""Exact small finite audits of elicited marginals and public decision rules.

All rows describe one joint population at one cutoff. No game observations,
policy scores or probabilities are supplied by this module. World indices are
coordinates of a declared support, never inputs to the controller.
"""

from fractions import Fraction
from itertools import combinations, product


class _Limit(Exception):
    pass


def _number(value):
    if type(value) not in (int, Fraction):
        raise ValueError("Only exact declared integers or fractions are supported")
    return Fraction(value)


def _dot(a, b):
    return sum((x*y for x, y in zip(a, b, strict=True)), Fraction())


def _reduce(rows, width):
    """Independent pivot rows of Ax=b. A zero row with nonzero RHS is infeasible."""
    pivots = {}
    for coefficients, rhs in rows:
        row = [*map(Fraction, coefficients), Fraction(rhs)]
        for j, base in pivots.items():
            coefficient = row[j]
            if coefficient:
                row = [v - coefficient*t for v, t in zip(row, base, strict=True)]
        pivot = next((i for i in range(width) if row[i]), None)
        if pivot is None:
            if row[-1]:
                return None
            continue
        normalized = [x/row[pivot] for x in row]
        for j, base in pivots.items():
            if base[pivot]:
                pivots[j] = [v-base[pivot]*t for v, t in zip(base, normalized, strict=True)]
        pivots[pivot] = normalized
    return pivots


def _vertices(width, equations, bounds, charge):
    """Enumerate basic feasible points of a bounded rational polytope (Ax >= b)."""
    pivots = _reduce(equations, width)
    if pivots is None:
        return
    fixed = [(row[:-1], row[-1]) for row in pivots.values()]
    for active in combinations(bounds, width-len(fixed)):
        charge()
        solved = _reduce([*fixed, *active], width)
        if solved is None or len(solved) != width:
            continue
        point = tuple(solved[i][-1] for i in range(width))
        if (all(_dot(a, point) >= b for a, b in bounds)
                and all(_dot(a, point) == b for a, b in equations)):
            yield point


def public_guarantee(worlds, marginals, *, scope, complete=False, mixed=False, mask=None, max_work=20000):
    """Maximise worst-case reward with one decision per visible signal.

    Each world gives a signal and exact payoffs for its legal actions or
    complete continuations. Each marginal supplies scope, indices, and mass.
    mask, if supplied, maps every signal to a coarser public value. Costs are
    counted per active-set or deterministic-policy trial. Work exhaustion
    invalidates optimality and infeasibility claims.
    """
    if type(max_work) is not int or max_work < 1:
        raise ValueError("Invalid joint search budget")
    used = 0

    def charge():
        nonlocal used
        if used >= max_work:
            raise _Limit
        used += 1

    def result(status, **evidence):
        return dict(status=status, work=used, **evidence)

    if not worlds:
        return result("empty_domain")
    if complete is not True or not marginals or scope is None:
        return result("incomplete")
    if any(r.get("scope") != scope for r in [*marginals, *worlds]):
        return result("scope_mismatch")
    count = len(worlds)
    if any(w.get("signal") is None or w.get("payoffs") is None for w in worlds):
        return result("incomplete")
    if count*(count+len(marginals)) > max_work:
        return result("work_limit")
    equations = [([1]*count, 1)]
    for row in marginals:
        if row.get("mass") is None:
            return result("incomplete")
        mass = _number(row["mass"])
        indices = set(row["indices"])
        if not 0 <= mass <= 1 or any(type(j) is not int or not 0 <= j < count for j in indices):
            raise ValueError("Invalid marginal or world index")
        equations.append(([int(j in indices) for j in range(count)], mass))
    payoffs = [{a: _number(value) for a, value in w["payoffs"].items()} for w in worlds]

    def nonnegative(size, width):
        return [([int(i == j) for i in range(width)], 0) for j in range(size)]

    def solve(signals, distributions):
        groups = {}
        for i, signal in enumerate(signals):
            groups.setdefault(signal, []).append(i)
        menus = {s: [a for a in payoffs[indices[0]] if all(a in payoffs[j] for j in indices)]
                 for s, indices in groups.items()}
        if any(not actions for actions in menus.values()):
            return None
        ports = [(s, a) for s, actions in menus.items() for a in actions]
        n = len(ports)
        if n*(len(distributions)+n) > max_work:
            raise _Limit
        scores = [tuple(sum(p[j]*payoffs[j][a] for j in groups[s]) for s, a in ports)
                  for p in distributions]
        if mixed:
            # Last coordinate is the lower bound shared by every coupling.
            equal = [([int(key == s) for key, _ in ports]+[0], 1) for s in menus]
            limits = [([*r, -1], 0) for r in scores] + nonnegative(n, n+1)
            floor = min(v for table in payoffs for v in table.values())
            limits.append(([0]*n+[1], floor))
            best = max(_vertices(n+1, equal, limits, charge), key=lambda point: point[-1])
            weights, value = best[:-1], best[-1]
        else:
            value = None
            for chosen in product(*menus.values()):
                charge()
                policy = dict(zip(menus, chosen, strict=True))
                point = tuple(Fraction(int(policy[s] == a)) for s, a in ports)
                guaranteed = min(_dot(r, point) for r in scores)
                if value is None or guaranteed > value:
                    weights, value = point, guaranteed
        worst = min(range(len(scores)), key=lambda j: _dot(scores[j], weights))
        if value != _dot(scores[worst], weights):
            raise ValueError("Reconstructed bound does not match the minimizing coupling")
        policy = {s: {} for s in menus}
        for (signal, action), weight in zip(ports, weights, strict=True):
            policy[signal][action] = weight
        return dict(value=value, policy=policy, worst=distributions[worst])

    try:
        distributions = list(dict.fromkeys(_vertices(count, equations, nonnegative(count, count), charge)))
        if not distributions:
            # The unit mass constraint is fixed. Delete only supplied
            # equations, and keep a concrete coupling for every necessary
            # one. A budget cut is not a certificate of minimality.
            active = list(range(len(marginals)))
            witnesses = {}
            for i in tuple(active):
                charge()
                reduced = [equations[0], *(equations[j+1] for j in active if j != i)]
                point = next(_vertices(count, reduced, nonnegative(count, count), charge), None)
                if point is None:
                    active.remove(i)
                else:
                    witnesses[i] = point
            for i in active:
                point = witnesses[i]
                if any((_dot(equations[j+1][0], point) == equations[j+1][1]) != (i != j) for j in active):
                    raise ValueError("A marginal deletion did not restore the other constraints")
            return result("inconsistent_marginals", core=active, deletion=witnesses)
        signals = [w["signal"] for w in worlds]
        observed = solve(signals, distributions)
        if observed is None:
            return result("no_common_action")
        evidence = dict(observed=observed, couplings=len(distributions), mixed=mixed)
        if mask is not None:
            if any(mask.get(s) is None for s in signals):
                return result("incomplete")
            hidden = solve([mask[s] for s in signals], distributions)
            evidence.update(masked=hidden, gain=None if hidden is None else observed["value"]-hidden["value"])
        return result("solved", **evidence)
    except _Limit:
        return result("work_limit")
