"""Learn partial programs on local return paths of a public action.

An observation can be a factor of a broader effect. No palette, support,
command number or absolute position is carried across an instance boundary.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass

from scripts.v21_dimension_program import Catalog, identify, require
from scripts.v21_effect_frontier import describe, readers


@dataclass(frozen=True)
class Transport:
    """Addressed in the *current* image, after the supporting public receipt."""
    members: tuple
    offset: tuple
    value: int
    substrate: int
    event: int
    command: tuple
    changes: int


@dataclass(frozen=True)
class Proposal:
    role: Transport
    ports: tuple
    powers: int
    delta: tuple
    edits: tuple

    def agrees(self, screen):
        return all(screen[k] == v for k, v in self.edits)


def ports(menu):
    """The order of the currently legal, argument-free ordinary commands."""
    require(len(menu) == len(set(menu)), "repeated menu slot")
    return tuple(sorted(i for i in menu if 1 <= i <= 5))


def learned_roles(before, after, width, event, command):
    """The two-arrow case of a finite correspondence, including disconnected cells."""
    require(len(before) == len(after) and len(before) and width > 0 and len(before) % width == 0,
            "unaligned images")
    groups = defaultdict(list)
    if before == after:
        return ()
    for i, (a, b) in enumerate(zip(before, after, strict=True)):
        if a != b:
            groups[a, b].append(i)
    size = sum(map(len, groups.values()))
    counts = Counter(after)
    answers = []
    for (u, v), source in groups.items():
        target = groups.get((v, u))
        if not target or len(source) != len(target) or counts[u] > counts[v]:
            continue
        dx = target[0] % width - source[0] % width
        dy = target[0] // width - source[0] // width
        if any(j % width - i % width != dx or j // width - i // width != dy
               for i, j in zip(source, target, strict=True)):
            continue
        answers.append(Transport(tuple(target), (dx, dy), u, v, event, tuple(command), size))
    return tuple(answers)


def rotate(offset, power):
    x, y = offset
    for _ in range(power % 4):
        x, y = -y, x
    return x, y


def bind(role, menu, command, screen, width, power):
    """Bind two legs in the target. All destination colours come from that target."""
    if (power not in range(4) or not screen or width <= 0 or len(screen) % width
            or not role.members or len(set(role.members)) != len(role.members) or role.value == role.substrate
            or role.command[0] not in range(1, 6) or command[0] not in range(1, 6)
            or role.command[0] not in menu or command[0] not in menu or role.command[1:] != (-1, -1)
            or tuple(command[1:]) != (-1, -1)):
        return None
    dx, dy = rotate(role.offset, power)
    shift = dy*width + dx
    edits = []
    for i in role.members:
        j = i + shift
        if not (0 <= i < len(screen) and 0 <= i % width + dx < width and 0 <= j < len(screen)
                and screen[i] == role.value and screen[j] == role.substrate):
            return None
        edits.extend(((i, screen[j]), (j, screen[i])))
    slots = menu.index(role.command[0]), menu.index(command[0])
    return Proposal(role, slots, power, (dx, dy), tuple(sorted(edits)))


class Measures:
    def __init__(self):
        self.catalog = Catalog()
        self.terms = {}
        for status in (False, True):
            inputs, operations = readers(self.catalog, settled=status)
            self.terms[status] = inputs | operations

    def vector(self, role, menu, command, width, size, *, settled):
        x, y = role.members[0] % width, role.members[0] // width
        fields = dict(origin=[x, y], offset=list(role.offset),
                      members=sorted([i % width-x, i // width-y] for i in role.members),
                      substrate=role.substrate, content=role.value, pitch=width, capacity=size,
                      previous_edit_count=role.changes, menu_size=len(menu),
                      old_port=menu.index(role.command[0]), new_port=menu.index(command[0]))
        return describe(self.catalog, self.terms[settled], fields, settled=settled)


def offers(roles, menu, command, screen, width):
    for role in roles:
        for power in range(4):
            proposal = bind(role, menu, command, screen, width, power)
            if proposal is not None:
                yield proposal


def evidence(roles, menu, command, screen, width, after, measures):
    """Observe the disposition of each measurable proposal only at settlement."""
    memo = {}
    for candidate in offers(roles, menu, command, screen, width):
        if candidate.role not in memo:
            memo[candidate.role] = measures.vector(candidate.role, menu, command, width, len(screen), settled=True)
        yield memo[candidate.role], candidate.powers, candidate.agrees(after)


def candidates(roles, menu, command, screen, width, forecast, table):
    """Fill only missing reads. Veto complete conflicting programs symmetrically."""
    if command[0] not in menu:
        return []
    variants = []
    demands = defaultdict(set)
    for role in roles:
        if role.command[0] not in menu:
            continue
        slots = menu.index(role.command[0]), menu.index(command[0])
        if slots not in table:
            continue
        candidate = bind(role, menu, command, screen, width, table[slots])
        if candidate is None:
            continue
        if any(k in forecast and forecast[k] != v for k, v in candidate.edits):
            continue
        if all(k in forecast for k, _ in candidate.edits):
            continue
        for k, v in candidate.edits:
            demands[k].add(v)
        variants.append(candidate)
    return [p for p in variants if all(len(demands[k]) == 1 for k, _ in p.edits)]


def predicates(read, power, copies, covered, previous, current, count):
    """Pre-dispatch conditions. No family, absolute button, position, time or colour id."""
    return dict(experienced=previous, observed_here=current, continues=power == 0,
                reverses=power == 2, partial=covered > 0, has_local=count > 0,
                multiple_members=read["size"] > 1, complete_colour=copies == read["size"],
                same_axis=power % 2 == 0, full_exchange=read["previous_edit_count"] == 2*read["size"],
                rectangular=read["along"]*read["across"] == read["size"],
                matching_stride=read["along"] == read["stride"], touches=read["along"] >= read["stride"],
                symmetric=read["along"] == read["across"], horizontal_component=read["direction"][0] != 0,
                diagonal=all(read["direction"]))


class Prefix:
    """Temporal state dies at isolation. Prior evidence of command experience is separate."""

    def __init__(self):
        self.roles = ()
        self.seen = {}
        self.here = {}
        self.measures = Measures()

    def features(self, proposal, menu, command, screen, width, base):
        role = proposal.role
        vector = self.measures.vector(role, menu, command, width, len(screen), settled=False)
        covered = sum(int(k in base) for k, _ in proposal.edits)
        return predicates(vector, proposal.powers, screen.count(role.value), covered,
                          command in self.seen, command in self.here, len(base))

    def settle(self, step, command, menu, before, width, aligned, after):
        if not aligned:
            self.roles = ()
            self.here.clear()
            return
        self.here[command] = self.seen[command] = step
        self.roles = learned_roles(before, after, width, step, command) if command[0] in menu else ()


def local_key(proposal, width):
    role = proposal.role
    x, y = role.members[0] % width, role.members[0] // width
    form = tuple((i % width - x, i // width - y) for i in role.members)
    return (proposal.ports, proposal.powers), (form, role.offset, role.value, role.substrate)


def accepts(features, when):
    return all(features[k] == expected for k, expected in when.items())


class Rebound:
    """Each session has its own target-only state; programs have no access to the reply."""

    def __init__(self, family, programs, guards):
        require(family and "-" not in family, "expected the target family")
        self.family = family
        self.table = {}
        self.proofs = {}
        for record in programs:
            params = record["bindings"]
            slots = params["old_port"], params["new_port"]
            require(record["id"] == identify({k: v for k, v in record.items() if k != "id"}) and
                    set(params) == {"old_port", "new_port", "quarter_turns"} and
                    all(type(k) is int and 0 <= k < bound for k, bound in
                        zip((*slots, params["quarter_turns"]), (5, 5, 4), strict=True)) and
                    record["conditions"] == dict(complete_members=True, inverse_from_distinct_family=True,
                                                 free_menu_rank=True, current_values=True) and
                    len({g.split("-")[0] for _, g, _ in record["sources"]}) >= 2, "unbound program")
            require(record["family"] == family and slots not in self.proofs and
                    all(g.split("-")[0] != family for _, g, _ in record["sources"]), "inadmissible supplier")
            self.proofs[slots] = record
            self.table[slots] = params["quarter_turns"]
        require(all(guard["witnesses"] and guard["when"] and guard["proof"] and
                    all(g.split("-")[0] != family for _, g, _ in guard["witnesses"]) for guard in guards),
                "target label in condition")
        self.guards = sorted(guards, key=lambda d: (len(d["when"]), sorted(d["when"].items())))
        self.state = Prefix()
        self.first_program, self.first_binding, self.first_command = {}, {}, {}
        self.past = defaultdict(list)

    def decisions(self, raw_menu, command, screen, width, base, *, protected=False):
        """Return additions, including the broad exploratory arm, before accessing a receipt."""
        if protected:
            return []
        menu = ports(raw_menu)
        candidates_now = candidates(self.state.roles, menu, command, screen, width, base, self.table)
        result = []
        for p in candidates_now:
            features = self.state.features(p, menu, command, screen, width, base)
            key = local_key(p, width)
            primary = self.proofs[p.ports]
            # Resolve a local exception only within the contradicted read.
            # Another projection or another independent member can still pass.
            eligible = []
            conflicts = set()
            for guard in self.guards:
                when = guard["when"]
                if not accepts(features, when):
                    continue
                past = [event for event, values, ok in self.past[key[0]] if not ok and accepts(values, when)]
                if past:
                    conflicts.update(past)
                    continue
                eligible.append(guard)
            result.append(dict(proposal=p, source=primary, features=features,
                               guard=eligible[0] if eligible else None,
                               conflicts=sorted(conflicts), first_program=self.first_program.get(key[0]),
                               first_binding=self.first_binding.get(key), first_command=self.first_command.get(command)))
        return result

    def settle(self, step, command, raw_menu, before, width, aligned, after, decisions=()):
        menu = ports(raw_menu)
        if aligned:
            for p in offers(self.state.roles, menu, command, before, width):
                if p.agrees(after):
                    key = local_key(p, width)
                    self.first_program.setdefault(key[0], step)
                    self.first_binding.setdefault(key, step)
            self.first_command.setdefault(command, step)
            for d in decisions:
                p = d["proposal"]
                self.past[local_key(p, width)[0]].append((step, d["features"], p.agrees(after)))
        else:
            self.past.clear()
        self.state.settle(step, command, menu, before, width, aligned, after)
