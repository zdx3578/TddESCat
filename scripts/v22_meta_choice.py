"""Choose a witnessed method, and reopen the best remaining answer before payment."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256

from scripts.v22_failure_algebra import require
from scripts.v22_meta_history import Credit, History
from scripts.v22_meta_writes import materialize


@dataclass(frozen=True)
class Candidate:
    name: str
    answer: bytes
    proof: tuple
    work: int


@dataclass(frozen=True)
class Group:
    methods: tuple
    chosen: Candidate
    prior: tuple

    def seal(self):
        winner = self.chosen
        return self.methods, winner.name, winner.proof, winner.work, sha256(winner.answer).hexdigest(), self.prior


@dataclass(frozen=True)
class Contest:
    plan: object
    groups: tuple
    selected: Group | None
    probe: Group
    without: Group | None

    @property
    def answer(self):
        return self.selected.chosen.answer if self.selected else self.plan.ticket.answer

    def recovers(self, ticket, after):
        return (self.plan.ticket is ticket and self.selected is not None and
                self.selected.chosen.name != "selector" and self.answer == after != ticket.answer)

    def seal(self):
        return dict(groups=[g.seal() for g in self.groups], selected=self.selected and self.selected.methods,
                    probe=self.probe.methods, without=self.without and self.without.methods,
                    answer=sha256(self.answer).hexdigest())


@dataclass(frozen=True)
class Consensus:
    answer: bytes
    explicit: bool
    reason: str
    support: tuple = ()

    def seal(self):
        return dict(answer=sha256(self.answer).hexdigest(), explicit=self.explicit,
                    reason=self.reason, support=self.support)


def reconcile(plan, prediction, revision, trial):
    """One confirmed opinion needs no second win at the family level.

    Defer actual conflicts to the already sealed competition. In particular,
    the silent hold on an uncovered input is not a competing observation.
    """
    ticket = plan.ticket
    require(prediction.ticket is ticket and revision.event == ticket.event and
            revision.command == ticket.command and (not trial or trial.plan is plan),
            "crossed consensus")
    chosen = trial and trial.selected
    answer = trial.answer if chosen else ticket.answer
    explicit = ticket.selected is not None or bool(chosen)
    if ticket.selected is not None:
        return Consensus(answer, explicit, "active")
    # On a fixed preimage valid canonical tables have identical outputs iff
    # their writes coincide. Check identity before expanding another frame.
    tables = {e.table for e, _ in plan.admitted}
    if len(tables) > 1:
        return Consensus(answer, explicit, "conflict")
    opinions, support = set(), []
    entry = plan.picks["split"]
    if tables and entry is None:
        return Consensus(answer, explicit, "unresolved")
    if entry is not None:
        require(entry.table in tables, "unconfirmed local recall")
        opinions.add(plan.answers["split"])
        support.append(("recall", entry.number))
    if prediction.use:
        require(prediction.validation < ticket.event, "premature selector")
        opinions.add(prediction.answer)
        support.append(("validated", prediction.rule, prediction.validation))
    for test in revision.tests:
        if test.permission:
            require(test.permission[1] < ticket.event, "premature condition")
            opinions.add(test.candidate)
            support.append(("conditional", test.key, test.permission))
    if len(opinions) == 1:
        return Consensus(opinions.pop(), True, "agreed", tuple(support))
    return Consensus(answer, explicit, "conflict" if opinions else "unresolved")


def candidates(plan, meter):
    """Operator families come from the executable, not the failure label."""
    by_method = defaultdict(list)
    support = {}
    for entry, proof in plan.admitted:
        key = ("conditional/" if proof[0] else "direct/") + entry.family[1]
        by_method[key].append(entry)
        support[entry] = proof
    if not by_method and not plan.generated:
        return
    rendered = {e.table: plan.answers[name] for name, e in plan.picks.items() if e is not None}
    for name, options in by_method.items():
        best = History._best(options)
        if best is None:
            continue
        if best.table not in rendered:
            rendered[best.table] = materialize(plan.ticket.before, best.table.rows)
            meter["extra_rows"] += len(best.table.rows)
        else:
            meter["reused_tables"] += 1
        yield Candidate(name, rendered[best.table], (best.seal(), support[best]), len(best.table.rows))
    approved = tuple(item for item in plan.generated if item[2])
    if approved and plan.answers["generated"] != plan.ticket.answer:
        yield Candidate("selector", plan.answers["generated"], approved, len(plan.ticket.before))


class Competition:
    """One owner per distinct forecast. A probe never authorizes an action."""
    def __init__(self):
        self.credit = defaultdict(Credit)
        self.pending = None
        self.meter = Counter()

    def issue(self, plan):
        require(self.pending is None, "unpaid contest")
        action = plan.ticket.command[0]
        grouped = defaultdict(list)
        for item in candidates(plan, self.meter):
            if item.answer != plan.ticket.answer:
                grouped[item.answer].append(item)

        def group(methods):
            names = tuple(sorted(i.name for i in methods))
            prior = self.credit.get((action, names), Credit()).seal()
            return Group(names, min(methods, key=lambda v: (v.work, v.name)), prior)

        groups = tuple(group(methods) for methods in grouped.values())
        if not groups:
            return None

        def best(choices):
            winner = max(choices, key=lambda g: (Credit(*g.prior).rate(), -g.chosen.work), default=None)
            return winner if winner and Credit(*winner.prior).rate() > 0 else None

        selected = best(groups)
        # Test an unconfirmed alternative without using its own receipt to
        # retroactively issue it. Otherwise test the actual winner.
        unseen = [g for g in groups if not g.prior[0]]
        probe = (min(unseen, key=lambda g: g.chosen.work) if unseen else
                 selected or min(groups, key=lambda g: (g.prior[0], g.chosen.work)))
        reopened = best(g for g in groups if g is not probe)
        self.pending = Contest(plan, groups, selected, probe, reopened)
        return self.pending

    def settle(self, plan, result, after):
        trial = self.pending
        if trial is None:
            return None
        require(trial.plan is plan and result["event"] == plan.ticket.event, "wrong method receipt")
        require((after is None and result["status"] == "boundary") or
                (after is not None and sha256(after).hexdigest() == result["outcome"]),
                "foreign method endpoint")
        self.pending = None
        if after is None:
            return dict(status="boundary")
        other = trial.without.chosen.answer if trial.without else plan.ticket.answer
        nominee = trial.probe.chosen
        hit, alternative = nominee.answer == after, other == after
        distinct = len(trial.probe.methods) == 1
        require(nominee.answer != other, "a clone survived a joint withdrawal")
        if result["novel"]:
            evidence = self.credit[plan.ticket.command[0], trial.probe.methods]
            evidence.pay(hit, alternative, nominee.work)
            self.meter.update(test=1, work=nominee.work, gained=int(hit and not alternative),
                              lost=int(alternative and not hit), joint=int(not distinct),
                              changed_competitor=int(trial.without is not None))
        # Only a selected, earlier confirmed recall discharges a construction
        # job. A shadow success and a selector fit cannot suppress discovery.
        recovered = trial.recovers(plan.ticket, after)
        self.meter.update(issued=1, used=int(trial.selected is not None), recovered=int(recovered))
        return dict(status="settled", charged=result["novel"], correct=trial.answer == after,
                    probe_correct=hit, alternative_correct=alternative, group=trial.probe.methods,
                    exclusive=distinct, work=nominee.work, recovered=recovered)
