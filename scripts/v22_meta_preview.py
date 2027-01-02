"""Two read-only experiment priorities for the same, externally admitted menu."""
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256

from scripts.v22_failure_algebra import require
from scripts.v22_meta_writes import materialize


@dataclass(frozen=True)
class Evidence:
    endpoint: bytes
    method: tuple
    roots: tuple
    work: int
    extra: bool

    def seal(self, before):
        site = next(i for i, (a, b) in enumerate(zip(before, self.endpoint, strict=True)) if a != b)
        return dict(method=self.method, roots=self.roots, endpoint=sha256(self.endpoint).hexdigest(),
                    work=self.work, difference=(site, before[site], self.endpoint[site]))


@dataclass(frozen=True)
class Proposal:
    command: tuple
    tests: tuple
    work: int

    @property
    def rank(self):
        # Each complete endpoint removes all the other distinct endpoints.
        # The explicit no-change hypothesis occupies one additional group.
        # Unknown hypotheses remain compatible with every result.
        eliminated = len(self.tests)
        return Fraction(eliminated, 1 + self.work), eliminated, tuple(-v for v in self.command)

    def seal(self):
        return dict(command=self.command, eliminated=len(self.tests), work=self.work,
                    answers=tuple(sha256(e.endpoint).hexdigest() for e in self.tests))


def groups(before, evidence):
    """An equivalent clone cannot increase support or reduce the baseline price."""
    proofs = {}
    for item in evidence:
        require(len(item.endpoint) == len(before) and item.work > 0, "bad preview evidence")
        if item.endpoint == before:
            continue
        prior = proofs.get(item.endpoint)
        if prior is None or (item.extra, item.work) < (prior.extra, prior.work):
            proofs[item.endpoint] = item
    return tuple(sorted(proofs.values(), key=lambda e: (e.work, e.extra, e.endpoint)))


def best(command, ordered):
    # At every cardinality, the cheapest prefix maximizes information / work.
    choice, total = None, 0
    for size, item in enumerate(ordered, 1):
        total += item.work
        option = Proposal(command, ordered[:size], total)
        if choice and option.rank < choice.rank:
            break  # Nondecreasing marginal work cannot improve this ratio again.
        choice = option
    return choice


def winner(options):
    return max(filter(None, options), key=lambda p: p.rank, default=None)


def compare(before, menu):
    base = {cmd: best(cmd, tuple(t for t in items if not t.extra)) for cmd, items in menu.items()}
    old = winner(base.values())
    expanded = {cmd: best(cmd, items) for cmd, items in menu.items()}
    new = winner(expanded.values())
    # A different command number is not evidence of additional information.
    # Keep the incumbent at equal efficiency, including equal endpoint clones.
    tie = None
    if old and new.command != old.command and new.rank[0] == expanded[old.command].rank[0]:
        tie = new.seal()
        new = expanded[old.command]
    difference = new is not None and (old is None or old.command != new.command)
    witness = []
    if difference:
        target = new.command
        other = winner(p for cmd, p in base.items() if cmd != target)
        # Earlier proposals for the winning action remain free to compete.
        # For any k new groups the first k cheapest dominate every other
        # k-subset. Stop at the first cardinality that outranks all rivals.
        held = tuple(i for i in menu[target] if not i.extra)
        for item in menu[target]:
            if item.extra:
                witness.append(item)
                restored = best(target, tuple(sorted((*held, *witness), key=lambda t: t.work)))
                if other is None or restored.rank[0] > other.rank[0]:
                    break
        require(witness and (other is None or restored.rank[0] > other.rank[0]),
                "unexplained recommendation")
    return dict(without=old.seal() if old else None, with_methods=new.seal() if new else None,
                different=difference, tied_alternative=tie,
                minimum=[item.seal(before) for item in witness],
                unknown=tuple(cmd for cmd, tests in menu.items() if not tests),
                authority=False)


def evidence(ticket, trial, revision, reader):
    before = ticket.before
    for offer in ticket.offers:
        # The surviving table writes once per changed address.
        cost = sum(a != b for a, b in zip(before, offer.endpoint, strict=True))
        if cost:
            yield Evidence(offer.endpoint, ("active", offer.method), offer.program.origins, cost, False)
    rendered = {}
    if trial:
        for entry, (fields, confirmed) in trial.admitted:
            supports = set(entry.roots)
            supports.add(confirmed)
            claim = entry.experience.claim
            for x in claim.samples:
                if x.event <= confirmed:
                    supports.add(x.event)
                    supports.update(x.roots)
            if entry.table not in rendered:
                rendered[entry.table] = materialize(before, entry.table.rows)
            yield Evidence(rendered[entry.table],
                           ("recall", entry.slot, entry.family, fields),
                           tuple(sorted(supports)), len(entry.table.rows), True)
    if revision:
        for test in revision.tests:
            branch = reader.revisions.by_command[ticket.command][test.key]
            if test.candidate != revision.refined or not (test.permission or
                                                         (test.validation and not branch.claim.refuted)):
                continue
            confirmation = test.permission[1] if test.permission else test.validation
            sources = {v for support in branch.proofs.values() for v in support}
            sources.update(e.event for e in branch.claim.samples if e.event <= confirmation)
            yield Evidence(test.candidate, ("reader", test.key, test.permission),
                           tuple(sorted({*sources, *test.roots, confirmation})), len(before), True)


def preview(kernel, reader, history, menu, admitted, *, protected=()):
    """Caller supplies already bound public commands. Never invent a click or a waiver."""
    require(kernel is not None and not kernel.closed and kernel.pending is None, "late advice")
    protected = set(protected)
    options = {}
    for cmd in admitted:
        kernel._check(cmd)
        require(cmd[0] in menu and cmd[0] != 7, "ineligible preview")
        if cmd[0] == 6:
            _, x, y = cmd
            require(kernel.grid.shape == (64, 64) and divmod(y*64+x, 64) == (y, x),
                    "unbound public click")
        if cmd in protected or cmd in options:
            continue
        ticket = kernel.preview(cmd)
        revision = None
        if reader and reader.revisions and (cmd in reader.active or reader.revisions.by_command.get(cmd)):
            revision = reader.preview(ticket)
        trial = history.preview(ticket, revision) if history else None
        options[cmd] = groups(ticket.before, evidence(ticket, trial, revision, reader))
    result = compare(kernel.before, options)
    result.update(event=kernel.event+1, before=sha256(kernel.before).hexdigest(),
                  admitted=tuple(options))
    return result
