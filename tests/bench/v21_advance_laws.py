"""Independently read frontiers and verify bounded schedules against their cited prefixes."""

from collections import Counter
from fractions import Fraction
from itertools import accumulate, product
from math import gcd

from tests.bench.v21_unseen_protocol import require


def frontier(frame, index, old, new):
    pos = 0
    while pos < len(index) and frame[index[pos]] == new:
        pos += 1
    return pos if all(frame[i] == old for i in index[pos:]) else -1


def fit(values, elapsed):
    """Search the possible rates using only the final cumulative bound first."""
    if not values:
        return []
    n = len(values)
    total = list(accumulate(values))
    for den in range(1, n+2):
        lower = max(0, den * (total[-1]-1) // n + 1)
        upper = (den * (total[-1]+1) - 1) // n
        for num in range(lower, upper+1):
            offsets = [0] + [den*y - k*num for k, y in enumerate(total, 1)]
            lo = max(offsets)
            hi = den - 1 + min(offsets)
            if lo <= hi:
                bias = min(hi, max(den//2, lo))
                return [(i*num+bias)//den for i in range(elapsed, elapsed+6)]
    return []


def rounded(values, count, extent, exact):
    """Invert rounding directly for every cumulative position."""
    lo, hi = len(values), None
    for k, y in enumerate(accumulate(values), 1):
        lo = max(lo, 2*k*extent//(2*y+1)+1)
        if y:
            candidate = 2*k*extent//(2*y-1)
            hi = min(hi, candidate) if hi else candidate
    require(hi is not None and lo <= hi and (lo == hi or not exact), "inadmissible duration")
    result = []
    for t in range(count, count+6):
        bounds = {(2*t*extent + d)//(2*d) for d in (lo, hi)}
        if len(bounds) != 1:
            break
        result.append(bounds.pop())
    return result


def contiguous(rows, unit, gate):
    # Repeated stretches are aligned at zero. The continuation never
    # inherits ticks across a restart or an unreadable gap.
    groups = []
    connected = False
    stop = step = segment = -1
    for row, origin, result in rows:
        first = row.segment != segment or row.number != step + 1 or origin != stop
        if first:
            connected = origin == 0
            groups.append([])
        step, stop, segment = row.number, result, row.segment
        if connected and gate(row, origin, result, first):
            groups[-1].append((result-origin)//unit)
    return groups


def cycle(values, current):
    for width in range(2, min(len(current), len(values)//3)+1):
        if any(x != values[i % width] for i, x in enumerate(values)):
            continue
        ref = values[:width]
        for pos in range(width):
            if current[-width:] == (ref+ref)[pos:pos+width]:
                return [0, *accumulate(ref[(pos+j) % width] for j in range(5))]
    raise ValueError("missing recurring period")


def admissible(mode, rows, unit):
    active = {r.command for r, a, b in rows if a < b}
    observed = {r.command for r, _, _ in rows}
    families = {c[0] for c in active}

    def enabled(row, a, b, first):
        if first and mode.endswith("_lag"):
            return False
        cmd = row.command
        if mode.startswith("clock_command"):
            return cmd in active or (cmd not in observed and cmd[0] in families and len(active) <= len(families))
        if mode.startswith("clock_type") or mode == "type_clock":
            return cmd[0] in families
        if mode == "bound_clock":
            return cmd in active
        if mode == "outside":
            return row.changed != b-a
        return True

    return contiguous(rows, unit, enabled)


def quantized(rows, count, unit, extent):
    """Intersect the integer duration constraints for every gate and reset convention."""
    for lag, gated in product((False, True), repeat=2):
        low, high = 1, None
        previous = tick = segment = frontier = -1
        for row, a, b in rows:
            fresh = row.segment != segment or row.number != previous+1 or a != frontier
            previous, segment, frontier = row.number, row.segment, b
            if fresh:
                if a:
                    break
                tick = 0
            param = row.command[1] >= 0
            outside = row.changed - count*(b-a)
            pay = not (lag and fresh or gated and param and not outside)
            if outside < 0 or (not pay and a != b):
                break
            tick += pay
            y = b//unit
            if high is not None and low == high and tick*extent//low != y:
                if not (gated and param and pay and y > tick*extent//low):
                    break
                tick = (y*low + extent - 1)//extent
            low = max(low, tick*extent//(y+1)+1)
            if y:
                bound = tick*extent//y
                high = min(high, bound) if high is not None else bound
            if high is not None and low > high:
                break
        else:
            if low == high and 0 < tick < low:
                return [i*extent//low for i in range(tick, tick+6)]
    raise ValueError("missing shared duration")


def next_dwell(counts):
    lo, hi = min(counts), max(counts)
    require(lo >= 2 and hi-lo <= 1, "not a waiting schedule")
    if counts.count(hi) < 2 or lo == hi:
        return lo
    totals = list(accumulate(counts))
    left = max(Fraction(c-1, k) for k, c in enumerate(totals, 1))
    right = min(Fraction(c, k) for k, c in enumerate(totals, 1))
    for d in range(1, len(counts)+1):
        a = int(d*right)
        if Fraction(a, d) > left:
            return ((len(counts)+1)*a+d-1)//d - totals[-1]
    raise ValueError("unsupported dwell cost")


def dwell(rows, unit, levels):
    active = {r.command[0] for r, a, b in rows if b > a}
    observed = [[] for _ in range(levels+1)]
    spent = [0]*(levels+1)
    previous = None
    for r, a, b in rows:
        i = a//unit
        if i > levels:
            continue
        if not i and previous != r.segment:
            spent[i] = 0
            previous = r.segment
        spent[i] += r.command[0] in active
        if a != b:
            observed[i].append(spent[i])
            spent[i] = 0
    require(all(len(set(vals)) == 1 for vals in observed[:-1]), "conflicting waiting costs")
    durations = [vals[0] for vals in observed[:-1]]
    threshold = observed[-1][0] if observed[-1] else next_dwell(durations)
    remaining = threshold - spent[-1]
    return [levels] + [levels]*min(5, max(0, remaining-1)) + [levels+1]


def check_table(mode, item, rows, origin, unit, width, schedule, depth, count=1):
    """Derive the long sequence from prior public counters, excluding the proposed continuation."""
    stretches = admissible(mode, rows, unit)
    recent = stretches[-1]
    reference = max(stretches, key=len)
    n = len(recent)
    last, _, stop = rows[-1]
    contiguous_root = item.number == last.number+1 and last.segment == item.segment and origin == stop
    if mode in ("endpoint", "interval", "uniform") and not contiguous_root:
        require(origin == 0, "cannot inherit a nonzero phase across a gap")
        n = 0
    if mode == "quantized":
        values = quantized(rows, count, unit, width//unit)
    elif mode == "dwell":
        values = dwell(rows, unit, origin//unit)
    elif mode in ("endpoint", "interval"):
        values = rounded(reference, n, width//unit, mode == "endpoint")
    elif mode == "resumed_cycle":
        values = [origin//unit + x for x in cycle(reference, recent)]
    elif mode in ("outside", "type_clock", "bound_clock", "uniform") or mode.startswith("clock_"):
        series = recent if mode in ("outside", "type_clock", "bound_clock") else reference
        values = fit(series, n)
    else:
        raise ValueError("unexpected rate family")
    expected = [min(width, unit*x) for x in values[:depth+1]]
    require(schedule == expected, f"clock schedule differs from its public readings {mode} {schedule} {expected}")


def command_ticks(mode, gate, rows, commands):
    """Known command clocks can be checked without re-running the member solver."""
    if mode in ("interval", "uniform", "endpoint", "resumed_cycle"):
        expected = "always"
    elif mode == "quantized":
        expected = "cohort"
    elif mode.startswith("clock_") or mode in ("outside", "dwell", "type_clock", "bound_clock"):
        expected = mode.removesuffix("_lag")
    else:
        expected = "unsupported"
    require(gate == expected, "gate inconsistent with measured mode")
    if gate in ("always", "clock_on"):
        return [True]*len(commands)
    if gate in ("outside", "unsupported"):
        return [None]*len(commands)
    if gate == "cohort":
        # With a parameter the pre-arbitration body may spend a tick even
        # when the external change is no longer visible after arbitration.
        return [True if c[1] < 0 else None for c in commands]
    active = {r.command for r, a, b in rows if a < b}
    families = {cmd[0] for cmd in active}
    if gate in ("dwell", "clock_type", "type_clock"):
        return [c[0] in families for c in commands]
    require(gate in ("bound_clock", "clock_command"), "unknown clock condition")
    observed = {r.command for r, _, _ in rows}
    transfer = gate == "clock_command" and len(active) <= len(families)
    return [c in active or (transfer and c not in observed and c[0] in families) for c in commands]


def audit_axes(tape, item, specs, depth, axes, cache, funding=None):
    tally = Counter()
    for (key, mode, q, _, unit, coverage), (gate, ticks, proof) in zip(axes, specs, strict=True):
        x, y, dx, dy, length, old, new = key
        slot = (item.width, len(item.pixels), key)
        if slot not in cache:
            index = [(y+dy*k)*item.width+x+dx*k for k in range(length)]
            require(all(0 <= x+dx*k < item.width and 0 <= index[k] < len(item.pixels)
                        for k in range(length)), "axis outside screen")
            cache[slot] = (index, {})
        index, saved = cache[slot]
        require(frontier(item.pixels, index, old, new) == q, "axis start moved")
        steps = [int(value) for value in proof.split(":")]
        readings = []
        for step in steps:
            require(0 < step < item.number, "late support")
            row = tape[step-1]
            if step not in saved:
                before = frontier(row.pixels, index, old, new)
                after = frontier(row.result, index, old, new)
                require(row.boundary is None and 0 <= before < length and before <= after and
                        (after-before)**2 <= length, "invalid public crossing")
                saved[step] = before, after
            readings.append((row, *saved[step]))
        require(unit == gcd(*(b-a for _, a, b in readings)) and
                len({a for _, a, b in readings if a < b}) == coverage, "fabricated stride or reach")
        if funding is not None:
            require(key not in funding, "duplicate root clock")
            commands = [row.command for row in tape[item.number-1:item.number-1+depth]]
            funding[key] = command_ticks(mode, gate, readings, commands)
        tally["public_rows"] += len(readings)
        tally["checked_axes"] += 1
        if not ticks:
            tally["no_formula"] += 1
            continue
        table = list(map(int, ticks.split(":")))
        require(len(table) <= depth+1, "excess schedule")
        check_table(mode, item, readings, q, unit, length, table, depth, len(axes))
        tally["verified_" + mode] += 1
        tally["verified_tables"] += 1
    return tally
