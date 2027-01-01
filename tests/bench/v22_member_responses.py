"""Complete finite check of joint member/sensor responses using inverse images."""
from collections import Counter, defaultdict
from functools import lru_cache

from scripts.v22_operational import require
from tests.bench import v22_inverse_reads as inv

UNKNOWN = -1


class Classes:
    def __init__(self, pairs):
        self.edges = set()
        gaps = [set(), set()]
        for x, y in pairs:
            require(UNKNOWN <= x <= 255 and UNKNOWN <= y <= 255, "invalid cell result")
            if x != UNKNOWN and y != UNKNOWN:
                self.edges.add((x, y))
            elif x != UNKNOWN:
                gaps[0].add(x)
            elif y != UNKNOWN:
                gaps[1].add(y)
        self.free = tuple(u - {e[k] for e in self.edges} for k, u in enumerate(gaps))
        self.count = len(self.edges) + max(map(len, self.free))
        # One unobserved value represents every color not in a projection.
        self.palette = []
        for k in range(2):
            colors = self.free[k] | {e[k] for e in self.edges}
            self.palette.append(sorted(colors | set(sorted(set(range(256))-colors)[:2])))
        self.fill = lru_cache(maxsize=512)(self._fill)

    def permits(self, edge):
        """Would adding this full pair preserve the old minimum?"""
        if edge in self.edges:
            return True
        need = max(len(u) - int(x in u) for u, x in zip(self.free, edge, strict=True))
        return len(self.edges) + 1 + need == self.count

    def _fill(self, side, other):
        require(side in (0, 1) and 0 <= other <= 255, "missing endpoint")
        result = UNKNOWN
        for v in self.palette[side]:
            if self.permits((v, other) if side == 0 else (other, v)):
                if result != UNKNOWN:
                    return UNKNOWN
                result = v
        return result


def separate(rows, a, b, costs):
    """Old results are fixed by site. Only old vs last pairs can disagree."""
    new = rows[-1]
    candidate = None
    witness = None
    for i, earlier in enumerate(rows[:-1], 1):
        changed = (earlier.before.role(a) & new.before.role(a) &
                   ~(earlier.after.role(a) & new.after.role(a) |
                     earlier.after.role(b) & new.after.role(b)))
        if not changed:
            continue
        distinct = earlier.before.role(b) ^ new.before.role(b)
        for bit in inv.indices(changed):
            if witness is None:
                witness = [i, len(rows), new.before.site(bit)]
            costs["separations"] += 1
            allowed = distinct << (new.before.zero-bit)
            candidate = allowed if candidate is None else candidate & allowed
            if not candidate:
                return 0, witness
    return candidate, witness


def table(rows, a, b, code):
    """Compress equal slot observations before materializing any site."""
    masks = defaultdict(int)
    for r in rows:
        sites = r.before.role(a)
        sample = inv.shift(r.before.role(b), r.before.zero-code)
        for v in set(r.after.pixels):
            selected = sites & r.after.role(v)
            masks[0, v] |= selected & ~sample
            masks[1, v] |= selected & sample
    cells = defaultdict(lambda: [UNKNOWN, UNKNOWN])
    for (side, value), mask in masks.items():
        for bit in inv.indices(mask):
            require(cells[bit][side] == UNKNOWN, "inconsistent retained address")
            cells[bit][side] = value
    return cells, Classes(cells.values())


def relative(frame, bit, domain, a, b):
    zero = frame.zero-bit
    if not domain or domain & ~(frame.extent << zero):
        return UNKNOWN
    positive = domain & (frame.role(b) << zero)
    return b if positive == domain else UNKNOWN if positive else a


def together(frame, bit, b, best):
    votes, explicit = set(), True
    for code, (slots, cover) in best.items():
        at = bit + code - frame.zero
        if at < 0 or not (frame.extent >> at) & 1 or bit not in slots:
            return UNKNOWN, UNKNOWN
        side = (frame.role(b) >> at) & 1
        value = slots[bit][side]
        if value == UNKNOWN:
            value = cover.fill(side, slots[bit][1-side])
            explicit = False
        votes.add(value)
        if len(votes) > 1 or UNKNOWN in votes:
            return UNKNOWN, UNKNOWN
    value, = votes
    return value if explicit else UNKNOWN, value


def revise(rows, a, b, frame, costs=None):
    """Use one paid counterexample only after independently fitting its prefix."""
    costs = costs if costs is not None else Counter()
    require(len(rows) >= 2 and 0 <= a <= 255 and 0 <= b <= 255 and a != b
            and all(r.before.shape == r.after.shape == frame.shape for r in rows)
            and len({r.event for r in rows}) == len(rows), "invalid response scope")
    pos = neg = 0
    fit = inv.Distinction(a, b).fit(rows[:-1])
    for r in rows[:-1]:
        pos |= r.before.role(a) & r.after.role(b)
        neg |= r.before.role(a) & r.after.role(a)
    require(not (pos & neg) and pos and neg and fit.domain and not fit.third, "missing competing models")
    old = fit.domain
    last = rows[-1]
    fit.observe(last)
    hits = last.before.role(a) & last.after.role(b)
    misses = last.before.role(a) & last.after.role(a)
    fixed_ok = not (fit.third or (pos & misses) or (neg & hits))
    surviving = 0 if fit.third else fit.domain
    mode = ("both" if surviving else "fixed") if fixed_ok else "relative"
    best = {}
    admitted, minimum = 0, None
    if not surviving and not fixed_ok:
        mode = "unresolved"
        domain, witness = separate(rows, a, b, costs)
        previous = old if domain is None else old & domain
        # Prefer the smaller edit, preserving a read, before changing it.
        choices = previous if previous else domain
        costs["valid_offsets"] += choices.bit_count()
        for code in inv.indices(choices):
            cells, cover = table(rows, a, b, code)
            admitted += 1
            if minimum is None or cover.count < minimum:
                best.clear()
                minimum = cover.count
            if minimum == cover.count:
                best[code] = (cells, cover)
        if best:
            mode = "response" if previous else "read"
        require(witness is not None or previous, "missing grounds for changing a read")

    result = []
    for bit in inv.indices(frame.role(a)):
        mask = 1 << bit
        fixed = b if mask & pos else a if mask & neg else UNKNOWN
        prior = relative(frame, bit, old, a, b)
        z = relative(frame, bit, surviving, a, b)
        y = b if mask & (hits | pos) else a if mask & (misses | neg) else UNKNOWN
        keep = y if fixed_ok and (not surviving or z == y) else z if not fixed_ok else UNKNOWN
        observed, answer = together(frame, bit, b, best) if best else (keep, keep)
        result.append([frame.site(bit), fixed, prior, keep, observed, answer])
    return dict(prior=a, target=b, old=inv.offset_list(old, frame), surviving=inv.offset_list(surviving, frame),
                mode=mode, admitted=admitted, classes=minimum,
                best=inv.offset_list(sum(1 << code for code in best), frame), predictions=result)
