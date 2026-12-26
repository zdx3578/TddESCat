"""Point-contact hypotheses derived from previously executed, current-segment public effects only."""

from collections import Counter, defaultdict
from dataclasses import dataclass

from tests.bench.v21_control_protocol import require
from tests.bench.v21_target_control_terms import requested


def orientations():
    """Signed permutation matrices of the pixel axes, with the untranslated reading first."""
    for transpose in (False, True):
        for a in (1, -1):
            for b in (1, -1):
                yield (0, a, b, 0) if transpose else (a, 0, 0, b)


BASES = tuple(orientations())


def apply(basis, x, y):
    a, b, c, d = basis
    return a*x+b*y, c*x+d*y


def position(w, h, x, y):
    return x+y*w if 0 <= x < w and 0 <= y < h else None


@dataclass(frozen=True)
class FrameMap:
    width: int
    height: int
    code: int
    dx: int
    dy: int

    def forward(self, old):
        x, y = apply(BASES[self.code], old % self.width, old//self.width)
        return position(self.width, self.height, x+self.dx, y+self.dy)

    def backward(self, current):
        a, b, c, d = BASES[self.code]
        x, y = current % self.width-self.dx, current//self.width-self.dy
        return position(self.width, self.height, a*x+c*y, b*x+d*y)


def local_shape(record, transform, frame):
    """Equality with the centre of a unit neighbourhood is independent of a pigment's name."""
    old = record.origin
    new = transform.forward(old)
    w, h = record.width, record.height
    if new is None:
        return False
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            i = position(w, h, old % w+dx, old//w+dy)
            if i is None:
                continue
            j = transform.forward(i)
            if j is None or (record.before[i] == record.before[old]) != (frame[j] == frame[new]):
                return False
    return True


def put(forward, reverse, u, v):
    return forward.setdefault(u, v) == v and reverse.setdefault(v, u) == u


def pigment(record, goal, transform, frame, allow_alias):
    """Bind one injective renaming on *all* required prior/next readings and on the trigger."""
    f, r = {}, {}
    for site, pair in goal.required.items():
        i = transform.backward(site)
        change = record.edits.get(i)
        if change is None or (not allow_alias and change != pair):
            return None
        if not all(put(f, r, u, v) for u, v in zip(change, pair, strict=True)):
            return None
    contact = transform.forward(record.origin)
    if contact is None or not put(f, r, record.before[record.origin], frame[contact]):
        return None
    if not allow_alias and any(k != v for k, v in f.items()):
        return None
    return f


def fit(record, frame, goal, transform, palette):
    """Determine whether every *whole* connected effect used by the preimage still binds."""
    support = {transform.backward(i) for i in goal.required}
    selected = [part for part in record.parts if not support.isdisjoint(part)]
    projected = {}
    for part in selected:
        for i in part:
            j = transform.forward(i)
            a, b = record.edits[i]
            x = palette.get(a, a)
            y = palette.get(b, b)
            if j is None or frame[j] != x or x == y:
                return None
            if (a not in palette and a in palette.values()) or (b not in palette and b in palette.values()):
                return None
            projected[j] = y
    require(all(projected.get(i) == b for i, (_, b) in goal.required.items()), "clipped target")
    return projected


def variants(record, frame, goal, excluded, counts):
    """The action is obtained by transporting an observed trigger, never by a centre convention."""
    w, h = record.width, record.height
    sizes = sorted((len(record.groups.get(pair, ())), pair) for pair in goal.groups)
    if len(record.edits) < len(goal.required):
        return
    literal = all(n >= len(goal.groups[pair]) for n, pair in sizes)
    # Colour-variable witnesses must be tied to a real change of the clicked member.
    allow_alias = record.origin in record.edits
    if not literal and not allow_alias:
        return
    pivot = min(goal.groups, key=lambda key: (-len(goal.groups[key]), key)) if allow_alias else sizes[0][1]
    j = goal.groups[pivot][0]
    if allow_alias:
        sources = (i for coords in record.groups.values() if len(coords) >= len(goal.groups[pivot]) for i in coords)
    else:
        sources = record.groups[pivot]
    # Only a single anchor is expanded. Other demanded offsets are verified, not enumerated.
    for i in sources:
        for code, basis in enumerate(BASES):
            counts["anchors"] += 1
            u, v = apply(basis, record.origin % w-i % w, record.origin//w-i//w)
            x, y = j % w+u, j//w+v
            if not (0 <= x < w and 0 <= y < h) or (6, x, y) in excluded:
                continue
            a, b = apply(basis, i % w, i//w)
            transform = FrameMap(w, h, code, j % w-a, j//w-b)
            if not local_shape(record, transform, frame):
                continue
            palette = pigment(record, goal, transform, frame, allow_alias)
            if palette is None:
                continue
            changed = sorted((k, val) for k, val in palette.items() if k != val)
            if changed and record.origin not in record.edits:
                continue
            counts["aligned"] += 1
            effect = fit(record, frame, goal, transform, palette)
            if effect is not None:
                counts["whole"] += 1
            yield (6, x, y), dict(step=record.step, basis=code, dx=transform.dx, dy=transform.dy,
                                  palette=changed, whole=effect is not None)


def projected(record, frame, goal, command, witness):
    transform = FrameMap(record.width, record.height, *[witness[k] for k in ("basis", "dx", "dy")])
    require(record.step == witness["step"] and record.command[0] == 6 and local_shape(record, transform, frame)
            and transform.forward(record.origin) == command[1]+record.width*command[2], "wrong contact")
    palette = pigment(record, goal, transform, frame, record.origin in record.edits)
    require(palette is not None and dict(witness["palette"]) == {k: v for k, v in palette.items() if k != v},
            "inconsistent pigment binding")
    result = fit(record, frame, goal, transform, palette)
    require(witness["whole"] == (result is not None), "different scope")
    return result


def generate(q, fixed, ledger):
    if fixed is None or fixed["reason"] != "fallback" or 6 not in q["menu"]:
        return [], Counter()
    frame = bytes.fromhex(q["before"])
    goal = requested(q)
    require(goal.required, "missing original purpose")
    excluded = set(map(tuple, q["commands"]))
    current = tuple(sorted(q["menu"]))
    direct, proposed = defaultdict(list), defaultdict(list)
    cost = Counter(asked=1)
    for record in ledger.examples:
        if record.command[0] != 6 or record.menu != current or not record.edits:
            continue
        cost["observations"] += 1
        if record.command not in excluded and record.before[record.origin] == frame[record.origin]:
            direct[record.command].append(record.step)
        for cmd, proof in variants(record, frame, goal, excluded, cost):
            proposed[cmd].append(proof)
    rows = []
    for cmd in sorted(set(direct) | set(proposed)):
        rows.append(dict(command=cmd, direct=direct.get(cmd, []), aligned=proposed.get(cmd, [])))
        cost["literal"] += int(cmd in direct)
        cost["contact"] += 1
    return rows, cost
