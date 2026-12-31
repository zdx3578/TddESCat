"""An independent inverse-image check for learned integer constraints.

The position of the cut is derived from the syntax. No integer expression
or target count is installed as a pattern. Full terms are checked again
at each surviving parameter assignment, preserving every tied witness.
"""
from itertools import accumulate

from scripts.v22_cancellations import derived, permitted
from scripts.v22_finite_discovery import application, boxes
from scripts.v22_operational import digest, require


def signature(orders):
    return digest([(o["axis"], o["sign"], [[i for i, _ in choices] for choices in o["roles"]])
                   for o in orders])


def recipes(word):
    if not 1 <= len(word) <= 3:
        return None
    direct, inverse = [], []
    for op in word:
        if op == "plus":
            direct.append("add")
        elif op == "times" and not direct:
            direct.append("scale")
        else:
            break
    for op in reversed(word[len(direct):]):
        if op == "plus":
            inverse.append("subtract")
        elif op == "quotient" and not inverse:
            inverse.append("preimage")
        else:
            return None
    return dict(direct=direct, inverse=inverse)


def inequalities(word, code, x, y):
    """Evaluate each side at zero and unit vectors to obtain coefficients."""
    def sides(args):
        left = x
        for index, name in enumerate(code["direct"]):
            left = left + args[index] if name == "add" else left*args[index]
        low, high = y, y
        for index, name in enumerate(code["inverse"], 1):
            z = args[-index]
            if name == "subtract":
                low -= z
                high -= z
            else:
                low, high = low*z, (high+1)*z-1
        return left-low, high-left

    base = sides([0]*len(word))
    basis = [sides([int(k == j) for k in range(len(word))]) for j in range(len(word))]
    return [(b, [out[i]-b for out in basis]) for i, b in enumerate(base)]


def restrict(bounds, const, coeff):
    maxima = [max(a*lo, a*hi) for (lo, hi), a in zip(bounds, coeff, strict=True)]
    possible = const + sum(maxima)
    if possible < 0:
        return False
    for i, a in enumerate(coeff):
        low, high = bounds[i]
        residual = possible - maxima[i]
        if a > 0:
            bounds[i] = max(low, -(residual//a)), high
        elif a < 0:
            bounds[i] = low, min(high, residual//(-a))
    return True


class Accelerator:
    def __init__(self, program):
        self.program = program
        self.usage = dict(calls=0, rejected=0, contracted=0, inequalities=0, tested=0, generated=0)
        self.word = program["word"]
        self.code = recipes(self.word)
        require(self.code and self.code == program["code"] and program["passes"] >= 1,
                "unproved verifier")
        self.forms = []
        self.pairing = None
        if "eliminate" in program:
            e = program["eliminate"]
            self.pairing = tuple(e[k] for k in ("slot", "left", "right"))
            require(all(type(i) is int for i in self.pairing) and
                    1 <= e["slot"] <= len(self.word) and e["left"] in (1, 2) and e["right"] in (1, 2),
                    "invalid cancellation")
            self.usage["projection"] = dict(minimum=0, examined=0, combined=0, layers=0, faces=0)

    def bind(self, orders, values):
        if signature(orders) != self.program["role"]:
            return None
        counts = list(accumulate(values, initial=0))
        source = list(range(1, len(values)+1)) if self.program["port"] == 1 else counts[:-1]
        target = values if self.program["goal"] == 1 else counts[1:]
        self.usage["generated"] = len(values)
        for i in [-1, *range(len(values)-1)]:
            self.forms.extend(inequalities(self.word, self.code, source[i], target[i]))
        return self

    def skip(self, work, radius):
        if self.pairing is None or radius < permitted(self.word):
            return False
        stats = self.usage["projection"]
        if not stats["minimum"]:
            chronological = self.forms[2:]+self.forms[:2]
            rows = list(zip(chronological[::2], chronological[1::2], strict=True))
            stats.update(derived(self.pairing, rows, self.word))
        if radius >= stats["minimum"]:
            return False
        work.charge()
        self.usage["calls"] += 1
        self.usage["rejected"] += 1
        stats["layers"] += 1
        stats["faces"] += len(list(boxes(self.word, radius)))
        return True

    def accepts(self, goal, port, word):
        return goal == self.program["goal"] and port == self.program["port"] and tuple(word) == tuple(self.word)

    def parameters(self, work, box, source, target):
        work.charge()
        self.usage["calls"] += 1
        clipped = box.copy()
        for _ in range(self.program["passes"]):
            for c, a in self.forms:
                self.usage["inequalities"] += 1
                if not restrict(clipped, c, a):
                    self.usage["rejected"] += 1
                    return
        if clipped != box:
            self.usage["contracted"] += 1
        if all(lo == hi for lo, hi in clipped):
            self.usage["tested"] += 1
            args = tuple(lo for lo, _ in clipped)
            if all(work.fit(application(x, self.word, args), y)
                   for x, y in zip(source[:-1], target, strict=True)):
                yield args
            return
        slot = max(range(len(box)), key=lambda k: box[k][1]-box[k][0])
        lo, hi = box[slot]
        mid = (lo+hi)//2
        for start, stop in [(lo, mid), (mid+1, hi)]:
            if stop >= clipped[slot][0] and start <= clipped[slot][1]:
                child = box.copy()
                child[slot] = (start, stop)
                yield from self.parameters(work, child, source, target)
