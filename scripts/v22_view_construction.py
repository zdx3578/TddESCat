"""Finite relation view construction. Only public preimages, commands and receipts.

Positions are the keys of a partial function. Values are opaque, hashable atoms.
A sparse function is encoded by disjoint bit sets of positions, one per value.
Absence (None) is separate from every value, including a tuple containing None.
The selector is induced from equality classes and counterexamples to recovery.
It has no distinguished domain labels, movements or transition schema.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import combinations, product
from math import prod

from scripts import v22_relational_learner as learner


def subsets(width):
    for size in range(width + 1):
        yield from combinations(range(width), size)


def project(row, fields):
    return tuple(row[index] for index in fields)


def encode_values(values):
    fibres = defaultdict(int)
    for index, value in enumerate(values):
        if value is not None:
            fibres[value] |= 1 << index
    return dict(fibres)


def positions(mask):
    while mask:
        bit = mask & -mask
        yield bit.bit_length() - 1
        mask ^= bit


def complete(table, universe):
    """Partition of a declared universe. Do not conflate a missing value with 0."""
    remaining = universe
    result = []
    for value, mask in table.items():
        if value is None or mask <= 0 or mask & ~remaining:
            raise ValueError("overlapping, empty or out-of-domain fibre")
        result.append((value, mask))
        remaining ^= mask
    if remaining:
        result.append((None, remaining))
    return result


def align(tables, universe):
    """Joint fibres on a common key, with missing rows made explicit."""
    partial = [((), universe)]
    for table in tables:
        partition = complete(table, universe)
        partial = [(prefix + (value,), mask & part)
                   for prefix, mask in partial for value, part in partition if mask & part]
    return partial


@dataclass(frozen=True)
class Selector:
    pair: tuple = ()
    positive: bool = True

    def accepts(self, row):
        return not self.pair or (row[self.pair[0]] == row[self.pair[1]]) == self.positive


def signature(row, tests):
    return tuple(row[left] == row[right] for left, right in tests)


@dataclass(frozen=True)
class Projection:
    """Evaluate only distinctions proved necessary for the chosen projection program."""
    tests: tuple
    choices: tuple

    def index(self, row):
        context = signature(row, self.tests)
        return next((index for key, index in self.choices if key == context), None)


def equality_shape(row):
    """Canonical name per value in order of first occurrence, no designated fields."""
    names = {}
    return tuple(names.setdefault(value, len(names)) for value in row)


@dataclass(frozen=True)
class Decisions:
    shapes: tuple
    comparisons: bool

    def key(self, row):
        return equality_shape(row) if self.comparisons else ()

    def accepts(self, row):
        return self.key(row) in self.shapes


@dataclass(frozen=True)
class Refinement:
    rule: Decisions
    payload: tuple
    collision: tuple
    alternatives: tuple


def extend(rule, choices):
    return tuple(Decisions(tuple(sorted((*rule.shapes, shape))), rule.comparisons)
                 for shape in sorted(set(choices).difference(rule.shapes)))


@lru_cache(maxsize=None)
def derive_views(arity=1, comparisons=True):
    """Start by recording nothing. Split a lost distinction, then test again.

    All children add one equality class. An omitted pair with different targets
    forces at least one implicated class to be retained. For a pair already
    present, extension cannot repair an identical payload. At collision-free
    nodes keep searching strict refinements, even if the available decoder
    language is insufficient here. This enumerates every admissible rule.
    """
    if arity < 1:
        raise ValueError("at least one known column is required")
    empty = Decisions((), comparisons)
    shapes = {empty.key(row) for row in product(range(arity + 1), repeat=arity + 1)}
    valid, failures, outside = [], [], []
    for fields in subsets(arity + 1):
        pending, visited = [empty], set()
        while pending:
            rule = pending.pop()
            if rule in visited:
                continue
            visited.add(rule)
            pairs = tuple(factor_rows(arity, rule, fields))
            observations, targets = zip(*pairs)
            conflict = learner.collision(observations, targets)
            if conflict is not None:
                rows = tuple(pairs[index] for index in conflict)
                choices = (rule.key(known + (value,))
                           for (known, written, _), value in rows if not written)
                children = extend(rule, choices)
                failures.append(Refinement(rule, fields, rows, children))
            else:
                present = inverse_program(pairs, True, comparisons)
                missing = inverse_program(pairs, False, comparisons)
                if present is not None and (missing is not None or all(key[1] for key in observations)):
                    valid.append(View(arity, rule, fields, present, missing))
                else:
                    outside.append((rule, fields))
                children = extend(rule, shapes)
            pending.extend(children)
    return tuple(valid), tuple(failures), tuple(outside)


@dataclass(frozen=True)
class View:
    arity: int
    test: Decisions
    payload: tuple
    present: Projection
    missing: Projection | None

    def encode(self, known, target, universe):
        if len(known) != self.arity:
            raise ValueError("unbound reference columns")
        result = defaultdict(int)
        for row, mask in align((*known, target), universe):
            if self.test.accepts(row):
                result[project(row, self.payload)] |= mask
        return dict(result)

    def decode(self, known, encoded, universe):
        """Partial inverse. Reject any forecast outside the image of the encoder."""
        if len(known) != self.arity:
            raise ValueError("unbound reference columns")
        result = defaultdict(int)
        for row, mask in align((*known, encoded), universe):
            prefix, token = row[:-1], row[-1]
            if token is None:
                if self.missing is None:
                    return None
                known_values = prefix
                program = self.missing
            else:
                if type(token) is not tuple or len(token) != len(self.payload):
                    return None
                known_values = prefix + token
                program = self.present
            index = program.index(known_values)
            if index is None:
                return None
            value = known_values[index]
            if value is not None:
                result[value] |= mask
        result = dict(result)
        return result if self.encode(known, result, universe) == encoded else None


def factor_rows(arity, test, payload):
    """Include two alternative targets for any one known tuple, also when both are fresh."""
    for row in product(range(arity + 2), repeat=arity + 1):
        selected = test.accepts(row)
        supplied = project(row, payload) if selected else ()
        yield (row[:-1], selected, supplied), row[-1]


def inverse_program(pairs, selected, comparisons):
    """Synthesize a context and its projected source on the observable columns only.

    Within each class the target may coincide with several input columns.
    Intersect all such choices before splitting. An empty intersection is
    a conflict about the source column, not a collision of target values.
    """
    cases = {}
    for (known, present, supplied), target in pairs:
        if present != selected:
            continue
        row = known + supplied
        allowed = frozenset(index for index, value in enumerate(row) if value == target)
        if not allowed:
            return None
        shape = equality_shape(row)
        cases[shape] = cases.get(shape, allowed) & allowed
        if not cases[shape]:
            return None
    if not cases:
        return None
    width = len(next(iter(cases)))
    questions = tuple(combinations(range(width), 2)) if comparisons else ()
    for fields in subsets(len(questions)):
        tests = project(questions, fields)
        choices = {}
        for shape, allowed in cases.items():
            context = signature(shape, tests)
            choices[context] = choices.get(context, allowed) & allowed
            if not choices[context]:
                break
        else:
            return Projection(tests, tuple((key, min(options)) for key, options in choices.items()))
    return None


def propose_views(known, target, universe, comparisons=True):
    """Retain all minimal supports on this witness, not a preselected field set."""
    plans, _, _ = derive_views(len(known), comparisons)
    options = []
    for plan in plans:
        encoded = plan.encode(known, target, universe)
        if plan.decode(known, encoded, universe) != target:
            raise AssertionError("invalid inverse on a witnessed input")
        options.append((plan, encoded, sum(encoded.values())))
    for plan, encoded, support in options:
        if not any(other != support and (other & support) == other for _, _, other in options):
            yield plan, encoded


@dataclass(frozen=True)
class RowOperation:
    """A row can emit zero, one or several projected payloads, guarded by equalities.

    Numerical placement is delegated to the learner. Any undefined position
    rejects the branch. A successful placement covers all source rows.
    """
    width: int
    clauses: tuple
    packed: bool = True
    merge: bool = False

    def __post_init__(self):
        if self.width < 1 or (not self.packed and self.width != 1):
            raise ValueError("invalid payload width")
        for guard, fields in self.clauses:
            if len(fields) != self.width or any(
                position not in range(self.width) for position in guard.pair + fields
            ):
                raise ValueError("ill-typed emission")

    def columns(self, tag):
        values = tag if self.packed else (tag,)
        if len(values) != self.width:
            raise ValueError("inconsistent row type")
        return values

    def emit(self, values):
        for guard, fields in self.clauses:
            if guard.accepts(values):
                yield project(values, fields)

    @lru_cache(maxsize=None)
    def invariants(self):
        """Sufficient conditions for unchanged projected multisets on every success.

        Every equality type of width fields is realized over width names.
        On a single symbolic occurrence, compare the projected output bag
        with its input. Disjoint union extends this equation to all rows.
        Quotienting collisions would invalidate that last step.
        """
        if self.merge:
            return ()
        candidates = list(subsets(self.width))
        for values in product(range(self.width), repeat=self.width):
            outputs = tuple(self.emit(values))
            candidates = [fields for fields in candidates
                          if tuple(project(row, fields) for row in outputs)
                          == (project(values, fields),)]
        return tuple(candidates)


def transport(view):
    width = len(view.payload) if view is not None else 1
    return RowOperation(width, ((Selector(), tuple(range(width))),), packed=view is not None)


@dataclass(frozen=True)
class Obstruction:
    source: int
    target: int
    fields: tuple
    tag: tuple
    source_count: int
    target_count: int


def obstruction(before, after, source, target, operation):
    """Only a proved requirement can exclude a whole implementation family."""
    def count(table, fields):
        totals = Counter()
        for tag, mask in table.items():
            totals[project(operation.columns(tag), fields)] += mask.bit_count()
        return totals

    for fields in operation.invariants():
        left, right = count(before, fields), count(after, fields)
        for tag in dict.fromkeys((*left, *right)):
            if left[tag] != right[tag]:
                return Obstruction(source, target, fields, tag, left[tag], right[tag])
    return None


class Binding:
    """Coordinates are opaque keys for alignment and numerical inputs for synthesis."""
    def __init__(self, shape):
        self.shape = tuple(shape)
        if not self.shape or any(type(size) is not int or size < 1 for size in self.shape):
            raise ValueError("invalid shape")
        self.keys = tuple(product(*(range(size) for size in self.shape)))
        self.indices = {point: index for index, point in enumerate(self.keys)}
        self.universe = (1 << prod(self.shape)) - 1

    def points(self, mask):
        return tuple(self.keys[index] for index in positions(mask))

    def assemble(self, assignment, operation):
        result = defaultdict(int)
        occupied = 0
        for tag, points in assignment.items():
            for output in operation.emit(operation.columns(tag)):
                role = output if operation.packed else output[0]
                for point in points:
                    if point not in self.indices:
                        return None
                    bit = 1 << self.indices[point]
                    if occupied & bit and not (operation.merge and result[role] & bit):
                        return None
                    occupied |= bit
                    result[role] |= bit
        return dict(result)


def transfer(examples, binding, operation):
    """Run one checked call per fibre. A successful output has a full transport."""
    if len(examples) < 2:
        return None, "no_pair"
    latest = examples[-1][1]
    assigned = {}
    for tag in latest:
        training = {}
        masks = [table[tag] for _, table in examples]
        # A repeated pair constrains the same function. Keep all source IDs in the run.
        for left, right in dict.fromkeys(zip(masks, masks[1:])):
            for source, target in zip(binding.points(left), binding.points(right), strict=True):
                if training.setdefault(source, target) != target:
                    return None, "rank_conflict"
        previous = binding.points(masks[-1])
        columns = tuple(zip(*training))
        programs = tuple(learner.synthesize(columns, targets, Counter())
                         for targets in zip(*training.values()))
        if not all(programs):
            return None, "unsolved"
        results, undefined = learner.interpret(programs, previous, binding.shape, False, Counter())
        if undefined or len(results) != 1:
            return None, "undetermined"
        assigned[tag] = next(iter(results))
    result = binding.assemble(assigned, operation)
    if result is None:
        return None, "overlap"
    if obstruction(latest, result, examples[-1][0], -1, operation) is not None:
        raise AssertionError("row operator violated its correspondence contract")
    return result, "defined"


def contexts(command):
    for fields in subsets(len(command)):
        yield fields, project(command, fields)


@dataclass(frozen=True)
class Proposal:
    path: tuple
    causes: tuple
    contexts: tuple
    sources: tuple
    predicted: dict

    def source_frames(self, anchor):
        """Raw frames required for these terms, guards and inverse applications.

        This is not a claim of statistical independence. Selection of a suffix
        and first activation also depend on the earlier search history.
        """
        frames = set()

        def include(end, depth):
            if end < depth or end > anchor:
                raise ValueError("invalid lineage")
            frames.update(range(end - depth, end + 1))

        if len(self.path) != len(self.causes):
            raise ValueError("missing construction witness")
        for depth, cause in enumerate(self.causes):
            include(cause.source, depth)
            include(cause.target, depth)
            include(anchor, depth)
        for event in self.sources:
            include(event, len(self.path))
        return tuple(sorted(frames))


def agreement(proposals):
    predictions = [item.predicted for item in proposals]
    if not predictions or any(first != predictions[0] for first in predictions[1:]):
        return None
    return predictions[0]


@dataclass
class Node:
    latest: dict
    event: int
    view: View | None = None
    cause: Obstruction | None = None
    children: list = field(default_factory=list)
    histories: dict = field(default_factory=dict)
    depth: int = 0

    def add(self, command):
        operation = transport(self.view)
        for group in contexts(command):
            run = self.histories.setdefault(group, [])
            if run and obstruction(run[-1][1], self.latest, run[-1][0], self.event, operation) is not None:
                run.clear()
            run.append((self.event, self.latest))

    def observe(self, table, command, event, engine):
        conflict = obstruction(self.latest, table, self.event, event, transport(self.view))
        if conflict is not None:
            engine.failures[self.depth] += 1
        if self.children:
            for child in self.children:
                value = child.view.encode((self.latest,), table, engine.binding.universe)
                child.observe(value, command, event, engine)
        elif conflict is not None and self.depth < engine.order:
            for plan, initial in propose_views((self.latest,), table, engine.binding.universe,
                                               engine.comparisons):
                child = Node(initial, event, plan, conflict)
                child.depth = self.depth + 1
                child.add(command)
                self.children.append(child)
        self.latest = table
        self.event = event
        if self.view is not None:
            self.add(command)

    def forecast(self, command, binding, ancestors, statistics):
        if self.view is not None:
            # Share work only for the same derivation and identical occurrence sequence.
            runs = {}
            for group in contexts(command):
                run = self.histories.get(group)
                if run:
                    sources = tuple(event for event, _ in run)
                    runs.setdefault(sources, (run, []))[1].append(group)
            for sources, (run, groups) in runs.items():
                result, status = transfer(run, binding, transport(self.view))
                statistics[status] += 1
                if result is None:
                    continue
                chain = ancestors + (self,)
                for parent, child in reversed(tuple(zip(chain, chain[1:]))):
                    result = child.view.decode((parent.latest,), result, binding.universe)
                    if result is None:
                        break
                if result is None or sum(result.values()) != binding.universe:
                    statistics["outside_image"] += 1
                    continue
                yield Proposal(tuple(node.view for node in chain[1:]),
                               tuple(node.cause for node in chain[1:]), tuple(groups), sources, result)
        for child in self.children:
            yield from child.forecast(command, binding, ancestors + (self,), statistics)


class Discovery:
    """One segment. Freeze before receiving the endpoint. No action authority."""
    def __init__(self, shape, initial, *, order, comparisons=True):
        if type(order) is not int or order < 0:
            raise ValueError("invalid observation order")
        self.order = order
        self.comparisons = comparisons
        self.binding = Binding(shape)
        self.root = Node(self.table(initial), 0)
        self.pending = None
        self.failures = Counter()
        self.statistics = Counter()
        self.closed = False

    def table(self, image):
        if len(image) != len(self.binding.keys) or any(value is None for value in image):
            raise ValueError("incomplete public input")
        return encode_values(image)

    def ask(self, command):
        if self.closed or self.pending is not None:
            raise ValueError("a live segment and one request at a time are required")
        command = tuple(command)
        proposals = tuple(self.root.forecast(command, self.binding, (), self.statistics))
        self.pending = command
        return proposals

    def pay(self, command, endpoint):
        if self.pending is None or self.pending != tuple(command):
            raise ValueError("unissued or different command")
        if endpoint is None:
            self.closed = True
        else:
            self.root.observe(self.table(endpoint), self.pending, self.root.event + 1, self)
        self.pending = None
