"""Learn a finite reader program. The checker and the effect boundary are fixed.

A training table contains the real inputs and the outputs of *each* consumer.
An output can be reconstructed by a function of the shared input or by a
projection of an original column. The generator starts without projections.
"""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from itertools import combinations
import json
from time import perf_counter_ns


def digest(x):
    return sha256(json.dumps(x, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _typed(value):
    # Python equates False and 0, including inside compound keys. A reader
    # may distinguish these observations, and may also distinguish -0.0.
    kind = type(value)
    if kind in (str, bytes, int, bool, type(None)):
        return (kind, value)
    if kind in (tuple, frozenset):
        return (kind, kind(_typed(v) for v in value))
    raise ValueError("No lossless typed key for this reader")


@dataclass(frozen=True)
class Problem:
    family: str
    ancestors: frozenset
    inputs: tuple
    answers: tuple
    reads: tuple

    def __post_init__(self):
        if not self.ancestors or not self.inputs or len(self.inputs) != len(self.answers):
            raise ValueError("Missing scope or answers")
        widths = tuple(map(len, (self.inputs[0], self.answers[0])))
        if not all(widths) or any((len(x), len(y)) != widths
                                  for x, y in zip(self.inputs, self.answers, strict=True)):
            raise ValueError("Ragged contract")
        if not self.reads or not set(self.reads) <= set(range(widths[0])):
            raise ValueError("Incomplete input contract")


def independent(problems):
    seen = set()
    for p in problems:
        if not seen.isdisjoint(p.ancestors):
            raise ValueError("Experience and validation share an ancestor")
        seen.update(p.ancestors)


def partition(problem, columns, projections=()):
    """Return the first real counterexample to this program, or its complete cost."""
    seen = {}
    copies = dict(projections)
    for i, row in enumerate(problem.inputs):
        key = tuple(_typed(row[j]) for j in columns)
        prior = seen.setdefault(key, i)
        expected = problem.answers[i]
        for j, target in enumerate(expected):
            actual = row[copies[j]] if j in copies else problem.answers[prior][j]
            if type(actual) is not type(target) or actual != target:
                return (prior, i, j), len(seen)
    return None, len(seen)


def refine_generator(examples):
    """Learn missing output operations from failures on disjoint problems.

    The first grammar can only select a key and reuse a complete answer.
    For each failed output, infer which original column reconstructs it.
    Keep all valid alternatives until independent tasks disambiguate them.
    """
    if len({p.family for p in examples}) < 2:
        raise ValueError("Need independent problem families")
    independent(examples)
    widths = {(len(p.inputs[0]), len(p.answers[0]), p.reads) for p in examples}
    if len(widths) != 1:
        raise ValueError("No common typed interface")
    width, outputs, reads = widths.pop()
    attempts, projections, failures = [], {}, []
    while True:
        new = {}
        for p in examples:
            conflict, work = partition(p, reads, projections.items())
            attempts.append(dict(problem=p.family, projection=sorted(projections.items()),
                                 work=work, conflict=conflict))
            if conflict is None:
                continue
            a, b, j = conflict
            failures.append(dict(family=p.family, witness=digest([p.inputs[a], p.inputs[b],
                                                                 p.answers[a], p.answers[b]]), output=j))
            candidates = {k for k in range(width) if k not in reads and all(
                type(x[k]) is type(y[j]) and x[k] == y[j] for x, y in zip(p.inputs, p.answers, strict=True))}
            new.setdefault(j, set(range(width))).intersection_update(candidates)
        if not new:
            break
        for j, candidates in sorted(new.items()):
            valid = [k for k in sorted(candidates) if all(
                type(x[k]) is type(y[j]) and x[k] == y[j]
                for p in examples for x, y in zip(p.inputs, p.answers, strict=True))]
            if not valid or j in projections:
                raise ValueError("Missing operation or hidden state")
            projections[j] = valid[0]
    if len({r["family"] for r in failures}) < 2:
        raise ValueError("No independent generator failures")
    return dict(version=1, arity=width, outputs=outputs, reads=list(reads),
                projections=[list(r) for r in sorted(projections.items())],
                attempts=attempts, failures=failures,
                training=[dict(family=p.family, ancestors=sorted(p.ancestors),
                               evidence=digest([p.inputs, p.answers])) for p in examples])


def generate(problem, rule=None, *, reverse=False):
    """Enumerate only supersets of actual value dependencies. Preserve failed keys."""
    extras = [i for i in range(len(problem.inputs[0])) if i not in problem.reads]
    if reverse:
        extras.reverse()
    projections = () if rule is None else rule["projections"]
    rejected = []
    work = 0
    for n in range(len(extras)+1):
        for extension in combinations(extras, n):
            cols = problem.reads + extension
            conflict, count = partition(problem, cols, projections)
            work += count
            if conflict is None:
                return dict(key=list(cols), evaluations=count, search_work=work, rejected=rejected,
                            reduced=count < len(problem.inputs))
            rejected.append(dict(columns=cols, witness=conflict))
    return dict(key=None, search_work=work, rejected=rejected, reduced=False)


def validate(rule, problem):
    if (not rule or rule.get("version") != 1 or rule["arity"] != len(problem.inputs[0])
            or rule["outputs"] != len(problem.answers[0]) or rule["reads"] != list(problem.reads)):
        raise ValueError("Incompatible reader contract")
    if not problem.ancestors.isdisjoint(a for t in rule["training"] for a in t["ancestors"]):
        raise ValueError("Training material reused for evaluation")
    stages = {}
    for name, candidate, reverse in (("original", None, False), ("order_only", None, True),
                                     ("revised_generator", rule, False)):
        t = perf_counter_ns()
        stages[name] = generate(problem, candidate, reverse=reverse)
        stages[name]["elapsed_ns"] = perf_counter_ns() - t
    conflict, work = partition(problem, problem.reads)
    stages["pure_key_only"] = dict(conflict=conflict, evaluations=work)
    new = stages["revised_generator"]
    # A fallback to the complete input does not establish transfer.
    return dict(stages=stages, family=problem.family, count=len(problem.inputs),
                ancestors=sorted(problem.ancestors), evidence=digest([problem.inputs, problem.answers]),
                passed=new["key"] == list(problem.reads) and new["reduced"] and not new["rejected"])


def publish(rule, validation):
    validate_reader(rule)
    training = {a for row in rule["training"] for a in row["ancestors"]}
    if not validation["passed"] or not training.isdisjoint(validation["ancestors"]):
        raise ValueError("No transferable program on independent selection task")
    if len(training) != sum(len(row["ancestors"]) for row in rule["training"]):
        raise ValueError("Duplicate training ancestry")
    # Exclude clocks from the executable definition. They remain in the study.
    stages = {k: {m: v for m, v in s.items() if m != "elapsed_ns"} for k, s in validation["stages"].items()}
    reduced = stages["revised_generator"]
    if (not validation["ancestors"] or reduced["rejected"] or reduced["key"] != rule["reads"]
            or not 0 < reduced["evaluations"] < validation["count"]):
        raise ValueError("Failed transfer or no compression opportunity")
    payload = dict(rule=rule, selection=dict(validation, stages=stages))
    return dict(**payload, version=digest(payload))


def validate_reader(rule):
    # Independent checker: a value at input 0 is the only argument of the
    # pure evaluator. Both required output positions must be restored from
    # the current reader. Even a perfect fit cannot waive these equations.
    if (rule.get("version") != 1 or rule.get("reads") != [0] or rule.get("arity") != 3
            or rule.get("outputs") != 3 or rule.get("projections") != [[1, 1], [2, 2]]
            or len({f["family"] for f in rule.get("failures", [])}) < 2):
        raise ValueError("Reader equations, provenance or order not preserved")


class ReaderProgram:
    """One local, versioned pure value table. Identity and proofs never enter it."""

    def __init__(self, publication):
        rule = publication["rule"]
        validate_reader(rule)
        if publication != publish(rule, publication["selection"]):
            raise ValueError("Changed method publication")
        self.version = publication["version"]
        self.projections = tuple(src for _, src in rule["projections"])
        self.active = True
        self.stats = Counter()
        self.values = {}
        self.generation = None

    def revoke(self, reason):
        self.active = False
        self.values.clear()
        self.stats["withdrawn"] += 1
        self.reason = reason

    def resolve(self, row, evaluate, *, generation, effect="pure"):
        if not self.active or effect != "pure" or generation is None:
            raise ValueError("No valid capability for this use")
        epoch = _typed(generation)
        if epoch != self.generation:
            self.values.clear()
            self.generation = epoch
        key = _typed(row[0])
        self.stats["requests"] += 1
        if key not in self.values:
            self.stats["executions"] += 1
            self.values[key] = evaluate(row[0])
        return self.values[key], row[self.projections[0]], row[self.projections[1]]

    def apply(self, rows, evaluate, *, generation, effect="pure"):
        for row in rows:
            yield self.resolve(row, evaluate, generation=generation, effect=effect)

    def invalidate(self, keys):
        for k in keys:
            k = _typed(k)
            if k in self.values:
                del self.values[k]
                self.stats["invalidations"] += 1


def current_reader():
    from pathlib import Path
    path = Path(__file__).with_name("verified_reader.json")
    reader = ReaderProgram(json.loads(path.read_bytes()))
    if reader.version != "2a233524fb977de5651e359eb2df400be50ecd988709ad7fc177174a0944c579":
        raise ValueError("Unreviewed reader publication")
    return reader
