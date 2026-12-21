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


def predict(loss, extent):
    from scripts.v21_response_clocks import next_tick

    simple = next_tick(loss)
    bound = interval(loss, extent) if sum(x > 0 for x in loss) >= 2 else None
    if not bound:
        return simple, None
    prior = simple[0] if simple else None
    change = bound["least"] == bound["most"] and prior != bound["least"]
    point = (bound["least"], None, None) if change else simple
    return point, dict(bound, original=prior, changed=change)
