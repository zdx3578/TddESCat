"""Generate controls from the completed public prefix. No outcomes or game identifiers enter this module."""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from functools import cached_property
from itertools import chain

from tests.bench.v21_control_protocol import require


def move(i, dx, dy, w, h):
    x, y = i % w+dx, i//w+dy
    return y*w+x if 0 <= x < w and 0 <= y < h else None


def adjacent(i, w, h):
    x, y = i % w, i//w
    if x:
        yield i-1
    if y:
        yield i-w
    if x+1 < w:
        yield i+1
    if y+1 < h:
        yield i+w


def support(i, frame, w, h, cache=None):
    color = frame[i]
    seen, pending = {i}, [i]
    while pending:
        for j in adjacent(pending.pop(), w, h):
            if frame[j] == color and j not in seen:
                seen.add(j)
                pending.append(j)
    x0, y0 = min(j % w for j in seen), min(j//w for j in seen)
    stamp = sum(1 << (j-x0-y0*w) for j in seen)
    if cache is not None:
        for j in seen:
            cache[j] = j % w-x0, j//w-y0, stamp
    return i % w-x0, i//w-y0, stamp


def coordinates(i, w):
    return i % w, i//w


def transitions(edits):
    groups = defaultdict(list)
    for cell, transition in edits.items():
        groups[transition].append(cell)
    return {k: tuple(sorted(v)) for k, v in groups.items()}


def exchanged(groups, w):
    """The reverse relation must translate the entire member set, never a favourable subset."""
    for (a, b), origin in groups.items():
        if a > b:
            continue
        destination = groups.get((b, a))
        if not destination or len(origin) != len(destination):
            continue
        dx, dy = destination[0] % w-origin[0] % w, destination[0]//w-origin[0]//w
        if all(j % w-i % w == dx and j//w-i//w == dy for i, j in zip(origin, destination, strict=True)):
            yield origin, destination, dx, dy


def linked(edits, groups, w, h):
    """Components of the net difference, joined also by fully witnessed exchanges."""
    left = set(edits)
    counterparts = {}
    for a, b, _, _ in exchanged(groups, w):
        cells = a+b
        for j in cells:
            counterparts[j] = cells[0]
        counterparts[cells[0]] = cells
    parts = []
    while left:
        seed = left.pop()
        opened, members = [seed], [seed]
        while opened:
            i = opened.pop()
            extra = counterparts.get(i, ())
            extra = (extra,) if isinstance(extra, int) else extra
            for j in chain(adjacent(i, w, h), extra):
                if j in left:
                    left.remove(j)
                    opened.append(j)
                    members.append(j)
        parts.append(tuple(sorted(members)))
    return tuple(sorted(parts, key=lambda p: (-len(p), p)))


def changed(before, after):
    return {i: (a, b) for i, (a, b) in enumerate(zip(before, after, strict=True)) if a != b}


@dataclass
class Evidence:
    step: int
    command: tuple
    menu: tuple
    width: int
    height: int
    before: bytes
    after: bytes

    @cached_property
    def edits(self):
        return changed(self.before, self.after)

    @cached_property
    def groups(self):
        return transitions(self.edits)

    @cached_property
    def reciprocal(self):
        return tuple(exchanged(self.groups, self.width))

    @cached_property
    def parts(self):
        return linked(self.edits, self.groups, self.width, self.height)

    @cached_property
    def origin(self):
        if self.command[0] != 6:
            return None
        return self.command[2]*self.width+self.command[1]

    @cached_property
    def domain(self):
        return support(self.origin, self.before, self.width, self.height) if self.origin is not None else ()

    @cached_property
    def packed(self):
        return int.from_bytes(self.before, "little")


@dataclass(frozen=True)
class Goal:
    kind: str
    required: dict
    source: int | None = None

    def cells(self, width):
        return [[i % width, i//width, a, b] for i, (a, b) in sorted(self.required.items())]

    @cached_property
    def groups(self):
        return transitions(self.required)


def requested(row):
    return Goal("fixed", {y*row["extent"][1]+x: (a, b) for x, y, a, b in row["target"]})


def objectives(last):
    """Precommit member goals without asking which actions or forecasts might satisfy them."""
    if last is None or not last.edits:
        return []
    histogram = Counter(last.after)
    possibilities = []
    for origin, destination, dx, dy in exchanged(last.groups, last.width):
        a, b = last.edits[origin[0]]
        if histogram[a] > histogram[b]:
            origin, destination, dx, dy = destination, origin, -dx, -dy
            a, b = b, a
        cells = tuple(sorted(origin+destination))
        possibilities.append((cells, origin, destination, dx, dy, histogram[a] == histogram[b]))
    if not possibilities:
        best = last.parts[0]
        return [Goal("restore_region", {i: last.edits[i][::-1] for i in best}, last.step)]
    best, _, current, dx, dy, ambiguous = min(possibilities, key=lambda x: (-len(x[0]), x[0]))
    restore = Goal("restore_exchange", {i: last.edits[i][::-1] for i in best}, last.step)
    if ambiguous:
        return [restore]
    now = last.after
    content, substrate = last.edits[current[0]][::-1]
    required = {}
    for i in current:
        j = move(i, dx, dy, last.width, last.height)
        if j is None or now[i] != content or now[j] != substrate:
            return [restore]
        required[i], required[j] = (content, substrate), (substrate, content)
    return [restore, Goal("continue_exchange", required, last.step)]


@dataclass
class Ledger:
    examples: list = field(default_factory=list)
    index: dict = field(default_factory=lambda: defaultdict(list))
    by_command: dict = field(default_factory=lambda: defaultdict(list))
    previous: dict | None = None

    def advance(self, row):
        prior = self.previous
        self.previous = row
        if prior is None or prior["stream"] != row["stream"] or row["segment"] >= prior["step"]:
            self.examples.clear()
            self.index.clear()
            self.by_command.clear()
            return
        require(prior["step"]+1 == row["step"] and row["segment"] == prior["segment"] and
                row["extent"] == prior["extent"] and 1 <= prior["action"][0] <= 6, "ineligible antecedent")
        height, width = row["extent"]
        e = Evidence(prior["step"], tuple(prior["action"]), tuple(sorted(prior["menu"])), width, height,
                     bytes.fromhex(prior["before"]), bytes.fromhex(row["before"]))
        self.examples.append(e)
        self.by_command[e.command].append(e)
        for pair in e.groups:
            self.index[pair].append(e)

    def ending(self):
        return self.examples[-1] if self.examples else None


def legal(command, menu, w, h):
    code, x, y = command
    if code not in menu:
        return False
    if code == 6:
        return 0 <= x < min(w, 64) and 0 <= y < min(h, 64)
    return 1 <= code <= 5 and (x, y) == (-1, -1)


def difference_bits(packed, previous, mask):
    """Set of all unequal pixels, encoded at the lowest bit of each byte."""
    different = packed ^ previous
    different |= different >> 1
    different |= different >> 2
    different |= different >> 4
    return different & mask


def minimal(rows):
    """Inclusion-minimal read differences. Retain tied witnesses and conflicting answers."""
    groups = defaultdict(list)
    for key, example in rows:
        groups[key].append(example)
    front = []
    for key in sorted(groups, key=int.bit_count):
        if not any(other & key == other for other in front):
            front.append(key)
    return sorted((e for key in front for e in groups[key]), key=lambda r: r.step)


def inverse_members(e, goal, counter):
    """Only offsets induced by an actual observation of the rarest required transition can work."""
    sizes = [(len(e.groups.get(k, ())), k) for k in goal.groups]
    if any(n < len(goal.groups[k]) for n, k in sizes):
        return
    _, key = min(sizes)
    site = goal.groups[key][0]
    w, h = e.width, e.height
    witness = e.groups[key]
    if len(witness) == len(goal.groups[key]):
        witness = witness[:1]
    for i in witness:
        dx, dy = site % w-i % w, site//w-i//w
        counter["translations_checked"] += 1
        if all(e.edits.get(move(j, -dx, -dy, w, h)) == pair for j, pair in goal.required.items()):
            counter["member_preimages"] += 1
            yield dx, dy


def transform_command(e, offset, frame, menu, domain, cost, palette=None):
    dx, dy = offset
    w, h = e.width, e.height
    command = e.command
    if command[0] == 6:
        command = 6, command[1]+dx, command[2]+dy
    if not legal(command, menu, w, h):
        cost["unavailable"] += 1
        return None
    if command[0] == 6:
        i = command[2]*w+command[1]
        trigger = e.before[e.origin]
        if frame[i] != (palette or {}).get(trigger, trigger):
            cost["wrong_trigger"] += 1
            return None
        if dx or dy or palette:
            if i not in domain:
                support(i, frame, w, h, domain)
            if domain[i] != e.domain:
                cost["changed_trigger_shape"] += 1
                return None
    return command


def project(e, offset, frame, goal):
    """An incompatible outside region can be withheld. Each linked region is indivisible."""
    dx, dy = offset
    changes = {}
    withdrawn = []
    for k, part in enumerate(e.parts):
        tentative = {}
        for i in part:
            j = move(i, dx, dy, e.width, e.height)
            a, b = e.edits[i]
            if j is None or frame[j] != a:
                withdrawn.append(k)
                break
            tentative[j] = b
        else:
            changes.update(tentative)
    if not all(changes.get(i) == b for i, (_, b) in goal.required.items()):
        return None
    return changes, withdrawn

def relative_pair(e, goal, frame, cost):
    """Rebind the two colours only if the complete exchange has a witness on each side before the click."""
    if len(goal.groups) > 2:
        return
    a, b = min(goal.groups)
    if any(pair not in ((a, b), (b, a)) for pair in goal.groups):
        return
    pivot = goal.groups[a, b][0]
    w, h = e.width, e.height
    for left, right, _, _ in e.reciprocal:
        if len(left) < max(map(len, goal.groups.values())):
            continue
        for start, end in ((left, right), (right, left)):
            u, v = e.edits[start[0]]
            if (u, v) == (a, b):
                continue
            if len(start) == len(goal.groups[a, b]):
                test = start[:1]
            else:
                test = start
            for i in test:
                cost["palette_shifts"] += 1
                dx, dy = pivot % w-i % w, pivot//w-i//w
                mapping = {u: a, v: b}
                payload = {}
                for old in chain(start, end):
                    tx = move(old, dx, dy, w, h)
                    x, y = e.edits[old]
                    if tx is None or frame[tx] != mapping[x]:
                        break
                    payload[tx] = mapping[y]
                else:
                    if all(payload.get(j) == value for j, (_, value) in goal.required.items()):
                        yield (dx, dy), mapping, payload
