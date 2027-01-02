"""Refine a refuted endpoint claim using only reads frozen before its receipt."""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256

from scripts.v22_failure_algebra import require
from scripts.v22_relational_learner import collision, minimum_projections
from scripts.v22_view_construction import project


# Distinct programs stay distinct even on a prefix on which the columns coincide.
READS = ("action", "column", "row", "previous_action", "previous_command",
         "previous_net", "previous_frames", "previous_changed", "input_values")


def context(command, before, past):
    """All values are immutable and public. A time stamp cannot separate rows."""
    previous, net, frames, changed = past
    return (*command, None if previous is None else previous[0], previous, net, frames, changed,
            tuple(sorted(set(before))))


def advance(command, before, frames):
    previous = sha256()
    for frame in frames:
        previous.update(frame)
    # On a fixed grid the net edit table is determined by the two images.
    edits = sha256()
    changed = 0
    for i, (x, y) in enumerate(zip(before, frames[-1], strict=True)):
        if x != y:
            edits.update(i.to_bytes(8, "little"))
            edits.update(bytes((x, y)))
            changed += 1
    return command, edits.digest(), previous.digest(), changed


@dataclass(frozen=True)
class Example:
    event: int
    facts: tuple
    effect: bool
    roots: tuple = ()


@dataclass
class Condition:
    fields: tuple
    positive: frozenset
    trained: int
    deletion: tuple
    validation: int | None = None
    unnecessary: int | None = None
    insufficient: int | None = None

    def holds(self, facts):
        return project(facts, self.fields) in self.positive

    def review(self, example, novel, meter):
        """Falsifying necessity cannot cancel sufficient positive evidence."""
        require(example.event > self.trained, "condition cannot test its own training input")
        present = self.holds(example.facts)
        if present and example.effect:
            meter["sufficient_support"] += 1
            meter["necessary_support"] += 1
            if novel and self.validation is None and self.insufficient is None:
                self.validation = example.event
                meter["condition_confirmed"] += 1
        elif present:
            self.insufficient = self.insufficient or example.event
            meter["insufficient"] += 1
        elif example.effect:
            self.unnecessary = self.unnecessary or example.event
            meter["unnecessary"] += 1
        else:
            meter["untested"] += 1


def separate(examples, native, meter):
    """All inclusion-minimal keys, with a pair for each indispensable read."""
    facts = [e.facts for e in examples]
    effects = [e.effect for e in examples]
    require(len(set(effects)) == 2 and all(len(row) == len(READS) for row in facts),
            "a split requires opposing outcomes in one scope")
    pair = native.check(facts, effects, meter)
    if pair is not None:
        # Even the finest observable tuple fails. There is no useful superset.
        return (), tuple(examples[i].event for i in pair)
    minima, _ = minimum_projections(facts, effects, meter)
    result = []
    for fields in minima:
        keys = [project(row, fields) for row in facts]
        require(native.check(keys, effects, meter) is None, "bad precondition projection")
        deletion = []
        for omitted in fields:
            remaining = tuple(i for i in fields if i != omitted)
            reduced = [project(row, remaining) for row in facts]
            pair = collision(reduced, effects)
            require(pair is not None and native.check(reduced, effects, meter) == pair,
                    "redundant condition read")
            deletion.append((READS[omitted], *(examples[i].event for i in pair)))
        yes = frozenset(key for key, hit in zip(keys, effects, strict=True) if hit)
        result.append(Condition(fields, yes, examples[-1].event, tuple(deletion)))
    return tuple(result), ()


class Claim:
    """A fixed operator, scope and target. Losing a proof is not a refutation."""
    def __init__(self):
        self.samples = []
        self.independent = set()
        self.conditions = ()
        self.unresolved = ()
        self.confirmed = None
        self.refuted = None
        self.hits = 0

    def permission(self, facts, event):
        if not self.refuted:
            if self.confirmed and self.confirmed < event:
                return (), self.confirmed
            return None
        for guard in self.conditions:
            if (guard.insufficient is None and guard.validation and
                    guard.validation < event and guard.holds(facts)):
                return guard.fields, guard.validation
        return None

    def observe(self, example, novel, native, meter, *, fitting=False):
        require(not self.samples or self.samples[-1].event < example.event, "duplicate claim evidence")
        self.samples.append(example)
        if novel and not fitting:
            self.independent.add(example.event)
        if example.effect:
            self.hits += 1
            if novel and not fitting and self.confirmed is None and self.refuted is None:
                self.confirmed = example.event
        elif not self.refuted:
            self.refuted = example.event
        revise = not self.conditions
        for guard in self.conditions:
            if guard.insufficient is None:
                prior = guard.unnecessary
                guard.review(example, novel, meter)
                revise |= guard.insufficient is not None or prior != guard.unnecessary
        if not self.refuted or not self.hits or self.unresolved or not revise:
            return None
        old = tuple(g for g in self.conditions if g.insufficient is None)
        new, conflict = separate(self.samples, native, meter)
        # True counterexamples persist. Never re-authorize a contradicted
        # unconditional claim by merely observing another positive.
        existing = {(g.fields, g.positive) for g in old}
        added = tuple(g for g in new if (g.fields, g.positive) not in existing)
        self.conditions = old + added
        self.unresolved = conflict
        meter.update(splits=int(bool(added)), guards=len(added), unresolved=int(bool(conflict)))
        return dict(training=example.event, conflict=conflict,
                    guards=tuple((g.fields, g.deletion) for g in added))

    def without(self, event, native):
        """Reconstruct from surviving proofs. An actual negative stays negative."""
        replacement = Claim()
        for sample in self.samples:
            if sample.effect and (event in sample.roots or event == sample.event):
                continue
            replacement.observe(sample, sample.event in self.independent, native, Counter())
        return replacement


@dataclass
class Branch:
    rule: object
    claim: Claim
    proofs: dict


@dataclass(frozen=True)
class Test:
    key: str
    candidate: bytes
    validation: int | None
    permission: tuple | None
    roots: tuple

    def seal(self):
        return self.key, sha256(self.candidate).hexdigest(), self.validation, self.permission, self.roots


@dataclass(frozen=True)
class Comparison:
    event: int
    command: tuple
    facts: tuple
    tests: tuple
    unchanged: bytes
    withdrawn: bytes
    refined: bytes

    def seal(self):
        return dict(tests=tuple(t.seal() for t in self.tests),
                    answers=[sha256(x).hexdigest() for x in (self.unchanged, self.withdrawn, self.refined)])


class Revisions:
    """Three interventions on the same frozen repair and the same issued action.

    Even after withdrawal the original repair can be evaluated in shadow.
    Unconditional and conditional use each need their own independent test.
    """
    def __init__(self):
        self.by_command = {}
        self.past = (None, None, None, None)
        self.pending = None
        self.meter = Counter()

    def preview(self, prediction, positions):
        ticket = prediction.ticket
        facts = context(ticket.command, ticket.before, self.past)
        old, restricted, tests = set(), set(), []
        for key, branch in self.by_command.get(ticket.command, {}).items():
            claim = branch.claim
            same = key == prediction.rule
            if not same and not claim.refuted:
                continue
            value = prediction.candidate if same else branch.rule.emit(ticket, positions)
            if value is None:
                continue
            allowed = claim.permission(facts, ticket.event) if claim.refuted else None
            roots = tuple(sorted(branch.proofs))
            require(roots and max(roots) < ticket.event, "unpaid training")
            tests.append(Test(key, value, claim.confirmed, allowed, roots))
            if claim.refuted and claim.confirmed:
                old.add(value)
            if allowed is not None:
                restricted.add(value)

        def combined(choices):
            if prediction.use or len(choices) != 1:
                return prediction.answer
            return next(iter(choices))

        return Comparison(ticket.event, ticket.command, facts, tuple(tests),
                          combined(old), prediction.answer, combined(restricted))

    def issue(self, prediction, positions):
        require(self.pending is None, "double refinement request")
        self.pending = self.preview(prediction, positions)

    def settle(self, prediction, after, novel, status, known, native, windows):
        comparison, self.pending = self.pending, None
        ticket = prediction.ticket
        require(comparison is not None and (comparison.event, comparison.command) ==
                (ticket.event, ticket.command), "crossed condition test")
        if after is None:
            return {}
        command = ticket.command
        self.past = advance(command, ticket.before, windows or (after,))
        branches = self.by_command.setdefault(command, {})
        matches = dict(unchanged=comparison.unchanged == after, withdrawn=comparison.withdrawn == after,
                       refined=comparison.refined == after)
        splits = []
        for trial in comparison.tests:
            claim = branches[trial.key].claim
            correct = trial.candidate == after
            # The activation predicate may be false. The public effect is
            # still observable and can falsify necessity on this very row.
            if trial.permission:
                self.meter["revalidated_tests"] += 1
            observed = Example(ticket.event, comparison.facts, correct, trial.roots)
            split = claim.observe(observed, novel and (bool(claim.refuted) or after != ticket.answer),
                                  native, self.meter)
            if split:
                splits.append((trial.key, split))
        if status.get("generated"):
            branch = branches.setdefault(known.key, Branch(known.rule, Claim(), {}))
            branch.proofs[ticket.event] = known.proofs[ticket.event]
            if not branch.claim.samples or branch.claim.samples[-1].event < ticket.event:
                branch.claim.observe(Example(ticket.event, comparison.facts, True, status["inputs"]),
                                     False, native, self.meter, fitting=True)
        if splits:
            matches["splits"] = splits
        for name in ("unchanged", "withdrawn", "refined"):
            self.meter[name] += int(matches[name])
        self.meter["changed_use"] += int(comparison.refined != comparison.withdrawn)
        return matches

    def withdraw(self, event, native):
        require(self.pending is None, "withdrawal during comparison")
        for branches in self.by_command.values():
            for key, branch in tuple(branches.items()):
                branch.proofs = {root: deps for root, deps in branch.proofs.items() if event not in deps}
                if not branch.proofs:
                    del branches[key]
                else:
                    branch.claim = branch.claim.without(event, native)
