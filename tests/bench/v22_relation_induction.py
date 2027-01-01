"""Typed relation induction on observed vector pairs. No action or game vocabulary.

The only proposed laws are terms in two input ports, addition, subtraction,
and empirical agreement of pairwise differences. No screen size is available.
"""
from dataclasses import dataclass
from functools import lru_cache


def add(left, right):
    return tuple(a + b for a, b in zip(left, right, strict=True))


def subtract(left, right):
    return tuple(a - b for a, b in zip(left, right, strict=True))


def read(term, source, result):
    if term == "result":
        return result
    if term == "result-source":
        return subtract(result, source)
    if term == "result+source":
        return add(result, source)
    raise ValueError(term)


def solve(term, source, value):
    if term == "result":
        return value
    if term == "result-source":
        return add(value, source)
    if term == "result+source":
        return subtract(value, source)
    raise ValueError(term)


# All nonconstant-in-result vector terms with one use of each port,
# up to overall sign. No literal positions, preferred axis or labels.
TERMS = ("result", "result-source", "result+source")


@dataclass(frozen=True)
class Program:
    equation: str
    values: tuple
    comparison: str
    total: tuple
    size: int

    def candidates(self, source):
        return tuple(solve(self.equation, source, item) for item in self.values)

    def costs(self, source):
        # Minimizing total squared pairwise discrepancy is equivalent to
        # minimizing squared distance to the unscaled sum. Exact integers.
        return tuple(sum((self.size * value - ref) ** 2
                         for value, ref in zip(read(self.comparison, source, candidate),
                                               self.total, strict=True))
                     for candidate in self.candidates(source))

    def execute(self, source):
        if len(self.values) == 1:
            return solve(self.equation, source, self.values[0])
        costs = self.costs(source)
        least = min(costs)
        if costs.count(least) != 1:
            return None
        return self.candidates(source)[costs.index(least)]


@dataclass(frozen=True)
class Decision:
    status: str
    prediction: tuple | None
    programs: tuple

    def apply(self, source):
        return agree(self.programs, source)[1]


def agree(programs, source):
    answers = {program.execute(source) for program in programs}
    if not answers:
        return "no_separator", None
    if None in answers:
        return "tied_comparison", None
    if len(answers) > 1:
        return "different_extensions", None
    return "defined", answers.pop()


@lru_cache(maxsize=None)
def derive(examples):
    """Use only distinct prior edges. Ambiguous observed functions are rejected."""
    if not examples:
        return "no_evidence", ()
    if len(dict(examples)) != len(examples):
        return "conflicting_inputs", ()
    columns = {term: tuple(read(term, *row) for row in examples) for term in TERMS}
    groups = {term: tuple(sorted(set(column))) for term, column in columns.items()}
    # Search the smallest observed quotient before adding a comparison.
    # The comparison is fitted to separate true results from counterproposals
    # on EVERY historical source, including cases in which nothing changed.
    best = min(map(len, groups.values()))
    accepted = []
    for term, image in groups.items():
        if len(image) != best:
            continue
        if best == 1:
            accepted.append(Program(term, image, "", (), len(examples)))
            continue
        for name, column in columns.items():
            if name == term:
                continue
            total = tuple(map(sum, zip(*column, strict=True)))
            candidate = Program(term, image, name, total, len(examples))
            if all(candidate.execute(source) == result for source, result in examples):
                accepted.append(candidate)
    return ("fitted" if accepted else "no_separator"), tuple(accepted)


def infer(edges, query):
    status, programs = derive(tuple(sorted(set(edges))))
    if not programs:
        return Decision(status, None, ())
    status, forecast = agree(programs, query)
    return Decision(status, forecast, programs)


def encode(program):
    return [TERMS.index(program.equation) + 1, program.values,
            TERMS.index(program.comparison) + 1 if program.comparison else 0,
            program.total, program.size]


def trace(programs, source, admitted):
    """Close the graph of the predictions on externally valid objects.

    An object is expanded once. The admissibility check never chooses a winner.
    """
    edges = {}
    while source not in edges:
        status, target = agree(programs, source)
        if target is None:
            return tuple(edges.items()), status
        if not admitted(target):
            return tuple(edges.items()), "invalid_object"
        edges[source] = target
        source = target
    return tuple(edges.items()), "closed"


@dataclass(frozen=True)
class Extension:
    status: str
    answer: tuple | None
    local: Decision
    admitted: tuple
    graphs: tuple
    rejected: tuple


@lru_cache(maxsize=None)
def joint(examples):
    # A comparison can use observations on either port when their sorts agree.
    status, old = derive(examples)
    if status in ("no_evidence", "conflicting_inputs") or len(examples) < 2:
        return old
    carrier = sorted({point for pair in examples for point in pair})
    images = {term: tuple(sorted({read(term, *pair) for pair in examples})) for term in TERMS}
    best = min(map(len, images.values()))
    if best == 1:
        return old
    expanded = list(old)
    for term, values in images.items():
        if len(values) != best or term == "result":
            continue
        candidate = Program(term, values, "result", tuple(map(sum, zip(*carrier, strict=True))), len(carrier))
        if candidate not in expanded and all(candidate.execute(src) == dst for src, dst in examples):
            expanded.append(candidate)
    return tuple(expanded)


def close(program, examples, query, admitted):
    # Project the evidence relation to the two ports. If both projections
    # distinguish the rows, test preservation of that distinction as a hypothesis.
    distinguish = len({target for _, target in examples}) == len(examples)
    pending = {point for edge in examples for point in edge} | {query}
    graph, reverse = {}, {}
    while pending:
        source = pending.pop()
        if source in graph:
            continue
        target = program.execute(source)
        if target is None:
            return "tie", ()
        if not admitted(target):
            return "invalid_object", ()
        if distinguish and target in reverse:
            return "merged", ()
        graph[source] = target
        reverse[target] = source
        pending.add(target)
    return "closed", tuple(sorted(graph.items()))


def extend(edges, query, admitted):
    evidence = tuple(sorted(set(edges)))
    local = infer(evidence, query)
    if len(evidence) < 2 or local.status == "conflicting_inputs":
        return Extension("insufficient" if len(evidence) < 2 else local.status,
                         None, local, (), (), ())
    programs, graphs, rejected = [], [], []
    for program in joint(evidence):
        status, graph = close(program, evidence, query, admitted)
        if graph:
            programs.append(program)
            graphs.append(graph)
        else:
            rejected.append(status)
    status, answer = agree(programs, query)
    if not programs and rejected:
        status = "no_closed_extension"
    return Extension(status, answer, local, tuple(programs), tuple(graphs), tuple(rejected))


def compatible(examples, query):
    """One substitution, no recursion, screen or assumed total permutation."""
    if len(examples) < 2:
        return ()
    without_mergers = len(set(dict(examples).values())) == len(examples)
    ports = sorted({point for pair in examples for point in pair} | {query})
    keep = []
    for program in joint(examples):
        values = [program.execute(point) for point in ports]
        if None not in values and (not without_mergers or len(set(values)) == len(values)):
            keep.append(program)
    return tuple(keep)


def follow(maps, path, source):
    for index in path:
        source = maps[index].get(source)
        if source is None:
            break
    return source


@lru_cache(maxsize=None)
def equations(left, right):
    """Intersect domains of parallel paths. Witnesses are actual, distinct sources."""
    from itertools import combinations, product
    tables = tuple(map(dict, (left, right)))
    words = [word for length in range(3) for word in product(range(len(tables)), repeat=length)]
    points = sorted(set(tables[0]) | set(tables[1]))
    derived = []
    for first, second in combinations(words, 2):
        if set(first + second) != set(range(len(tables))):
            continue
        # Ignore common context so equality cannot be obtained just by
        # appending a constant consumer or restricting both to a small image.
        if first and second and (first[0] == second[0] or first[-1] == second[-1]):
            continue
        pairs = [(source, follow(tables, first, source), follow(tables, second, source))
                 for source in points]
        defined = [(source, one, two) for source, one, two in pairs if one is not None and two is not None]
        if len(defined) >= 2 and all(one == two for _, one, two in defined):
            derived.append((first, second, tuple(source for source, _, _ in defined)))
    return tuple(derived)


def consistent(left, right, laws):
    tables = tuple(map(dict, (left, right)))
    if tables[0].keys() != tables[1].keys():
        return False
    return all(follow(tables, first, source) == follow(tables, second, source)
               for first, second, _ in laws for source in tables[0])


def constrain(current, options, query, partners):
    """Arc consistency against every peer with a witnessed equation."""
    remaining = set(options)
    proofs = []
    for command, history, events, alternatives in partners:
        laws = equations(current, history)
        if not laws:
            continue
        links = tuple((i, j) for i, left in enumerate(options) for j, right in enumerate(alternatives)
                      if consistent(left, right, laws))
        proofs.append(dict(command=command, edges=history, sources=events, graphs=alternatives,
                           laws=laws, links=links))
        remaining.intersection_update(options[i] for i, _ in links)
    if not proofs:
        return dict(reason="no_observed_equation", value=None, witnesses=[])
    values = {dict(graph)[query] for graph in remaining}
    reason = "inconsistent" if not values else "defined" if len(values) == 1 else "disagreement"
    return dict(reason=reason, value=next(iter(values)) if len(values) == 1 else None, witnesses=proofs)
