"""Derive partial reads and common selectors from paid endpoint failures.

This is a second, separately scored use of the frozen programs. Nothing
here can choose a command, promote a shadow teacher or access a game.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
import json

from scripts.v22_failure_algebra import indices, require
from scripts.v22_relational_learner import Descent
from scripts.v22_view_construction import equality_shape, project, subsets


def digest(value):
    return sha256(json.dumps(value, separators=(",", ":")).encode()).hexdigest()


def bits(values):
    result = defaultdict(int)
    for i, value in enumerate(values):
        result[value] |= 1 << i
    return result


class Positions:
    """Union of actual observed positions, with an occurrence for each edge."""
    def __init__(self, grid):
        self.grid = grid
        self.axis = [bits(axis) for axis in zip(*grid.keys, strict=True)]
        self.past = defaultdict(int)
        self.witness = {}
        self.last = {}
        self.current = {}
        self.event = 0
        self.prefix = None
        self.columns = {}
        self.partitions = {}

    def open(self, ticket):
        require(ticket.event == self.event + 1, "nonconsecutive source prefix")
        if self.prefix is not None:
            for value, mask in self.current.items():
                self.past[value] |= mask
                previous = self.last.get(value, 0)
                # A stable occurrence can keep its prior witness.
                for site in indices(mask & ~previous):
                    self.witness[value, site] = self.event-1
            self.last = self.current
        self.prefix = ticket.before
        self.event = ticket.event
        self.current = bits(ticket.before)
        self.columns.clear()

    def fibre(self, point, dropped):
        mask = self.grid.universe
        for dim, x in enumerate(point, 1):
            if dim not in dropped:
                mask &= self.axis[dim-1][x]
        return mask

    def minima(self, site, wanted):
        """Dimension 0 is time. Other dimensions are exactly the key fields."""
        point = self.grid.keys[site]
        minima = {}
        for dropped in subsets(len(point)+1):
            if any(set(old).issubset(dropped) for old in minima):
                continue
            past = 0 in dropped
            domain = self.past if past else self.current
            support = domain.get(wanted, 0) & self.fibre(point, dropped)
            if support:
                first = (support & -support).bit_length()-1
                event = self.witness[wanted, first] if past else self.event-1
                minima[dropped] = (event, first, support.bit_count())
        return minima

    def read(self, dropped):
        """A projection may copy the unique other value in a fibre.

        Arbitrary ties, absent values and undefined positions do not
        yield constants. Several target positions may use the same source.
        """
        if dropped in self.columns:
            return self.columns[dropped]
        domain = self.past if 0 in dropped else self.current
        spatial = tuple(i for i in dropped if i)
        if spatial and spatial not in self.partitions:
            # Every observed point has exactly one fibre. Compute these
            # once per spatial projection, independently of time or colour.
            parts = []
            left = self.grid.universe
            while left:
                point = self.grid.keys[(left & -left).bit_length()-1]
                part = self.fibre(point, spatial)
                parts.append(part)
                left &= ~part
            self.partitions[spatial] = tuple(parts)
        # Each value votes at every site whose fibre contains it, except
        # sites that already have it. Remove ALL ties before writing.
        occupied = ambiguous = 0
        options = {}
        for value, support in domain.items():
            mask = support
            if spatial and support:
                for part in self.partitions[spatial]:
                    if part & support:
                        mask |= part
            mask &= ~self.current.get(value, 0)
            if mask:
                ambiguous |= occupied & mask
                occupied |= mask
                options[value] = mask
        column = [None] * len(self.prefix)
        for value, mask in options.items():
            for site in indices(mask & ~ambiguous):
                column[site] = value
        self.columns[dropped] = tuple(column)
        return self.columns[dropped]


def obstruction(rows, universe):
    """Deletion-minimal conflict among individually supported requirements."""
    common, kept = universe, []
    for site, support in rows:
        if support and common & support != common:
            kept.append((site, support))
            common &= support
            if not common:
                break
    if common:
        return ()
    suffix = [universe]
    for _, mask in reversed(kept):
        suffix.append(suffix[-1] & mask)
    core, prior = [], universe
    for (site, mask), later in zip(kept, reversed(suffix[:-1]), strict=True):
        if prior & later:
            core.append((site, mask))
            prior &= mask
    require(not prior, "lost joint obstruction")
    return tuple(core)


def blocked(row):
    # The first column is a total public input.
    return row.count(row[0]) + row.count(None) == len(row)


@lru_cache(maxsize=2048)
def pattern(row):
    # Unknown columns cannot be treated like any other opaque value.
    return equality_shape(row), tuple(i for i, v in enumerate(row) if v is None)


def relevant(grid, columns):
    for site, row in enumerate(zip(*columns, strict=True)):
        if not blocked(row):
            yield site, (*grid.keys[site], pattern(row)), row


def supports(row, wanted):
    return sum(1 << i for i, value in enumerate(row) if value == wanted)


@dataclass(frozen=True)
class Selector:
    fields: tuple
    mapping: tuple

    def emit(self, grid, columns):
        return self.evaluate(columns[0], relevant(grid, columns))

    def evaluate(self, before, rows):
        result = bytearray(before)
        program = dict(self.mapping)
        for site, facts, row in rows:
            key = project(facts, self.fields)
            choices = program.get(key)
            if not choices:
                return None
            proposed = {row[i] for i in indices(choices) if row[i] is not None}
            if len(proposed) != 1:
                return None
            result[site] = proposed.pop()
        return bytes(result)


def select(grid, columns, after, native, meter):
    """Find all incomparable minimal keys, retaining every shared source."""
    rows, active = [], []
    for site, row in enumerate(zip(*columns, strict=True)):
        if blocked(row):
            if row[0] != after[site]:
                return ()
            continue
        available = supports(row, after[site])
        if not available:
            return ()
        facts = (*grid.keys[site], pattern(row))
        active.append((site, facts, row))
        rows.append((facts, available, site))
    if not rows:
        return ()
    programs = []
    for fields in subsets(len(grid.shape)+1):
        if any(set(p.fields).issubset(fields) for p in programs):
            continue
        groups, keys = {}, []
        for key, allowed, _ in rows:
            value = project(key, fields)
            keys.append(value)
            groups[value] = groups.get(value, allowed) & allowed
            if not groups[value]:
                break
        else:
            choices = [groups[key] for key in keys]
            require(native.check(keys, choices, meter) is None, "invalid common section")
            # Repeated images are legal. All write witnesses at an address
            # must agree, including protected sites outside the changed set.
            addresses, values = [], []
            for (_, _, site), mask in zip(rows, choices, strict=True):
                for col in indices(mask):
                    addresses.append(site)
                    values.append(columns[col][site])
            require(native.check(addresses, values, meter) is None, "conflicting writes")
            candidate = Selector(fields, tuple(groups.items()))
            require(candidate.evaluate(columns[0], active) == after, "selector changed a protected value")
            programs.append(candidate)
    return tuple(programs)


def forecast_columns(ticket):
    columns = {("before",): ticket.before}
    for offer in ticket.offers:
        key = ("proposal", offer.method)
        require(key not in columns or columns[key] == offer.endpoint, "ambiguous proposal")
        columns[key] = offer.endpoint
    return columns


@dataclass(frozen=True)
class Repair:
    slots: tuple
    selectors: tuple

    def data(self):
        return self.slots, tuple((p.fields, p.mapping) for p in self.selectors)

    def emit(self, ticket, positions):
        current = forecast_columns(ticket)
        columns = []
        for slot in self.slots:
            if slot[0] == "read":
                columns.append(positions.read(slot[1]))
            elif slot in current:
                columns.append(current[slot])
            else:
                return None
        if len(self.selectors) == 1:
            return self.selectors[0].emit(positions.grid, columns)
        rows = tuple(relevant(positions.grid, columns))
        results = {p.evaluate(columns[0], rows) for p in self.selectors}
        results.discard(None)
        return results.pop() if len(results) == 1 else None


def discover(ticket, after, positions, native, meter):
    """Targets are only training constraints. Only the resulting operator travels."""
    require(positions.event == ticket.event and positions.prefix == ticket.before,
            "foreign preimage")
    columns = forecast_columns(ticket)
    if after in columns.values():
        return None, {"covered": True}
    missing, restrictions, alternatives = [], [], set()
    for site, row in enumerate(zip(*columns.values(), strict=True)):
        if blocked(row):
            if row[0] == after[site]:
                continue
            allowed = 0
        else:
            allowed = supports(row, after[site])
        if not allowed:
            reads = positions.minima(site, after[site])
            missing.append((site, tuple(reads.items())))
            alternatives.update(reads)
        else:
            restrictions.append((site, allowed))
    core = obstruction(restrictions, (1 << len(columns))-1)
    gaps = tuple(i for i, reads in missing if not reads)
    info = dict(missing=missing, joint=core, absent=gaps)
    require(missing or core, "unexplained paid obligation")
    meter.update(missing_sites=len(missing), conflict_rows=len(core), absent=len(gaps))
    if gaps:
        meter["need_new_value"] += 1
        return None, info
    unresolved = {i for i, _ in missing}
    for mask in sorted(alternatives):
        column = positions.read(mask)
        covered = {i for i, _ in missing if column[i] == after[i]}
        if covered:
            columns["read", mask] = column
            unresolved.difference_update(covered)
    if unresolved:
        info["ambiguous"] = sorted(unresolved)
        meter["need_distinction"] += 1
        return None, info
    rules = select(positions.grid, tuple(columns.values()), after, native, meter)
    if not rules:
        meter["no_selector"] += 1
        return None, info
    repair = Repair(tuple(columns), rules)
    require(repair.emit(ticket, positions) == after, "training reconstruction")
    meter["generated"] += 1
    return repair, info

@dataclass
class Supported:
    rule: Repair
    key: str
    proofs: dict
    validated: int | None = None


@dataclass(frozen=True)
class Prediction:
    ticket: object
    rule: str | None
    candidate: bytes | None
    use: bool
    dependencies: tuple
    validation: int | None

    @property
    def answer(self):
        return self.candidate if self.use else self.ticket.answer

    def seal(self):
        return dict(source=self.rule, training=self.dependencies, validation=self.validation,
                    candidate=None if self.candidate is None else sha256(self.candidate).hexdigest(),
                    use=self.use, answer=sha256(self.answer).hexdigest(),
                    without=sha256(self.ticket.answer).hexdigest())


class SourceLearning:
    """A prospective comparison to the unchanged generator on this command.

    A successful fit has no authority on the next input. Independent
    support is necessary to choose it. An observed contradiction defeats
    that rule in this command scope, even on repeated input.
    """
    def __init__(self, grid, verify):
        self.positions = Positions(grid)
        self.native = Descent(verify)
        self.meter = Counter()
        self.active = {}
        self.rejected = set()
        self.pending = None

    def issue(self, ticket):
        require(self.pending is None, "unpaid source experiment")
        self.positions.open(ticket)
        known = self.active.get(ticket.command)
        candidate, proof, checked, key = None, (), None, None
        if known:
            key = known.key
            candidate = known.rule.emit(ticket, self.positions)
            proof = tuple(sorted(known.proofs.items()))
            checked = known.validated
            require(all(root < ticket.event and max(sources) < ticket.event for root, sources in proof),
                    "future repair")
        use = candidate is not None and checked is not None
        self.pending = Prediction(ticket, key, candidate, use, proof, checked)
        return self.pending

    def withdraw(self, event):
        """Invalidate a proof path without treating the hypothesis as refuted."""
        require(self.pending is None, "withdrawal during dispatch")
        for command, supported in tuple(self.active.items()):
            for root, sources in tuple(supported.proofs.items()):
                if event in sources:
                    del supported.proofs[root]
            if not supported.proofs:
                del self.active[command]
            elif event == supported.validated:
                supported.validated = None

    def settle(self, prediction, after, novel):
        require(prediction is self.pending and prediction is not None, "unbound source outcome")
        ticket = prediction.ticket
        require(after is None or (type(after) is bytes and len(after) == len(ticket.before)
                                  and ticket.command[0] != 7), "invalid endpoint")
        self.pending = None
        if after is None:
            return dict(status="boundary")
        command, baseline = ticket.command, ticket.answer
        known = self.active.get(command)
        self.native.new.clear()
        correct, other = prediction.answer == after, baseline == after
        net = int(correct)-int(other)
        status = dict(correct=correct, without=other, net=net, use=prediction.use)
        self.meter.update(comparable=1, used=int(prediction.use), gained=int(net > 0), lost=int(net < 0))
        if known and prediction.candidate is not None:
            self.meter["tested"] += 1
            status["candidate_right"] = prediction.candidate == after
            if prediction.candidate != after:
                self.rejected.add((command, known.key))
                del self.active[command]
                status["refuted"] = known.key
                self.meter["refuted"] += 1
            elif novel and not other and known.validated is None:
                known.validated = ticket.event
                status["validated"] = known.key
                self.meter["validated"] += 1
        if not other:
            candidate, evidence = discover(ticket, after, self.positions, self.native, self.meter)
            status["demand"] = evidence
            if candidate:
                key = digest(candidate.data())
                # A proof can only use observations already paid at fit time.
                inputs = {ticket.event, ticket.event-1}
                for offer in ticket.offers:
                    inputs.update(offer.program.origins)
                if any(slot[0] == "read" and 0 in slot[1] for slot in candidate.slots):
                    inputs.update(self.positions.witness.values())
                known = self.active.get(command)
                if (command, key) in self.rejected:
                    status["blocked"] = key
                elif known is None or known.key == key or known.validated is None:
                    if known is None or known.key != key:
                        known = Supported(candidate, key, {})
                        self.active[command] = known
                        status["definition"] = candidate.data()
                    known.proofs[ticket.event] = tuple(sorted(inputs))
                    status.update(generated=key, inputs=known.proofs[ticket.event])
        if self.native.new:
            status["proofs"] = tuple(self.native.new)
        return status
