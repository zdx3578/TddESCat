"""Independent comparison of equality preimages, class incidence and definite source readings."""

from collections import Counter, defaultdict

from tests.bench import v21_control_extensions_classes as classes
from tests.bench.v21_control_protocol import Forecast, require


def classes_of(labels):
    result = defaultdict(list)
    for index, name in enumerate(labels):
        result[name].append(index)
    return sorted(result.values())


class Diagrams:
    def __init__(self):
        self.queries = {}
        self.bindings = []

    def votes(self, trial, target):
        values = trial.resolved(target)
        pairs = [(v, b) for v, (*_, b) in zip(values, target, strict=True) if v is not None]
        if pairs:
            key = tuple(sorted(set(pairs)))
            counts = self.queries.setdefault(key, Counter(uses=0))
            counts.update(pairs)
            counts["uses"] += 1
        return trial.answer(target)

    def compare(self, certificate):
        require(certificate["version"] == 2 and len(certificate["versions"]) == 3 and not certificate["covers"],
                "unexpected proof schema")
        bases = []
        for basis, weights in self.queries.items():
            bases.append(dict(basis=list(map(list, basis)), selected=[i+1 for i, (a, b) in enumerate(basis) if a == b],
                              uses=weights["uses"], weights=[weights[k] for k in basis]))
        require(bases == certificate["equalizers"], "changed equality tests or multiplicities")
        pending = Counter()
        for record in self.bindings:
            pending[tuple(tuple(record[k]) for k in ("move", "left", "right"))] += 1
        actual = certificate["bindings"]
        require(len(actual) == len(pending), "lost pullback")
        for entry in actual:
            m, a, b = key = tuple(tuple(entry[k]) for k in ("move", "left", "right"))
            domain = list(range(1, len(m)+1))
            require(key in pending and pending.pop(key) == entry["uses"] and entry["uses"] > 0
                    and sorted(m) == entry["agreement"] == domain and a == tuple(b[j-1] for j in m)
                    and entry["edges"] == sum(n*n for n in Counter(a).values())
                    and classes_of(a) == classes_of(entry["classes"]), "wrong native binding relation")
        return Counter(equality_calls=sum(r["uses"] for r in bases), distinct_bases=len(bases),
                       member_pairs=sum(sum(r["weights"]) for r in bases),
                       bindings=len(actual), edges=sum(s["edges"] for s in actual))


def origin(examples, frame, width, goal, trial, diagrams):
    atoms = {}
    relation = classes.relation(examples, frame, goal.required, atoms)
    restored = classes.restore(relation, [classes.class_code(key) for key in atoms], frame, goal.required)
    if not restored["complete"]:
        return "incomplete", None, None
    values = dict(restored["resolved"])
    claims = {y*width+x: b for x, y, a, b in trial.edits | trial.held}
    if trial.status == "hold" or any(j in claims and claims[j] != b for j, b in values.items()):
        return "incompatible", None, None
    kept = sorted((relation["labels"][i] for i in restored["retained"]), key=lambda r: r["donors"])
    domain = sorted(j for r in kept for j in r["donors"])
    numbering = {j: i for i, j in enumerate(domain, 1)}
    left, right, move, ambiguous = {}, {}, {}, []
    for label, block in enumerate(kept, 1):
        if len({frame[i] for i in block["donors"]}) > 1:
            ambiguous.append(label)
        for x, y in zip(block["donors"], block["sinks"], strict=True):
            left[x], right[y], move[x] = label, label, numbering[y]
    proof = dict(domain=[[i % width, i//width] for i in domain], disputed=ambiguous,
                 move=[move[i] for i in domain], left=[left[i] for i in domain], right=[right[i] for i in domain],
                 sources=[str(e.step) for e in examples], edges=sum(len(g["donors"])**2 for g in kept))
    diagrams.bindings.append(proof)
    points = [(j % width, j//width, frame[j], b) for j, b in sorted((values | claims).items())]
    expected = Forecast("write", frozenset(e for e in points if e[2] != e[3]),
                        frozenset(e for e in points if e[2] == e[3]))
    return "verified", proof, expected
