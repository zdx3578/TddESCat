"""Prefix-only anti-unification over public endpoint edits. Standard Python 3.11+."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from operator import itemgetter
import argparse
import json
import re


def require(condition, message):
    if not condition:
        raise ValueError(message)


def frame(record):
    cells = bytes(int(symbol, 16) for symbol in record["x"])
    require(len(cells) == record["w"] * record["h"], "wrong extent")
    return cells, record["w"], record["h"]


def episodes(path):
    # Do not execute site scripts. Only command, progress boundaries and public grids enter this reader.
    text = path.read_text()
    prefix = 'window.AWM_REPLAY=window.AWM_REPLAY||{};window.AWM_REPLAY["' + path.stem[7:] + '"]='
    require(text.startswith(prefix), "unexpected envelope")
    payload = json.loads(text[len(prefix):].rstrip(";\n"))
    old, width, height = frame(payload["f0"])
    previous_progress = None
    for number, record in enumerate(payload["steps"], 1):
        if "p" in record:
            old, width, height = frame(record["p"])
        if previous_progress is not None:
            require(previous_progress == record["l"] or "p" in record, "progress gap")
        previous_progress = record["L"]
        command = record["a"]
        if command == "RESET":
            parsed = (0, None, None)
        else:
            match = re.fullmatch(r"ACTION([1-7])(?::(\d+),(\d+))?", command)
            require(match is not None, "action syntax")
            parsed = tuple(None if part is None else int(part) for part in match.groups())
            require((parsed[0] == 6) == (parsed[1] is not None), "click parameters")
            if parsed[0] == 6:
                require(parsed[1] < width and parsed[2] < height, "click outside")
        # Yield the input before decoding any returned pixels for this event.
        yield ("prepare", number, "p" in record, old, width, height, parsed)
        patch = record["n"]
        if isinstance(patch, list):
            current = bytearray(old)
            for value in patch:
                require(0 <= value >> 4 < len(old), "invalid patch")
                current[value >> 4] = value & 15
            new = bytes(current)
            columns, rows = width, height
        else:
            new, columns, rows = frame(patch)
        reason = ("reset" if parsed[0] == 0 else "isolated" if parsed[0] == 7
                  else "boundary" if record["l"] != record["L"] or (width, height) != (columns, rows)
                  else "ordinary")
        yield ("settle", reason, new)
        old, width, height = new, columns, rows


# A predicate names one pre-action read. A removed condition is absent from the guard.
FIELDS = ("command", "click_column", "click_row", "clicked_value", "prior_command")
COLUMNS = ("column", "row", "before", "after")
MASKS = sorted(range(16), key=lambda mask: (4 - mask.bit_count(), -mask))


class Input:
    def __init__(self, number, old, width, height, command, previous):
        self.masks = masks(old,width)
        self.number, self.old, self.width, self.height = number, old, width, height
        kind, column, row = command
        self.clicked = None if column is None else old[row * width + column]
        self.features = (*command, self.clicked, previous)
        # Independent pre-state readers, not a choice of location from the unseen difference.
        totals = {}
        for address, pigment in enumerate(old):
            group = totals.setdefault(pigment, [0, 0, 0])
            group[0] += address % width
            group[1] += address // width
            group[2] += 1
        self.anchors = {pigment: (horizontal // count, vertical // count)
                        for pigment, (horizontal, vertical, count) in totals.items()}
        if column is not None:
            self.anchors[-1] = (column, row)


class Fragment:
    def __init__(self, event, indices):
        self.event = event
        points = [(index % event.width, index // event.width) for index in indices]
        self.column = sum(point[0] for point in points) // len(points)
        self.row = sum(point[1] for point in points) // len(points)
        self.shape = tuple((horizontal-self.column, vertical-self.row) for horizontal, vertical in points)
        self.before = bytes(event.old[index] for index in indices)
        self.after = bytes(event.new[index] for index in indices)
        self.whole = len(indices) == len(event.changed)


def summarize(event, new):
    event.new = new
    event.changed = tuple(index for index, pair in enumerate(zip(event.old, new, strict=True))
                          if pair[0] != pair[1])
    facts = [(index % event.width, index // event.width, event.old[index], new[index])
             for index in event.changed]
    # A lossless sorted multiset under each retained subset, including multiplicity.
    event.projections = {}
    for mask in MASKS:
        columns = [index for index in range(4) if mask & (1 << index)]
        if not columns:
            event.projections[mask] = len(facts)
        else:
            take = itemgetter(*columns)
            event.projections[mask] = tuple(sorted(map(take, facts)))
    # The whole effect competes with its relational projections. Never assign an entity ID.
    groups = defaultdict(list)
    for index in event.changed:
        for key in ((), (0, event.old[index]), (1, new[index]), (2, event.old[index], new[index])):
            groups[key].append(index)
    event.parts = [Fragment(event, indices) for indices in dict.fromkeys(map(tuple, groups.values()))]


def pair_distance(left, right):
    action_differences = sum(left.features[index] != right.features[index] for index in range(3))
    if len(left.changed) != len(right.changed):
        return action_differences + 5, abs(len(left.changed)-len(right.changed)), -1
    for mask in MASKS:
        if left.projections[mask] == right.projections[mask]:
            return action_differences + 4-mask.bit_count(), 0, mask
    raise ValueError("lost empty projection")


def minimal_masks(left, right):
    accepted = []
    for mask in MASKS:
        if any(mask & prior == mask for prior in accepted):
            continue
        if left.projections[mask] == right.projections[mask]:
            accepted.append(mask)
    return [[COLUMNS[index] for index in range(4) if not mask & (1 << index)] for mask in accepted]


# Literal values are nonnegative. Negative values refer to an input role by rank.
# The extra token for the click color is always below the negative rank interval.
def color_terms(left, right):
    if left.before == right.before and left.after == right.after:
        return left.before, left.after
    bindings = {}
    before, after = [], []
    for rank, (old_left, old_right) in enumerate(zip(left.before, right.before, strict=True)):
        if old_left == old_right:
            before.append(old_left)
        else:
            before.append(bindings.setdefault((old_left, old_right), -rank-1))
    clicked = (left.event.clicked, right.event.clicked)
    for new_left, new_right in zip(left.after, right.after, strict=True):
        if new_left == new_right:
            after.append(new_left)
        elif (new_left, new_right) in bindings:
            after.append(bindings[new_left, new_right])
        elif (new_left, new_right) == clicked:
            after.append(-len(before)-1)
        else:
            return None
    return tuple(before), tuple(after)


def addresses(left, right):
    # Derive displacement only from two completed examples. The same pre-read must reproduce it.
    delta = right.column-left.column, right.row-left.row
    if delta == (0, 0):
        yield (None, False, False, left.column, left.row)
        return
    for source, first in left.event.anchors.items():
        second = right.event.anchors.get(source)
        if second is None:
            continue
        if all(not difference or difference == second[axis]-first[axis]
               for axis, difference in enumerate(delta)):
            vary_column, vary_row = bool(delta[0]), bool(delta[1])
            yield (source, vary_column, vary_row, left.column - first[0]*vary_column,
                   left.row - first[1]*vary_row)


@dataclass(frozen=True)
class Program:
    reader: tuple
    shape: tuple
    before: object
    after: object

    def apply(self, event):
        source, vary_column, vary_row, base_column, base_row = self.reader
        if source is not None:
            if source not in event.anchors:
                return None
            horizontal, vertical = event.anchors[source]
            base_column += horizontal * vary_column
            base_row += vertical * vary_row
        indices = []
        width, height, cells = event.width, event.height, event.old
        for rank, (horizontal, vertical) in enumerate(self.shape):
            column, row = base_column+horizontal, base_row+vertical
            if not (0 <= column < width and 0 <= row < height):
                return None
            index = row * width + column
            indices.append(index)
            token = self.before[rank]
            if cells[index] != (token if token >= 0 else cells[indices[-token-1]]):
                return None
        if isinstance(self.after, bytes):
            return tuple(zip(indices, self.after))
        writes = []
        for index, token in zip(indices, self.after):
            value = (token if token >= 0 else event.clicked if token == -len(indices)-1
                     else cells[indices[-token-1]])
            if value is None or value == cells[index]:
                return None
            writes.append((index, value))
        return tuple(writes)



@dataclass(frozen=True)
class CoordinateProgram:
    """The same address expression can feed any subset of member coordinates."""
    dependencies: tuple
    coordinates: tuple
    before: bytes
    after: bytes

    def apply(self, event):
        inputs = []
        for axis, alternatives in self.dependencies:
            if not all(source in event.anchors for source, _ in alternatives):
                return None
            answers = {event.anchors[source][axis]+offset for source, offset in alternatives}
            if len(answers) != 1:
                return None
            inputs.append(next(iter(answers)))
        writes = []
        previous = -1
        for rank, (column, row) in enumerate(self.coordinates):
            horizontal = column[1] if column[0] is None else inputs[column[0]]+column[1]
            vertical = row[1] if row[0] is None else inputs[row[0]]+row[1]
            if not (0 <= horizontal < event.width and 0 <= vertical < event.height):
                return None
            address = vertical*event.width + horizontal
            if address <= previous or event.old[address] != self.before[rank]:
                return None
            writes.append((address,self.after[rank]))
            previous = address
        return tuple(writes)


def parameterize_coordinates(left, right):
    """One independent difference per edge. Literal coordinates cost no parameter."""
    common = left.event.anchors.keys() & right.event.anchors.keys()
    available = defaultdict(list)
    for source in sorted(common):
        for axis in range(2):
            first = left.event.anchors[source][axis]
            delta = right.event.anchors[source][axis]-first
            if delta:
                available[axis,delta].append((source,first))
    bindings = {}
    dependencies, coordinates = [], []
    for first, second in zip(left.shape, right.shape, strict=True):
        terms = []
        for axis, (base, later) in enumerate(zip((left.column,left.row), (right.column,right.row))):
            value = first[axis]+base
            delta = second[axis]+later-value
            if delta == 0:
                terms.append((None,value))
                continue
            key = axis, delta
            if key not in available:
                return None
            if key not in bindings:
                bindings[key] = (len(dependencies),value)
                dependencies.append((axis, tuple((source,value-read)
                                    for source,read in available[key])))
            slot, original = bindings[key]
            terms.append((slot,value-original))
        coordinates.append(tuple(terms))
    return CoordinateProgram(tuple(dependencies),tuple(coordinates),left.before,left.after)


def masks(frame, width):
    # A padded bitset permits exact integer shifts without wrapping across rows.
    result = defaultdict(int)
    for address, color in enumerate(frame):
        row, column = divmod(address,width)
        result[color] |= 1 << (row*2*width+column)
    return dict(result)


def offset_read(bits, dx, dy, width):
    amount = dx + 2*width*dy
    return bits >> amount if amount >= 0 else bits << -amount


def positions(mask, width):
    while mask:
        low = mask & -mask
        row, column = divmod(low.bit_length()-1,2*width)
        yield row*width+column
        mask ^= low


@dataclass(frozen=True)
class SetProgram:
    # A natural join at an inferred relative address, evaluated on all input members.
    old: int
    output: int
    source: object
    dx: int
    dy: int

    def select(self,event):
        mask = event.masks.get(self.old,0)
        if self.source is not None:
            mask &= offset_read(event.masks.get(self.source,0),self.dx,self.dy,event.width)
        return mask

    def apply(self,event):
        chosen = self.select(event)
        if not chosen:
            return None
        return tuple((address,self.output) for address in positions(chosen,event.width))


@dataclass(frozen=True)
class AbstractRelation:
    # One input role is variable. The output is literal, or bound to the variable read.
    old: object
    output: object
    source: object
    dx: int
    dy: int

    def apply(self,event):
        width = event.width
        dx,dy = self.dx,self.dy
        roles = event.masks
        if self.source is None:  # variable displaced foreground role
            selected = roles.get(self.old,0)
            source_set = 0
            for pigment, mask in roles.items():
                if pigment != self.old:
                    source_set |= mask
            selected &= offset_read(source_set,dx,dy,width)
        else:  # variable destination pre-value, fixed source
            selected = offset_read(roles.get(self.source,0),dx,dy,width)
            allowed = 0
            for pigment, mask in roles.items():
                if pigment != self.output:
                    allowed |= mask
            selected &= allowed
        if not selected:
            return None
        return tuple((index,event.old[index+dy*width+dx] if self.output is None else self.output)
                     for index in positions(selected,width))


def lift(left,right):
    # One varying input slot. A simultaneous change in the result is legal only
    # when reconstructed from the same observed input slot.
    if left.old == right.old and left.source != right.source:
        if left.output == left.source and right.output == right.source:
            return AbstractRelation(left.old,None,None,left.dx,left.dy)
        if left.output == right.output:
            return AbstractRelation(left.old,left.output,None,left.dx,left.dy)
    if left.source == right.source and left.old != right.old and left.output == right.output:
        return AbstractRelation(None,left.output,left.source,left.dx,left.dy)
    return None


def infer_sets(event):
    # Start with one concrete write per address. Try removing the address constraint
    # entirely or replacing it by equality to a read at a derived offset.
    joint = defaultdict(list)
    for address in event.changed:
        joint[event.old[address],event.new[address]].append(address)
    made = {}
    # Location differences originate in actual relations; there is no fixed list of strides.
    centers = defaultdict(set)
    for color, point in event.anchors.items():
        if color >= 0:
            centers[color].add(point)
    for part in event.parts:
        if part.before.count(part.before[0]) == len(part.before):
            centers[part.before[0]].add((part.column,part.row))
    width = event.width
    for (old, output), indices in joint.items():
        goal = sum(1 << ((point//width)*2*width + point%width) for point in indices)
        if goal == event.masks[old]:
            made[SetProgram(old,output,None,0,0)] = len(indices)
            continue
        middle_column = sum(point%width for point in indices)//len(indices)
        middle_row = sum(point//width for point in indices)//len(indices)
        for pigment, points in centers.items():
            for column, row in sorted(points):
                dx, dy = column-middle_column, row-middle_row
                if dx==dy==0:
                    continue
                program = SetProgram(old,output,pigment,dx,dy)
                if program.select(event) == goal:
                    made[program] = len(indices)
    return made


def kind_of(program):
    if isinstance(program,CoordinateProgram):
        return "coordinate_terms"
    if isinstance(program,AbstractRelation):
        return "lifted"
    if isinstance(program,SetProgram):
        return "set_join" if program.source is not None else "set_project"
    return reader_name(program.reader[0])


def fits(event, writes):
    return all(event.new[index] == value for index, value in writes)


def guard_allows(guard, event):
    return all(event.features[index] == value for index, value in guard)


def readings(features):
    return tuple(enumerate(features))


def resolve(proposals):
    # Unopposed writes are local hypotheses. Omitted addresses are held only for full-difference scoring.
    writes, conflict = {}, set()
    for subset in proposals:
        for index, value in subset:
            if index in writes and writes[index] != value:
                conflict.add(index)
            else:
                writes[index] = value
    for index in conflict:
        del writes[index]
    return writes, conflict


class Concept:
    """Shared program with multiple incomparable, removable guard conditions."""
    def __init__(self, program, archive):
        self.program = program
        self.failures = []
        self.positive = []
        self.rules = {}
        self.tried = set()
        self.concrete = set()
        self.origins = {}
        self.latest_failure = None
        for event in archive:
            writes = program.apply(event)
            if writes is not None:
                (self.positive if fits(event, writes) else self.failures).append(event)

    def revise(self, event, writes, metrics):
        if fits(event, writes):
            self.positive.append(event)
            return
        self.failures.append(event)
        self.concrete.discard(event.features)
        retired = [guard for guard in self.rules if guard_allows(guard,event)]
        if not retired:
            return
        self.latest_failure = event.number
        for guard in retired:
            metrics["guard_retired"] += 1
            del self.rules[guard]
        # A discredited coarsening can expose a still usable stricter child.
        # Reopen past pairs only after settling the old forecast. The new negative stays visible.
        self.tried.clear()
        for left,right in sorted(self.origins.values(), key=lambda pair:
                (sum(first!=second for first,second in zip(pair[0].features,pair[1].features)),
                 pair[1].number,pair[0].number)):
            before = metrics["admitted"]
            self.generalize(left,right,metrics)
            metrics["readmitted"] += metrics["admitted"] - before

    def generalize(self, left, right, metrics):
        left_keys, right_keys = readings(left.features), readings(right.features)
        shared = tuple(field for field in left_keys if field in right_keys)
        self.origins.setdefault(shared,(left,right))
        if len(shared)==len(left_keys) and not any(prior.features==left.features for prior in self.failures):
            self.concrete.add(left.features)
        if shared in self.tried:
            return
        self.tried.add(shared)
        if any(all(condition in shared for condition in guard) for guard in self.rules):
            return
        # Keep all negative cases, even holds. No condition may be removed if a false write enters.
        removed = tuple(index for index, value in left_keys if (index, value) not in shared)
        current = left_keys
        for index in removed:
            current = tuple(field for field in current if field[0] != index)
            metrics["paired_guard_steps"] += 1
            if any(guard_allows(current,prior) for prior in self.failures):
                metrics["pair_blocked"] += 1
                return
        require(current == shared, "wrong common guard")
        if not removed and any(guard_allows(shared,prior) for prior in self.failures):
            metrics["pair_blocked"] += 1
            return
        # Continue through the partial order. A common read can go when history actually
        # contains another admissible value, or when it is auxiliary to the command.
        frontier, visited = [(shared, removed)], {shared}
        for guard, path in frontier:
            minimal = True
            for offset, (index, value) in enumerate(guard):
                weaker = guard[:offset] + guard[offset+1:]
                if weaker in visited:
                    minimal = False
                    continue
                if any(guard_allows(weaker, prior) for prior in self.failures):
                    metrics["necessary_guard"] += 1
                    continue
                if index < 3 and not any(prior.features[index] != value and guard_allows(weaker, prior)
                                         for prior in self.positive):
                    continue
                metrics["further_guard_steps"] += 1
                minimal = False
                visited.add(weaker)
                frontier.append((weaker, path+(index,)))
            if minimal and not any(all(term in guard for term in other) for other in self.rules):
                for other in list(self.rules):
                    if all(term in other for term in guard):
                        del self.rules[other]
                self.rules[guard] = (left.number, right.number, path)
                metrics["admitted"] += 1


def reader_name(source):
    return "absolute" if source is None else "click" if source == -1 else "pre_value_mean"


def describe(program, guard, origin):
    if isinstance(program,CoordinateProgram):
        first,second,path = origin
        return dict(pair=[first,second], guard={FIELDS[index]:value for index,value in guard},
                    stepwise_removed=[FIELDS[index] for index in path], members=len(program.before),
                    dependencies=[dict(axis=COLUMNS[axis], readers=readers)
                                  for axis,readers in program.dependencies],
                    examples=list(zip(program.coordinates,program.before,program.after))[:4])
    if isinstance(program, (SetProgram,AbstractRelation)):
        first,second,path = origin
        return dict(pair=[first,second], guard={FIELDS[index]: value for index,value in guard},
                    stepwise_removed=[FIELDS[index] for index in path], kind=kind_of(program),
                    input=program.old, output=program.output, source_value=program.source,
                    offset=[program.dx,program.dy])
    source, horizontal, vertical, column, row = program.reader
    first, second, path = origin
    return dict(pair=[first,second], guard={FIELDS[index]: value for index,value in guard},
                stepwise_removed=[FIELDS[index] for index in path],
                source=reader_name(source), source_value=source if source is not None and source>=0 else None,
                coordinate_terms=[["relative" if horizontal else "constant", column],
                                  ["relative" if vertical else "constant", row]],
                members=len(program.shape), examples=[list(entry) for entry in
                    list(zip(program.shape,program.before,program.after))[:4]],
                value_parameter=any(value<0 for value in program.after))


def witness(concept, guard, origin, timeline):
    first,second,path = origin
    left,right = timeline[first],timeline[second]
    current = readings(left.features)
    steps = []
    for index in path:
        current = tuple(term for term in current if term[0]!=index)
        steps.append(dict(remove=FIELDS[index],first=left.features[index],second=right.features[index],
                          admitted_sources=sum(guard_allows(current,row) for row in concept.positive),
                          blocked_sources=sum(guard_allows(current,row) for row in concept.failures)))
    require(current==guard and not any(row["blocked_sources"] for row in steps),"unsafe guard")
    necessary = {}
    for index, value in guard:
        weaker = tuple(term for term in guard if term[0]!=index)
        prior = next((row.number for row in concept.failures if guard_allows(weaker,row)),None)
        necessary[FIELDS[index]] = dict(counterexample=prior)
    return dict(steps=steps,retained=necessary,latest_failure=concept.latest_failure,
                source_commands=[left.features[:3],right.features[:3]])


def measure(meter, guess, conflict, event):
    changed = event.changed
    correct = sum(event.new[index] == value and event.old[index] != value for index, value in guess.items())
    meter["actions"] += 1
    meter["actual"] += len(changed)
    meter["writes"] += len(guess)
    meter["correct"] += correct
    meter["conflict_cells"] += len(conflict)
    meter["some"] += int(correct > 0)
    if not changed:
        meter["empty"] += 1
        meter["empty_false"] += int(bool(guess or conflict))
    else:
        meter["nonempty"] += 1
        meter["issued"] += int(bool(guess))
        meter["exact"] += int(not conflict and len(guess) == correct == len(changed))
        meter["clean_partial"] += int(0 < correct == len(guess) < len(changed) and not conflict)
    return correct


class Learner:
    def __init__(self, stats):
        self.history = []
        self.groups = defaultdict(list)
        self.by_values = defaultdict(list)
        self.concepts = {}
        self.stats = stats
        self.sets = defaultdict(list)
        self.parents, self.timeline = {}, {}
        self.raw = {}
        self.seen = set()

    def forecast(self, event):
        assessments, offered, unique = [], [], set()
        event.concrete = []
        for concept in self.concepts.values():
            writes = concept.program.apply(event)
            if writes is None:
                continue
            assessments.append((concept, writes))
            if event.features in concept.concrete and not isinstance(concept.program,AbstractRelation):
                event.concrete.append(writes)
            for guard, source in concept.rules.items():
                if guard_allows(guard, event):
                    offered.append((concept.program, guard, source, writes))
                    unique.add(writes)
                    break
        event.assessments, event.offered = assessments, offered
        event.guess, event.conflict = resolve(unique)
        event.proofs = {program:witness(self.concepts[program],guard,origin,self.timeline)
                        for program,guard,origin,writes in offered}
        material = (event.number,event.features[:3],sorted(event.guess.items()),sorted(event.conflict))
        event.frozen = sha256(json.dumps(material,separators=(",",":")).encode()).hexdigest()
        event.baseline = self.raw.get(event.features[:3], {})
        event.known = (event.features[:3],event.old) in self.seen

    def settle(self, event, new):
        summarize(event, new)
        metrics = self.stats
        for concept, writes in event.assessments:
            concept.revise(event, writes, metrics)
        del event.assessments
        self.seen.add((event.features[:3], event.old))
        self.raw[event.features[:3]] = {index: new[index] for index in event.changed}
        # Compute whole-receipt comparisons for *every* prior member of this continuous segment.
        pairs = {prior.number: pair_distance(prior,event) for prior in self.history}
        metrics["pairs"] += len(pairs)
        for cost, remainder, mask in pairs.values():
            metrics["equal_cardinality" if mask >= 0 else "different_cardinality"] += 1
        # Local alignments are independent of sorting the whole difference. No location is privileged.
        queue = []
        for part in event.parts:
            for prior in self.groups.get(part.shape, ()):
                old = prior.event
                removed = (int(prior.column != part.column) + int(prior.row != part.row)
                           + int(prior.before != part.before) + int(prior.after != part.after)
                           + sum(old.features[k]!=event.features[k] for k in range(3)))
                unmatched = len(event.changed)+len(old.changed)-2*len(part.shape)
                order = (removed, unmatched, *pairs[old.number][:2],old.number)
                queue.append((order, prior, part))
        # Same literal edits, different internal geometry. Try sharing one read per
        # independent column or row difference, without introducing an object class.
        for part in event.parts:
            for prior in self.by_values.get((part.before,part.after), ()):
                if prior.shape == part.shape:
                    continue
                metrics["coordinate_pairs"] += 1
                program = parameterize_coordinates(prior,part)
                if program is None:
                    continue
                old = prior.event
                removed = len(program.dependencies) + sum(old.features[index]!=event.features[index]
                                                         for index in range(3))
                unmatched = len(event.changed)+len(old.changed)-2*len(part.shape)
                order = (removed, unmatched, *pairs[old.number][:2],old.number)
                queue.append((order, prior, program))
                metrics["coordinate_bound"] += 1
        metrics["local_comparisons"] += len(queue)
        self.history.append(event)
        for order, prior, part in sorted(queue,key=itemgetter(0)):
            old = prior.event
            if isinstance(part,CoordinateProgram):
                concept = self.concepts.get(part)
                if concept is None:
                    concept = self.concepts[part] = Concept(part,self.history)
                    for source in (old,event):
                        writes = part.apply(source)
                        require(writes is not None and fits(source,writes), "bad coordinate binding")
                    metrics["coordinate_programs"] += 1
                concept.generalize(old,event,metrics)
                continue
            ready = None
            for reader in addresses(prior, part):
                if ready is None:
                    ready = color_terms(prior,part)
                    if ready is None:
                        metrics["unbound_output"] += 1
                        break
                program = Program(reader, part.shape, *ready)
                concept = self.concepts.get(program)
                if concept is None:
                    concept = self.concepts[program] = Concept(program, self.history)
                    for example in (old,event):
                        proposal = program.apply(example)
                        require(proposal is not None and fits(example,proposal), "invalid substitution")
                    metrics["programs"] += 1
                concept.generalize(old, event, metrics)
        self.timeline[event.number]=event
        fresh=[]
        for program, size in infer_sets(event).items():
            candidates = self.sets[program]
            for prior_size, old in sorted(candidates,key=lambda pair:
                    (sum(pair[1].features[index]!=event.features[index] for index in range(3)),
                     abs(pair[0]-size), pairs[pair[1].number][:2],pair[1].number)):
                metrics["set_pairs"] += 1
                metrics["unequal_set_pairs"] += int(prior_size!=size)
                concept=self.concepts.get(program)
                if concept is None:
                    concept=self.concepts[program]=Concept(program, self.history)
                    metrics["set_programs"] += 1
                concept.generalize(old, event, metrics)
            candidates.append((size,event))
            if len(candidates)>1:
                fresh.append(program)
        # Anti-unify the already admitted relation programs, without using game identifiers.
        self.parents = {parent: evidence for parent,evidence in self.parents.items()
                        if self.concepts[parent].rules}
        for program in fresh:
            if program.source is None or program in self.parents:
                continue
            base = self.concepts[program]
            if not base.rules:
                continue
            other = next(iter(base.rules.values()))[1]
            right = self.timeline[other]
            for parent, reference in self.parents.items():
                if (parent.dx,parent.dy)!=(program.dx,program.dy) or reference == other:
                    continue
                left = self.timeline[reference]
                candidate = lift(parent,program)
                if candidate is None:
                    continue
                metrics["lift_pairs"] += 1
                concept = self.concepts.get(candidate)
                if concept is None:
                    concept = self.concepts[candidate] = Concept(candidate,self.history)
                    metrics["lift_programs"] += 1
                if all(any(saved.number==source.number for saved in concept.positive)
                       for source in (left,right)):
                    concept.generalize(left,right,metrics)
            self.parents[program] = other

        for part in event.parts:
            self.groups[part.shape].append(part)
            self.by_values[part.before,part.after].append(part)
        return min(pairs.items(), key=lambda item:item[1][:2]) if pairs else None

def run_game(path,through=None,before_return=None,after_return=None):
    counts, science, discovery = Counter(), defaultdict(Counter), Counter()
    examples, record = {}, []
    previous = None
    learner = Learner(discovery)
    for item in episodes(path):
        if item[0] == "prepare":
            _, number, reset, old, width, height, action = item
            if through is not None and number>through:
                break
            if reset:
                learner, previous = Learner(discovery), None
            event = Input(number,old,width,height,action,previous)
            if 1 <= action[0] <= 6:
                learner.forecast(event)
                if before_return is not None:
                    before_return(event)
            continue
        _, reason, new = item
        counts[reason] += 1
        counts["action_" + str(action[0])] += 1
        if reason != "ordinary":
            learner, previous = Learner(discovery), None
            continue
        nearest = learner.settle(event,new)
        previous = action[0]
        truth = dict((index,new[index]) for index in event.changed)
        baseline = {index:value for index,value in event.baseline.items() if old[index]!=value}
        correct = measure(science["all"],event.guess,event.conflict,event)
        measure(science["last_same_command"],baseline,(),event)
        measure(science["command_"+str(action[0])],event.guess,event.conflict,event)
        measure(science["seen" if event.known else "unseen"],event.guess,event.conflict,event)
        measure(science["guards_intact"],*resolve(event.concrete),event)
        for tag, mode in (("fixed_size",0),("set_size",1),("literal_only",2),("nonliteral",3),
                          ("before_lifting",4),("lifted",5),("without_coordinates",6)):
            subset_answers = [writes for program, guard, origin, writes in event.offered
                              if (isinstance(program,Program),isinstance(program,SetProgram),
                                  kind_of(program)=="absolute",kind_of(program)!="absolute",
                                  not isinstance(program,AbstractRelation),isinstance(program,AbstractRelation),
                                   not isinstance(program,CoordinateProgram))[mode]]
            guess, conflicts = resolve(subset_answers)
            measure(science[tag],guess,conflicts,event)
        if after_return is not None:
            after_return(event)
        passed = bool(truth) and event.guess == truth and not event.conflict
        effects = Counter()
        winners = set()
        for program, guard, origin, writes in event.offered:
            kind = kind_of(program)
            hit = all(truth.get(index) == value for index,value in writes)
            effects[kind+"_tried"] += 1
            if hit:
                effects[kind+"_confirmed"] += 1
                winners.add(kind)
            if hit and isinstance(program,Program) and any(value<0 for value in program.after):
                winners.add("variable_value")
            if isinstance(program,SetProgram) and hit:
                recorded = [len(program.apply(old)) for old in learner.history if old.number in origin[:2]]
                if len(set(recorded+[len(writes)])) > 1:
                    winners.add("different_size")
                    if "variable_count_example" not in examples:
                        examples["variable_count_example"]=dict(step=number,counts=recorded+[len(writes)],
                                      **describe(program,guard,origin))
            label = kind+("_hit" if hit else "_miss")
            if label not in examples or (passed and not examples[label]["full_exact"]):
                examples[label] = dict(step=number, command=list(action), full_exact=passed,
                                       predicted=len(event.guess), correct=correct, changed=len(event.changed),
                                       proof=event.proofs[program], proposed_cells=len(writes),
                                       **describe(program,guard,origin))
        for kind in winners:
            discovery["actions_with_" + kind + "_witness"] += 1
        if nearest is not None:
            prior, (cost,remainder,mask) = nearest
            if "nearest" not in examples and mask>=0 and len(truth) and cost:
                prior_event = next(h for h in learner.history if h.number==prior)
                examples["nearest"] = dict(pair=[prior,number],cost=cost,
                         drops=minimal_masks(prior_event,event))
        record.append([number,len(truth),len(event.guess),correct,len(event.conflict),
                       int(passed),int(event.known),nearest[0] if nearest else None,dict(effects),event.frozen])
        del event.offered, event.baseline, event.conflict, event.guess, event.concrete, event.proofs
    return dict(game=path.stem[7:], sha256=sha256(path.read_bytes()).hexdigest(), coverage=counts,
                scores=dict(science), discovery=discovery, examples=examples, actions=record)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("source",type=Path)
    parser.add_argument("destination",type=Path)
    options=parser.parse_args()
    options.destination.mkdir(exist_ok=True,parents=True)
    paths=[options.source] if options.source.is_file() else sorted(options.source.glob("replay-*.js"))
    require(paths,"no replay files")
    for path in paths:
        result=run_game(path)
        (options.destination/(result["game"]+".json")).write_text(json.dumps(result,sort_keys=True)+"\n")
        print(result["game"],dict(result["scores"]["all"]),flush=True)


if __name__ == "__main__":
    main()
