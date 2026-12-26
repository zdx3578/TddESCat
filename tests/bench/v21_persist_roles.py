"""Independently bind all shape members on prior public and projected images."""

from dataclasses import dataclass
from functools import lru_cache

from tests.bench.v21_advance_compare import public_source
from tests.bench.v21_persist_diagrams import vectors
from tests.bench.v21_unseen_protocol import require


def shift(p, d):
    return p[0]+d[0], p[1]+d[1]


def difference(p, q):
    return p[0]-q[0], p[1]-q[1]


def positions(image, width, colour):
    i = image.find(colour)
    while i >= 0:
        yield i % width, i // width
        i = image.find(colour, i+1)


def read(image, width, point):
    x, y = point
    return image[y*width+x] if 0 <= x < width and 0 <= y*width < len(image) else -1


@dataclass
class Pose:
    active: tuple
    others: dict
    cells: dict


def layer(image, width, mask, active, others):
    cells = {p: read(image, width, p)
             for origin in (active, *others) for p in (shift(origin, d) for d in mask)}
    require(len(cells) == len(mask)*(1+len(others)), "overlapping members")
    return Pose(active, others, cells)


@lru_cache(maxsize=512)
def contact(image, width, shell, core, pigment, signal, size):
    def body(origin, mask):
        return {read(image, width, shift(origin, d)) for d in mask}

    background = {}
    for p in positions(image, width, pigment):
        origin = difference(p, shell[0])
        if body(origin, shell) != {pigment}:
            continue
        marks = body(origin, core)
        if len(marks) == 1 and not marks & {signal, pigment, -1}:
            background[origin] = marks.pop()
    require(len(background)+1 == size, "incorrect contact count")
    occupied = {shift(origin, d) for origin in background for d in shell+core}
    candidates = []
    for p in positions(image, width, signal):
        origin = difference(p, core[0])
        if body(origin, core) != {signal} or not body(origin, shell) <= {pigment, signal}:
            continue
        count = sum(read(image, width, shift(origin, d)) == signal for d in shell)
        if (count < len(shell) and image.count(pigment)+count == size*len(shell)
                and not any(shift(origin, d) in occupied for d in shell+core)):
            candidates.append(origin)
    require(len(candidates) == 1, "no unique active contact")
    return layer(image, width, shell+core, candidates[0], background)


@lru_cache(maxsize=512)
def track(image, width, mask, primary, secondary):
    rim = {shift(p, d) for p in mask for d in ((1, 0), (-1, 0), (0, 1), (0, -1))}.difference(mask)

    def origins(value):
        for pixel in positions(image, width, value):
            origin = difference(pixel, mask[0])
            if all(read(image, width, shift(origin, d)) == value for d in mask) and not any(
                    read(image, width, shift(origin, d)) == value for d in rim):
                yield origin

    active = list(origins(primary))
    require(len(active) == 1, "no unique active track")
    return layer(image, width, mask, active[0], {o: secondary for o in origins(secondary)})


@dataclass
class Role:
    name: str
    width: int
    args: tuple
    mask: tuple
    motions: dict
    observed: list
    reset: tuple = ()
    periods: tuple = ()

    def decode(self, image):
        parser = contact if self.name == "contact" else track
        return parser(bytes(image), self.width, *self.args)


def basis(spec, item, tape):
    require(len(spec) == 8 and spec[0] in ("contact", "track"), "bad role definition")
    tag, proofs, shape, f, g, h, k, displacements = spec
    ids = [public_source(item, n, tape) for n in proofs.split(":")]
    require(ids == sorted(set(ids)) and ids, "incomplete role support")
    mask = tuple(vectors(shape, 2))
    motions = {s[:3]: s[3:] for s in vectors(displacements, 5)}
    if tag == "contact":
        core = tuple(vectors(f, 2))
        args = (mask, core, int(g), int(h), int(k))
        role = Role(tag, item.width, args, mask+core, motions, [])
    else:
        args = (mask, int(f), int(g))
        role = Role(tag, item.width, args, mask, motions, [], tuple(map(int, h.split(":"))),
                    tuple(map(int, k.split(":"))))
        require(role.periods == tuple(sorted(set(role.periods))) and min(role.periods) > 0, "bad period")
    require(mask and len(set(role.mask)) == len(role.mask) and min(min(p) for p in role.mask) >= 0,
            "invalid shape")
    supports = set()
    for number in ids:
        r = tape[number-1]
        require(r.width == item.width and len(r.pixels) == len(r.result) == len(item.pixels), "resolution drift")
        a, b = role.decode(r.pixels), role.decode(r.result)
        role.observed.append((r, a, b))
        if r.command in motions and a.active != b.active:
            require(difference(b.active, a.active) == motions[r.command], "disputed motion")
            supports.add(r.command)
    require(supports == set(motions), "unmeasured displacement")
    require(role.observed[-1][2] == role.decode(item.pixels), "unattached root")
    return role


def surface(role, frame, pose, cmd):
    if cmd[0] == 6:
        point = cmd[1:]
        if difference(point, pose.active) in role.mask:
            return "active"
        return "other" if any(difference(point, p) in role.mask for p in pose.others) else "outside"
    dest = shift(pose.active, role.motions[cmd])
    if role.name == "track":
        return tuple(read(frame, role.width, shift(dest, d)) for d in role.mask)
    entered = set()
    for d in role.mask:
        pos = shift(dest, d)
        value = read(frame, role.width, pos)
        if value < 0 or pos in pose.cells and difference(pos, pose.active) not in role.mask:
            return dest in pose.others
        if pos not in pose.cells:
            entered.add(value)
    return frozenset(entered)


def contact_answers(kind, role, image, cmd):
    pose = role.decode(image)
    categories = []
    target = surface(role, image, pose, cmd)
    if kind in ("contact_transfer", "contact_all"):
        require(not any(r.command == cmd and surface(role, r.pixels, a, r.command) == target
                        for r, a, _ in role.observed), "skipped comparable motion")
    if kind == "contact_all":
        require(not any(r.command in role.motions and surface(role, r.pixels, a, r.command) == target
                        for r, a, _ in role.observed), "skipped measured surface")
    for r, a, b in role.observed:
        if kind == "contact_select":
            eligible = r.command[0] == 6
        elif kind == "contact_transfer":
            eligible = r.command in role.motions
        else:
            require(kind in ("contact_move", "contact_all"), "bad contact question")
            eligible = r.command == cmd
        if not eligible:
            continue
        match = target == surface(role, r.pixels, a, r.command)
        categories.append((r.number, 1+int(kind != "contact_all" and not match),
                           1+int(a.active != b.active)+2*int(a.others != b.others)))
    return categories


def track_answers(kind, role, image, cmd, copies):
    pose = role.decode(image)
    categories = []
    if kind == "track_return":
        home = role.observed[0][1].active
        require(cmd == role.reset, "different return")
        return [(r.number, 1+int((a.active != home) != bool(copies.current)),
                 1+int(b.active != home or bool(b.others))) for r, a, b in role.observed if r.command == role.reset]
    if kind == "track_hold":
        return [(r.number, 1+int(a.active != pose.active), 1+int(a.active != b.active or a.others != b.others))
                for r, a, b in role.observed if r.command == cmd]
    require(kind in ("track_surface", "track_exact", "track_occluded"), "bad trajectory question")
    target = surface(role, image, pose, cmd)
    matches = exact = False
    for r, a, b in role.observed:
        if r.command not in role.motions:
            continue
        match = target == surface(role, r.pixels, a, r.command)
        anchor = a.active == pose.active and r.command == cmd
        matches |= match
        exact |= match and anchor
        eligible = anchor if kind == "track_occluded" else (match and (anchor or kind == "track_surface"))
        categories.append((r.number, 1+int(not eligible), 1+int(a.active != b.active)))
    if kind == "track_occluded":
        require(not matches and shift(pose.active, role.motions[cmd]) in pose.others and copies.overlap,
                "missing occlusion evidence")
    else:
        require(matches and exact == (kind == "track_exact"), "wrong trajectory condition")
    return categories
