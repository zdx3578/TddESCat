"""Small, goal-directed catalog for the native readers.

A plan can construct pure local readers or a proposed investigation order.
The independent verifier, action permissions and evidence store are outside
this interface. Each owner obtains its own reader and invalidation boundary.
"""
from collections import Counter
from dataclasses import dataclass
from time import perf_counter_ns


@dataclass(frozen=True)
class Method:
    inputs: tuple
    evaluate: object
    kind: str


def share():
    from .projection_learning import current_reader
    return current_reader()


def source_pairs(shared, assess):
    if not callable(assess):
        raise ValueError("Missing source assessment")
    return PairReader(shared, assess)


@dataclass
class PairReader:
    reader: object
    assess: object

    def classify(self, group, events, generation):
        events = frozenset(events)
        value, owner, reads = self.reader.resolve(
            ((group, events), group, events), self.assess, generation=generation)
        if owner != group or reads != events:
            self.reader.revoke("Lost identity")
            raise ValueError("Source pairing changed the owner")
        return value


def order(profile, observations, cost):
    from .execution_pressure import investigations
    return investigations(profile, observations, cost)


def revise_partition(problems):
    from .projection_learning import refine_generator
    return refine_generator(problems)


def refine_comparison(samples):
    from .semantic_demand import refine
    return refine(samples)


def compare():
    from .semantic_demand import current_comparison
    return current_comparison()


# Each goal has one reviewed implementation. Suggestions and training examples
# can never replace a factory or make a new result grant control.
METHODS = {
    "shared_value": Method((), share, "learned"),
    "paired_source": Method(("shared_value", "assessment"), source_pairs, "composition"),
    "inspection_order": Method(("profile", "observations", "cost"), order, "algorithm"),
    "partition_refinement": Method(("problems",), revise_partition, "improvement"),
    "comparison_refinement": Method(("samples",), refine_comparison, "improvement"),
    "comparison": Method((), compare, "learned"),
}


class ReviewCatalog:
    """Local to one review. Withdraw only the affected plans and their live readers."""

    def __init__(self):
        self.reasons = {}
        self.uses = Counter()
        self.elapsed_ns = Counter()
        self.failures = Counter()
        self.live = {}

    def plan(self, goal, inputs=(), *, preserve_order=True, effect="pure"):
        if effect != "pure":
            raise ValueError("Cannot merge authorization or effectful work")
        if preserve_order is not True:
            raise ValueError("Must preserve reader order")
        if set(inputs).intersection(METHODS):
            raise ValueError("Cannot inject a method as a fact")
        steps, missing = [], set()
        def require(key):
            if key in inputs or key in steps:
                return
            if key in self.reasons:
                raise ValueError(f"Withdrawn method {key}")
            if key not in METHODS:
                missing.add(key)
                return
            for predecessor in METHODS[key].inputs:
                require(predecessor)
            steps.append(key)
        if goal not in METHODS:
            raise ValueError("Unknown capability")
        require(goal)
        if missing:
            raise ValueError(f"Missing inputs {sorted(missing)}")
        return tuple(steps)

    def request(self, goal, *, preserve_order=True, effect="pure", **facts):
        try:
            steps = self.plan(goal, facts, preserve_order=preserve_order, effect=effect)
        except ValueError as error:
            self.failures[str(error)] += 1
            raise
        for key in steps:
            op = METHODS[key]
            start = perf_counter_ns()
            try:
                facts[key] = op.evaluate(*(facts[k] for k in op.inputs))
            except ValueError as error:
                self.failures[f"{key} {error}"] += 1
                raise
            finally:
                self.elapsed_ns[key] += perf_counter_ns()-start
            self.uses[key] += 1
        if goal in ("shared_value", "paired_source", "comparison"):
            # Weak ownership: a long review must not retain prior evidence.
            from weakref import ref
            live = self.live.setdefault(goal, [])
            live[:] = [handle for handle in live if handle() is not None]
            live.append(ref(facts["shared_value"] if "shared_value" in facts else facts[goal]))
        return facts[goal]

    def withdraw(self, goal, reason):
        if goal not in METHODS or not reason:
            raise ValueError("Missing method or reason")
        invalid = {goal}
        while True:
            children = {k for k, spec in METHODS.items() if invalid.intersection(spec.inputs)}
            if children <= invalid:
                break
            invalid.update(children)
        self.reasons[goal] = reason
        for key in invalid:
            for handle in self.live.pop(key, ()):
                reader = handle()
                if reader is None:
                    continue
                if key == "comparison":
                    # Continue the two separate fixed comparisons.
                    reader.program = None
                else:
                    reader.revoke(reason)

    def report(self):
        return dict(uses=dict(self.uses), setup_or_execution_ns=dict(self.elapsed_ns),
                    failures=dict(self.failures), withdrawn=dict(self.reasons))
