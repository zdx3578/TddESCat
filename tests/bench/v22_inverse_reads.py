"""从一次终值派发的冲突反推前帧读数。只读影子试验，不改写原签。"""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256

import numpy as np

from scripts.v22_operational import digest, require


def indices(mask):
    while mask:
        low = mask & -mask
        yield low.bit_length()-1
        mask ^= low


def shift(bits, offset):
    return bits << offset if offset >= 0 else bits >> -offset


class Picture:
    """Rows are separated by width - 1 zeroes. A shift cannot wrap onto another row."""

    def __init__(self, pixels):
        frame = np.asarray(pixels)
        require(frame.ndim == 2 and all(0 < d <= 64 for d in frame.shape)
                and frame.dtype.kind in "iu" and frame.min() >= 0 and frame.max() <= 255,
                "invalid public image")
        self.height, self.width = self.shape = frame.shape
        self.pixels = frame.astype(np.uint8, copy=False).tobytes()
        self.seal = sha256(bytes(self.shape)+self.pixels).hexdigest()
        self.stride = 2*self.width-1
        self.zero = (self.height-1)*self.stride+self.width-1
        self.extent = sum(((1 << self.width)-1) << (y*self.stride) for y in range(self.height))
        self.masks = {}

    def at(self, n):
        require(type(n) is int and 1 <= n <= len(self.pixels), "unbound input site")
        y, x = divmod(n-1, self.width)
        return y*self.stride+x

    def site(self, bit):
        y, x = divmod(bit, self.stride)
        require(0 <= x < self.width and 0 <= y < self.height, "nonphysical index")
        return 1+x+y*self.width

    def role(self, color):
        if color not in self.masks:
            a = np.frombuffer(self.pixels, dtype=np.uint8).reshape(self.shape)
            grid = np.zeros((self.height, self.stride), dtype=bool)
            grid[:, :self.width] = a == color
            self.masks[color] = int.from_bytes(np.packbits(grid, bitorder="little").tobytes(), "little")
        return self.masks[color]


@dataclass(frozen=True)
class Occurrence:
    event: str
    before: Picture
    after: Picture


def narrow(domain, available, positive, negative, zero, cost):
    """Intersect every positive inverse image, subtract every negative one."""
    if domain == 0:
        return 0
    if domain is None and not positive:
        return None
    # Prefer testing a small set of offsets against whole masks. Both
    # directions implement the same relation, with no count truncation.
    if domain is not None and domain.bit_count() <= (positive | negative).bit_count():
        for code in indices(domain):
            cost["offset_checks"] += 1
            if shift(available, zero-code) & (positive | negative) != positive:
                domain ^= 1 << code
        return domain
    for bit in indices(positive):
        cost["positive_masks"] += 1
        allowed = available << (zero-bit)
        domain = allowed if domain is None else domain & allowed
        if not domain:
            return 0
    if domain.bit_count() <= negative.bit_count():
        for code in indices(domain):
            cost["offset_checks"] += 1
            if shift(available, zero-code) & negative:
                domain ^= 1 << code
    else:
        for bit in indices(negative):
            cost["negative_masks"] += 1
            domain &= ~(available << (zero-bit))
            if not domain:
                return 0
    return domain


def offset_list(domain, picture):
    if not domain:
        return []
    return [(code % picture.stride-picture.width+1, code // picture.stride-picture.height+1)
            for code in indices(domain)]


class Distinction:
    """The visible predicate and the negative branch's value have separate obligations."""

    def __init__(self, prior, target):
        require(all(type(c) is int and 0 <= c <= 255 for c in (prior, target)) and prior != target,
                "invalid requested change")
        self.prior, self.target = prior, target
        self.domain = None
        self.processed = 0
        self.positive = self.negative = self.third = None
        self.created = self.split = self.rechecked = self.rejected = None
        self.cost = Counter()

    def observe(self, row):
        frame, after = row.before, row.after
        require(frame.shape == after.shape, "changed extent")
        sources = frame.role(self.prior)
        hits = sources & after.role(self.target)
        other = sources ^ hits
        third = other & ~after.role(self.prior)
        for name, bits in (("positive", hits), ("negative", other), ("third", third)):
            if bits and getattr(self, name) is None:
                bit = next(indices(bits))
                n = frame.site(bit)
                setattr(self, name, (row.event, n, after.pixels[n-1]))
        if self.positive and self.negative and not self.split:
            self.split = row.event
        self.cost["equations"] += sources.bit_count()
        if not sources:
            return
        available = frame.role(self.target)
        current = narrow(self.domain, available, hits, other, frame.zero, self.cost)
        if current != self.domain:
            self.rechecked = None
            self.created = row.event
            self.domain = current
        elif current and hits and other and self.split != row.event and not self.third and not self.rechecked:
            self.rechecked = row.event
        if current == 0 and not self.rejected:
            self.rejected = row.event

    def fit(self, records):
        require(self.processed <= len(records), "a shorter history needs a new fit")
        for i in range(self.processed, len(records)):
            item = records[i]
            was_empty = self.domain is None
            self.observe(item)
            if was_empty and self.domain and i:
                # Earlier negative-only examples could not initialize the
                # finite domain. Apply them once the first positive bounds it.
                for earlier in records[:i]:
                    mask = earlier.before.role(self.prior)
                    if mask:
                        self.cost["deferred"] += 1
                        self.domain = narrow(self.domain, earlier.before.role(self.target), 0, mask,
                                             earlier.before.zero, self.cost)
                    if not self.domain:
                        self.rejected = item.event
                        break
        self.processed = len(records)
        return self

    def query(self, picture, site):
        bit = picture.at(site)
        require(picture.pixels[site-1] == self.prior, "wrong current role")
        active = self.domain
        if active == 0:
            return "inconsistent"
        if self.positive is None or self.negative is None:
            return "no_split"
        origin = picture.zero-bit
        if active & ~(picture.extent << origin):
            return "outside"
        positive = active & (picture.role(self.target) << origin)
        if positive == active:
            return "agrees"
        if positive:
            return "ambiguous"
        if self.third:
            return "other_values"
        return "restore"

    def proof(self, picture):
        data = self.domain
        return dict(prior=self.prior, target=self.target, observed=self.processed,
                    positive=self.positive, negative=self.negative, third=self.third,
                    created=self.created, split=self.split, rechecked=self.rechecked, rejected=self.rejected,
                    count=None if data is None else data.bit_count(),
                    offsets=None if data is None else format(data, "x"),
                    shape=picture.shape, checks=dict(self.cost))


def legal(command):
    return (type(command) in (list, tuple) and len(command) == 3 and all(type(v) is int for v in command)
            and 1 <= command[0] <= 6 and (all(0 <= v < 64 for v in command[1:]) if command[0] == 6
                                         else tuple(command[1:]) == (-1, -1)))


class Reads:
    """A history belongs to one public interval. Revocation replays its surviving evidence."""

    def __init__(self):
        self.rows = {}
        self.events = set()
        self.index = {}
        self.shape = None

    def observe(self, command, event, before, after):
        require(isinstance(event, str) and event and event not in self.events and legal(command)
                and before.shape == after.shape and self.shape in (None, before.shape), "invalid command history")
        self.shape = before.shape
        self.events.add(event)
        self.rows.setdefault(tuple(command), []).append(Occurrence(event, before, after))

    def revoke(self, events):
        affected = {cmd for cmd, rows in self.rows.items() if any(r.event in events for r in rows)}
        for cmd in affected:
            self.rows[cmd] = [row for row in self.rows[cmd] if row.event not in events]
        for key in [key for key in self.index if key[0] in affected]:
            del self.index[key]

    def freeze(self, command, picture, targets):
        """A target is (site, proposed value). No current reply or future receipt is an argument."""
        require(legal(command) and self.shape in (None, picture.shape), "detached command or current shape")
        cmd = tuple(command)
        targets = tuple(targets)
        bases, answers, seen = {}, [], set()
        history = self.rows.get(cmd, ())
        for site, value in targets:
            picture.at(site)
            require(type(value) is int and 0 <= value <= 255 and site not in seen, "duplicate or invalid target")
            seen.add(site)
            old = picture.pixels[site-1]
            if value == old:
                continue
            key = cmd, old, value
            if key not in self.index:
                self.index[key] = Distinction(old, value)
            state = self.index[key]
            if (old, value) not in bases:
                state.fit(history)
                bases[old, value] = state.proof(picture)
            reason = state.query(picture, site)
            answers.append(dict(site=site, prior=old, target=value, reason=reason,
                                rechecked=reason == "restore" and state.rechecked is not None))
        body = dict(command=list(cmd), frame=picture.seal, targets=[list(r) for r in targets],
                    records=[[r.event, r.before.seal, r.after.seal] for r in history],
                    proofs=list(bases.values()), answers=answers, authority=False)
        return dict(body, seal=digest(body))

    def verify(self, packet, command, picture, targets):
        # A clean replay also catches stale incremental state.
        fresh = Reads()
        for row in self.rows.get(tuple(command), ()):
            fresh.observe(command, row.event, row.before, row.after)
        require(digest(packet) == digest(fresh.freeze(command, picture, targets)), "detached read or lost witness")
