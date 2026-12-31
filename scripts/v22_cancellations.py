"""Independent positive-combination certificates for learned search bounds."""
from itertools import product
from math import gcd

from scripts.v22_finite_discovery import boxes
from scripts.v22_operational import require


def permitted(word):
    return max(1 if op == "plus" else 2 for op in word)


def lower(row, word):
    intercept, vector = row
    rate = 0
    for op, a in zip(word, vector, strict=True):
        if a > 0:
            rate += a
        else:
            intercept += a * (1 if op == "plus" else 2)
    return min(2**63-1, max(0, -(intercept // rate))) if rate else (0 if intercept >= 0 else 2**63-1)


def join(first, second, slot):
    """Compute a positive combination using the common multiple of the two magnitudes."""
    x, y = first[1][slot], second[1][slot]
    if x*y >= 0:
        return None
    common = abs(x*y)//gcd(x, y)
    u, v = common//abs(x), common//abs(y)
    c = u*first[0]+v*second[0]
    a = [u*p+v*q for p, q in zip(first[1], second[1], strict=True)]
    require(a[slot] == 0, "nonzero cancellation residue")
    return c, a


def derived(rule, observations, word):
    slot, left, right = rule
    require(1 <= slot <= len(word) and left in (1, 2) and right in (1, 2), "invalid pairing")
    count, minimum = 0, permitted(word)
    for prior, later in zip(observations[:-1], observations[1:], strict=True):
        row = join(prior[left-1], later[right-1], slot-1)
        if row is not None:
            count += 1
            minimum = max(minimum, lower(row, word))
    return dict(minimum=minimum, combined=count, examined=max(0, len(observations)-1))


def profile(observations, word, previous, maximum):
    direct = max([permitted(word), previous, *(lower(f, word) for pair in observations for f in pair)])
    choices = {}
    for p in product(range(1, len(word)+1), (1, 2), (1, 2)):
        bounds = derived(p, observations, word)
        require(bounds["minimum"] <= maximum, "removed a supported parameter")
        spared = sum(max(0, len(list(boxes(word, r)))-1) for r in range(direct, bounds["minimum"]))
        if spared > 0:
            choices[p] = dict(direct=direct, spared=spared, **bounds)
    return choices
