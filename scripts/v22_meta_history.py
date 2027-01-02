"""Recover guarded edits from the issuing kernel's past. No queries of the next image."""
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from hashlib import sha256
from random import Random

from scripts.v22_failure_algebra import require
from scripts.v22_meta_kernel import scopes, signature
from scripts.v22_meta_preconditions import Claim, Example, advance, context
from scripts.v22_meta_writes import GuardIndex, Table, expand, materialize, writes


@dataclass(slots=True)
class Credit:
    trials: int = 0
    gained: int = 0
    lost: int = 0
    hits: int = 0
    work: int = 0

    def pay(self, correct, base, work):
        self.trials += 1
        self.gained += int(correct and not base)
        self.lost += int(base and not correct)
        self.hits += int(correct)
        self.work += work

    def rate(self):
        return (self.gained - self.lost) / (self.work + 1)

    def seal(self):
        return self.trials, self.gained, self.lost, self.hits, self.work


@dataclass(slots=True)
class Experience:
    claim: Claim = field(default_factory=Claim)
    credit: Credit = field(default_factory=Credit)
    receipts: list = field(default_factory=list)

    def settle(self, event, facts, roots, hit, base, novel, native, meter, work):
        record = Example(event, facts, hit, roots)
        update = self.claim.observe(record, novel, native, meter)
        if novel:
            self.credit.pay(hit, base, work)
            self.receipts.append((record, base, work))
        return update

    def withdraw(self, event, native):
        self.claim = self.claim.without(event, native)
        self.receipts = [(e, b, w) for e, b, w in self.receipts
                         if not e.effect or (event != e.event and event not in e.roots)]
        self.credit = Credit()
        for e, base, work in self.receipts:
            self.credit.pay(e.effect, base, work)


@dataclass(frozen=True, slots=True, eq=False)
class Entry:
    number: int
    slot: tuple
    family: tuple
    roots: tuple
    table: Table
    experience: Experience
    template: tuple

    def seal(self):
        return self.number, self.slot, self.family, self.roots, self.table.token, self.template


@dataclass(frozen=True)
class Forecast:
    """All alternatives were computed on one prefix. Only one command can be paid."""
    ticket: object
    facts: tuple
    valid: tuple
    admitted: tuple
    picks: dict
    answers: dict
    routes: dict
    work: dict
    generated: tuple

    def seal(self):
        return dict(valid=[(e.number, e.table.number) for e in self.valid],
                    admission=[(e.number, proof) for e, proof in self.admitted],
                    picks={k: e.seal() for k, e in self.picks.items() if e},
                    routes=self.routes, work=self.work, generated=self.generated,
                    answers={k: sha256(v).hexdigest() for k, v in self.answers.items()})


class History:
    """One segment, one scoped method per carrier and derivation.

    A hit in a projected command scope never authorizes a different scope.
    Replacing a source invalidates its compiled program, not a still-bound alias.
    """
    def __init__(self, kernel, verify, *, incremental=True, seed=0, frozen=None):
        self.kernel = kernel
        self.index = GuardIndex(kernel.before, verify, incremental=incremental)
        self.native = self.index.native
        self.frozen = frozen or {}
        self.seed = seed
        self.levels = defaultdict(dict)
        self.carriers = {}
        self.proofs = {}
        self.credit = defaultdict(Credit)
        self.awake = {}
        self.retired = set()
        self.sequence = 0
        self.meter = Counter()
        self.past = (None, None, None, None)
        self.pending = None

    def _compile(self, scope, slot, source, program, rows, ordinal):
        replay = program is None
        kind = "identity" if replay else program.producer
        identity = () if replay else program.identity
        family = scope[0], kind, identity
        key = slot, family, ordinal
        lineage = {source.event}
        if not replay:
            lineage.update(program.origins)
            lineage.update(verification for _, verification in program.teachers)
            lineage.update(node[0] for node in program.ancestors)
        if not lineage.isdisjoint(self.retired):
            return None
        roots = tuple(sorted(lineage))
        schema = family, len(rows)
        template = self.frozen.get(schema)
        external = template is not None
        if not external:
            template = self.index.generated.templates.get(schema)
        derived = ()
        if template and (external or lineage.isdisjoint(template.roots)):
            values = template.bind(rows)
            if values is not None:
                # The parent can be withdrawn independently of the direct derivation.
                rows = expand(template.body, values)
                derived = ("frozen" if external else "local", template.roots)
                self.meter["bindings/" + derived[0]] += 1
        if key not in self.proofs:
            self.proofs[key] = Experience()
        self.sequence += 1
        return Entry(self.sequence, slot, family, roots, self.index.add(rows), self.proofs[key], derived)

    def _install(self, ticket, actual):
        """Only the carriers just paid can have acquired a new derivation."""
        if not actual:
            return
        kernel = self.kernel
        carrier = signature(kernel.edits)
        code = self.carriers.setdefault(carrier, len(self.carriers))
        # Compilation shared across command projections, not the provenance.
        known = {None: actual}
        for scope in scopes(ticket.command):
            source = kernel.live[scope]
            require(source.event == ticket.event and source.table == kernel.edits, "foreign source")
            slot = scope, code
            old = self.levels[scope].get(code, ())
            next_set, ordinals = [], Counter()
            for program in (None, *source.programs):
                law = program.generate() if program else None
                if law not in known:
                    result = law.apply(source.table)
                    known[law] = writes(kernel.grid, result) if result is not None else None
                    self.meter["compile_rows"] += len(actual)
                if known[law] is None:
                    self.meter["rejected_map"] += 1
                    continue
                identity = (program.producer, program.identity) if program else ()
                entry = self._compile(scope, slot, source, program, known[law], ordinals[identity])
                ordinals[identity] += 1
                if entry:
                    next_set.append(entry)
            self.levels[scope][code] = tuple(next_set)
            for entry in old:
                self.index.drop(entry.table)

    def _recover(self, problem):
        if not problem:
            return None
        code = self.carriers.get(problem.carrier)
        recovered = []
        if code is not None and problem.excluded:
            for scope in scopes(problem.command):
                entries = self.levels.get(scope, {}).get(code, ())
                if entries and entries[0].roots[-1] in problem.historical:
                    self.awake[scope, code] = problem.event, entries[0].roots[-1]
                    recovered.append(entries[0].number)
        task = ("retrieve" if recovered else "select" if problem.cause == "selection"
                else "construct" if problem.excluded else "distinguish")
        self.meter["demand/" + task] += 1
        return dict(consumer="endpoint", event=problem.event, task=task, prior=recovered,
                    witness_rows=len(problem.requirements), masks=len(problem.supports))

    def _valid(self, ticket, commit):
        cache = {}
        for scope in scopes(ticket.command):
            foreground = self.kernel.live.get(scope)
            for entries in self.levels.get(scope, {}).values():
                for entry in entries:
                    # The kernel already evaluated this active projected law.
                    if (foreground and entry.roots[-1] == foreground.event and
                            entry.family[1] != "identity"):
                        continue
                    require(entry.roots[-1] < ticket.event, "future recall")
                    valid = self.index.test(entry.table, commit=commit, cache=cache)
                    if commit:
                        label = "identity" if entry.family[1] == "identity" else "history"
                        self.meter["tried/" + label] += 1
                        self.meter["accepted/" + label] += int(valid)
                    if valid:
                        yield entry

    @staticmethod
    def _best(candidates):
        def score(entry):
            credit = entry.experience.credit
            return (credit.rate(), credit.hits, len(entry.slot[0][0]), -entry.number)
        best = max(candidates, key=score, default=None)
        return best if best and score(best)[0] > 0 else None

    def _route(self, ticket, answers, options):
        action = ticket.command[0]
        routes = {}
        for key, scope in (("shared", None), ("same_type", action)):
            def score(name):
                data = self.credit.get((scope, name))
                return data.rate() if data else 0
            routes[key] = max(options, key=score)
        # A deterministic draw on distinct answers, not on their aliases.
        groups = {}
        for key in options:
            groups.setdefault(answers[key], key)
        routes["random"] = (Random(self.seed + ticket.event).choice(tuple(groups.values()))
                            if len(groups) > 1 else "active")
        for name, selected in routes.items():
            answers[name] = answers[selected]
        return routes

    def _forecast(self, ticket, revision, commit):
        require(self.pending is None and ticket.before == self.index.before and
                ticket.command[0] != 7, "crossed recall")
        facts = context(ticket.command, ticket.before, self.past)
        valid = tuple(self._valid(ticket, commit))
        admitted = tuple((e, p) for e in valid
                         if (p := e.experience.claim.permission(facts, ticket.event)) is not None)
        trusted = tuple(e for e, _ in admitted)
        picks = {
            "retrieval": self._best(e for e in valid if e.family[1] != "identity"),
            "replay": self._best(valid),
            "withdrawal": self._best(e for e in trusted if not e.experience.claim.refuted),
            "split": self._best(trusted),
            "reactivated": self._best(e for e in trusted if e.slot in self.awake),
            "extracted": self._best(e for e in trusted if e.template),
        }
        answers, work, rendered = {"active": ticket.answer}, {"active": 0}, {}
        for name, entry in picks.items():
            if entry is not None and entry.table not in rendered:
                rendered[entry.table] = materialize(ticket.before, entry.table.rows)
            answers[name] = rendered[entry.table] if entry else ticket.answer
            work[name] = len(entry.table.rows) if entry else 0
        options = ["active", "reactivated", "extracted", "split"]
        generated = ()
        if revision is not None:
            require((revision.command, revision.event, revision.facts) ==
                    (ticket.command, ticket.event, facts), "crossed learned predicate")
            answers.update(unchanged=revision.unchanged, withdrawn=revision.withdrawn,
                           generated=revision.refined)
            generated = tuple((t.key, t.validation, t.permission, t.roots) for t in revision.tests
                              if t.candidate == revision.refined)
            work["generated"] = len(ticket.before) * len(revision.tests)
            options.append("generated")
        routes = self._route(ticket, answers, options)
        return Forecast(ticket, facts, valid, admitted, picks, answers, routes, work, generated)

    def preview(self, ticket, revision=None):
        require(self.kernel.pending is None and ticket.event == self.kernel.event + 1, "late preview")
        return self._forecast(ticket, revision, False)

    def issue(self, ticket, revision=None):
        require(ticket is self.kernel.pending, "unissued recall")
        self.pending = self._forecast(ticket, revision, True)
        return self.pending

    def settle(self, plan, result, frames):
        require(plan is not None and self.pending is plan and self.kernel.pending is None
                and plan.ticket.event == self.kernel.event == result["event"], "unbound recovery")
        self.pending = None
        if self.kernel.closed:
            return dict(status="boundary")
        ticket, kernel, meter = plan.ticket, self.kernel, self.meter
        after = kernel.before
        require(frames and frames[-1] == after and sha256(after).hexdigest() == result["outcome"],
                "foreign recovery endpoint")
        actual = writes(kernel.grid, kernel.edits)
        self.index.advance(after, actual)
        self.past = advance(ticket.command, ticket.before, frames)
        base, novel = ticket.answer == after, result["novel"]
        hit_table = self.index.tables.get(actual)
        splits = []
        for e in plan.valid:
            hit = hit_table is e.table
            update = e.experience.settle(ticket.event, plan.facts, e.roots, hit, base, novel,
                                         self.native, meter, len(e.table.rows))
            if update:
                splits.append((e.number, update))
            if hit and novel:
                self.index.generated.observe(e.family, actual, e.roots, ticket.event)
        scores = {k: answer == after for k, answer in plan.answers.items()}
        if novel:
            for name in ("reactivated", "extracted", "split", "generated"):
                if name in scores and plan.answers[name] != ticket.answer:
                    for scope in (None, ticket.command[0]):
                        self.credit[scope, name].pay(scores[name], base, plan.work[name])
        demand = self._recover(kernel.problem)
        self._install(ticket, actual)
        meter.update(issued=1, opportunities=len(plan.valid), eligible=len(plan.admitted))
        return dict(event=ticket.event, demand=demand, revisions=splits, correct=scores)

    def withdraw(self, event):
        require(self.pending is None and 0 < event <= self.kernel.event, "unbound recall withdrawal")
        self.retired.add(event)
        self.index.generated.forget(event)
        for key, dependency in tuple(self.awake.items()):
            if event in dependency:
                del self.awake[key]
        for experience in self.proofs.values():
            experience.withdraw(event, self.native)
        for slots in self.levels.values():
            for code, entries in slots.items():
                keep = []
                for e in entries:
                    if event in e.roots:
                        self.index.drop(e.table)
                        continue
                    if e.template and e.template[0] == "local" and event in e.template[1]:
                        e = Entry(e.number, e.slot, e.family, e.roots, e.table, e.experience, ())
                    keep.append(e)
                slots[code] = tuple(keep)
        # Re-estimate route utilities on fresh uses after a dependency is lost.
        self.credit.clear()
        self.index.verify()
