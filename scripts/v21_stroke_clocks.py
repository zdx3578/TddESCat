"""An integral duration is a hypothesis conditional on the initially full extent."""
from fractions import Fraction
from itertools import accumulate
from math import floor


def interval(loss, extent):
    if not extent or extent < 1 or not loss or min(loss) < 0 or not 0 < sum(loss) < extent:
        return None
    # Intersect exact rate intervals first, then translate to durations.
    steps = list(enumerate(accumulate(loss), 1))
    left = max(Fraction(2*v-1, 2*i) for i, v in steps)
    right = min(Fraction(2*v+1, 2*i) for i, v in steps)
    lower, upper = floor(extent / right)+1, floor(extent / left)
    if lower > upper:
        return None

    def delta(duration):
        return floor(Fraction(extent*(len(loss)+1), duration)+Fraction(1, 2))-sum(loss)

    return dict(extent=extent, lower=lower, upper=upper, least=delta(upper), most=delta(lower))


def rank(loss, bound, simple):
    if not simple:
        return None
    _, period, ratio = simple
    units, steps = (sum(loss[:period]), period) if period else ratio
    scale = bound["extent"]
    if not units or not scale*steps % units:
        return None
    # Enumerate all still admissible durations independently of the
    # producer's divisor search. The shortest repeat can be nonunique.
    winners = []
    for n in range(bound["lower"], bound["upper"]+1):
        rate = Fraction(scale, n)
        if not winners or rate.denominator < winners[0][1].denominator:
            winners = [(n, rate)]
        elif rate.denominator == winners[0][1].denominator:
            winners.append((n, rate))
    duration, rate = winners[0]
    preferred = floor(rate*(len(loss)+1)+Fraction(1, 2))-sum(loss)
    return dict(units=units, steps=steps, duration=duration if len(winners) == 1 else None,
                denominator=rate.denominator, preferred=preferred if len(winners) == 1 else None)


def predict(loss, extent, *, rank_duration=False):
    from scripts.v21_response_clocks import next_tick

    simple = next_tick(loss)
    bound = interval(loss, extent) if sum(x > 0 for x in loss) >= 2 else None
    if not bound:
        return simple, None
    prior = simple[0] if simple else None
    certain = bound["least"] == bound["most"]
    candidate = bound["least"] if certain else None
    if rank_duration:
        bound["ranking"] = None if certain else rank(loss, bound, simple)
        if bound["ranking"]:
            candidate = bound["ranking"]["preferred"]
    change = candidate is not None and candidate != prior
    point = (candidate, None, None) if change else simple
    return point, dict(bound, original=prior, changed=change)
