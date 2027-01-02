"""Share a write calculation, never the authorization or the credit of its users."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256

from scripts.v22_failure_algebra import require
from scripts.v22_relational_learner import Descent, generalize


def writes(grid, table):
    """Return the guarded partial map or reject the entire table."""
    result = {}
    for (old, new, _), point in table:
        site = grid.indices.get(point)
        if site is None or site in result or old == new:
            return None
        result[site] = old, new
    return tuple((i, *result[i]) for i in sorted(result))


def materialize(before, rows):
    answer = bytearray(before)
    for site, old, new in rows:
        require(answer[site] == old, "stale or conflicting recalled edits")
        answer[site] = new
    return bytes(answer)


def trace(rows):
    # The address read by the guard and the address written are the same
    # variable. Anti-unification must retain this alias.
    return tuple(("emit", ("eq", ("read_at", ("lit", i)), ("lit", old)),
                  ("put", ("lit", i), ("lit", new))) for i, old, new in rows)


def specialize(pattern, rows):
    """Match a typed trace, re-bind its holes and replay the complete write."""
    if len(pattern) != len(rows):
        return None
    bound = {}

    def match(term, value):
        return (term[1] == value if term[0] == "lit" else
                term[0] == "bind" and bound.setdefault(term[1], value) == value)

    for (_, (_, (_, read), test), (_, write, output)), (i, old, new) in zip(pattern, rows, strict=True):
        if not (match(read, i) and match(test, old) and match(write, i) and match(output, new)):
            return None
    return tuple(bound[i] for i in range(len(bound)))


def expand(pattern, bindings):
    def value(term):
        return term[1] if term[0] == "lit" else bindings[term[1]]

    rows = []
    for emit, (check, (get, read), test), (put, write, output) in pattern:
        require((emit, check, get, put) == ("emit", "eq", "read_at", "put")
                and value(read) == value(write), "unbound guard")
        rows.append((value(write), value(test), value(output)))
    return tuple(rows)


@dataclass(frozen=True)
class Template:
    body: tuple
    roots: tuple
    learned: int

    def bind(self, rows):
        values = specialize(self.body, rows)
        if values is None:
            return None
        require(expand(self.body, values) == rows, "template changed a guarded write")
        return values


class Extraction:
    """Only independent successful computations can teach a new trace."""
    def __init__(self):
        self.examples = {}
        self.templates = {}
        self.meter = Counter()

    def observe(self, family, rows, roots, event):
        key = family, len(rows)
        if key in self.templates:
            return
        require(roots and max(roots) < event, "future template support")
        source = frozenset((*roots, event))
        if key not in self.examples:
            self.examples[key] = rows, source
            return
        left, earlier = self.examples[key]
        if not earlier.isdisjoint(source):
            self.meter["overlap"] += 1
            return
        if left == rows:
            self.meter["constant"] += 1
            return
        body = generalize(trace(left), trace(rows))
        result = Template(body, tuple(sorted(earlier | source)), event)
        require(result.bind(left) and result.bind(rows), "empty or non-reconstructing generalization")
        self.templates[key] = result
        self.meter["extracted"] += 1

    def forget(self, event):
        for bank in (self.templates, self.examples):
            for key, value in tuple(bank.items()):
                if event in (value.roots if isinstance(value, Template) else value[1]):
                    del bank[key]


@dataclass(eq=False, slots=True)
class Table:
    number: int
    rows: tuple
    token: str
    users: int = 0
    miss: int | None = None
    scanned: int = 0
    updates: int = 0
    hits: int = 0
    witness: tuple | None = None
    valid_at: int = -1


class GuardIndex:
    """Incidence index for the predicate before[address] == required_old."""
    def __init__(self, initial, verify, *, incremental=True):
        require(type(incremental) is bool or incremental == "witness", "unknown guard policy")
        self.before = initial
        self.version = 0
        self.native = Descent(verify)
        self.incremental = incremental
        self.tables = {}
        self.subscribers = defaultdict(set)
        self.meter = Counter()
        self.generated = Extraction()
        self.sequence = 0

    def add(self, rows):
        require(rows, "empty edit source")
        saved = self.tables.get(rows)
        if saved is None:
            sites = [i for i, _, _ in rows]
            require(sites == sorted(set(sites)) and 0 <= sites[0] and sites[-1] < len(self.before)
                    and all(0 <= a < 256 and 0 <= b < 256 and a != b for _, a, b in rows),
                    "invalid guarded map")
            values = [(a, b) for _, a, b in rows]
            require(self.native.check(sites, values, self.meter) is None, "ambiguous guard")
            self.sequence += 1
            saved = Table(self.sequence, rows, sha256(repr(rows).encode()).hexdigest())
            self.tables[rows] = saved
        else:
            # Interning uses exact row equality. Verify descent on a fibre
            # with both proofs before sharing it. Neither proof is discarded.
            require(self.native.check((saved.number, saved.number), (saved.rows, rows),
                                      self.meter) is None, "non-equivalent alias")
            self.meter["aliases"] += 1
        saved.users += 1
        return saved

    def drop(self, table):
        require(self.tables.get(table.rows) is table and table.users > 0, "stale source release")
        table.users -= 1
        if not table.users:
            self._detach(table)
            del self.tables[table.rows]
            self.meter["retired"] += 1

    def _detach(self, table):
        if table.miss is not None:
            for i, old, _ in table.rows:
                bucket = self.subscribers[i, old]
                bucket.remove(table)
                if not bucket:
                    del self.subscribers[i, old]
            self.meter["unsubscribed_rows"] += len(table.rows)
            table.miss = None

    def _materialize(self, table):
        table.miss = 0
        for i, old, _ in table.rows:
            self.subscribers[i, old].add(table)
            table.miss += self.before[i] != old
        self.meter["subscribed_rows"] += len(table.rows)
        self.meter["materialized"] += 1

    def test(self, table, *, commit, cache):
        """Read-only previews never warm a plan, update counters or create slots."""
        require(table.users > 0, "unbound plan")
        if commit:
            self.meter["requests"] += 1
        if self.incremental and table in cache:
            if commit:
                self.meter["coalesced"] += 1
            return cache[table]
        if self.incremental == "witness" and table.valid_at == self.version:
            ok = True
            if commit:
                self.meter["unchanged_hits"] += 1
        elif table.miss is not None:
            ok = table.miss == 0
            if commit:
                table.hits += 1
                self.meter["index_lookups"] += 1
        elif (self.incremental and table.witness is not None and
              self.before[table.witness[0]] != table.witness[1]):
            # The counterexample proves failure of this conjunction on the
            # new image too. A changed witness reopens the complete check.
            ok = False
            if commit:
                self.meter["comparisons"] += 1
                self.meter["counterexample_hits"] += 1
        else:
            visited = 0
            ok = True
            if commit and self.incremental and table.witness is not None:
                self.meter["comparisons"] += 1
                table.witness = None
            for i, old, _ in table.rows:
                visited += 1
                if self.before[i] != old:
                    ok = False
                    if commit and self.incremental and visited > 1:
                        table.witness = i, old
                    break
            if commit:
                self.meter["scans"] += 1
                self.meter["comparisons"] += visited
                table.scanned += visited
                # A one-cell guard is already cheaper than an indexed lookup.
                if self.incremental == "witness" and ok:
                    table.valid_at = self.version
                if (self.incremental is True and len(table.rows) > 1
                        and table.scanned > 2 * len(table.rows) + table.updates):
                    self._materialize(table)
        if self.incremental:
            cache[table] = ok
        return ok

    def advance(self, after, changes):
        require(len(after) == len(self.before), "changed binding")
        require(materialize(self.before, changes) == after and
                all(changes[k-1][0] < changes[k][0] for k in range(1, len(changes))),
                "incomplete guard delta")
        if changes:
            self.version += 1
        dirty = set()
        for site, old, new in changes:
            require(self.before[site] == old != new == after[site], "unbound guard delta")
            if not self.subscribers:
                continue
            self.meter["dependency_reads"] += 2
            for value, amount in ((old, 1), (new, -1)):
                for table in self.subscribers.get((site, value), ()):
                    table.miss += amount
                    table.updates += 1
                    dirty.add(table)
                    self.meter["updates"] += 1
        for table in dirty:
            require(0 <= table.miss <= len(table.rows), "invalid incremental count")
            if table.updates > table.scanned + table.hits * len(table.rows):
                self._detach(table)
                table.scanned = 0
                self.meter["too_costly"] += 1
        self.before = after

    def verify(self):
        """Independent, exhaustive oracle used by replay and withdrawal tests."""
        for table in self.tables.values():
            if table.valid_at == self.version:
                require(all(self.before[i] == old for i, old, _ in table.rows),
                        "cached verification crossed an edit")
            if table.miss is not None:
                require(table.miss == sum(self.before[i] != old for i, old, _ in table.rows),
                        "guard counter differs from direct check")
                require(all(table in self.subscribers.get((i, old), ()) for i, old, _ in table.rows),
                        "missing guard dependency")
        for key, bucket in self.subscribers.items():
            require(bucket and all(t.miss is not None and self.tables[t.rows] is t
                                   and any((i, old) == key for i, old, _ in t.rows) for t in bucket),
                    "unbound guard subscriber")
