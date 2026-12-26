"""Finite-set verification by direct indexing. Independent of GAP and the predictor."""

from collections import Counter
from dataclasses import dataclass, field

from tests.bench.v21_unseen_protocol import require


def vectors(text, size=None):
    if text == "-":
        return []
    rows = [tuple(map(int, s.split(":"))) for s in text.split(";")]
    require(size is None or all(len(r) == size for r in rows), "invalid diagram arity")
    return rows


def coordinates(text, frame, width, verify=False):
    rows = vectors(text, 3)
    cells = {(x, y): val for x, y, val in rows}
    require(len(cells) == len(rows) and list(cells) == sorted(cells), "repeated or unsorted cell")
    for (x, y), val in cells.items():
        require(0 <= x < width and 0 <= y * width < len(frame) and 0 <= val <= 255, "bad member")
        require(not verify or frame[y * width + x] == val, "member not on projected prestate")
    return cells


def labels(values):
    atoms = {}
    return [atoms.setdefault(x, len(atoms)+1) for x in values]


def size_of_square(keys):
    return sum(n*n for n in Counter(keys).values())


MEASURES = ("diagrams", "quotients", "product", "pullback", "equalizer", "request_bytes")


@dataclass
class Account:
    logical: Counter = field(default_factory=Counter)
    physical: Counter = field(default_factory=Counter)
    answers: set = field(default_factory=set)
    events: Counter = field(default_factory=Counter)

    def add(self, a, x, b, y, pull, equal, quotient=False):
        require(len(a) == len(x) <= 32 and len(b) == len(y) <= 32 and len(a)+len(b) > 0,
                "unsupported tile")
        lines = [(int(quotient)+1, len(a), len(b)), a, x]
        if not quotient:
            lines.extend((b, y))
        request = "".join(" ".join(map(str, line))+"\n" for line in lines)
        cost = dict(zip(MEASURES, (1, int(quotient), len(a)*len(b), pull, equal, len(request)), strict=True))
        self.logical.update(cost)
        if request not in self.answers:
            self.physical.update(cost)
            if len(self.answers) < 4096:
                self.answers.add(request)

    def reconcile(self, folder):
        records = (folder / "stderr.log").read_text().splitlines()
        versions = [line.removeprefix("conditions ready ") for line in records if line.startswith("conditions ready ")]
        require(len(versions) == 1 and "ready " + versions[0] in records, "GAP version mismatch")
        work = [list(map(int, line.split()[1:])) for line in records if line.startswith("condition_work ")]
        expected = [c[k] for c in (self.logical, self.physical) for k in MEASURES]
        require(len(work) == 1 and work[0][:-1] == expected and work[0][-1] > 0, "CAP accounting mismatch")
        return dict(logical=self.logical, physical=self.physical, events=self.events,
                    versions=versions[0], wait_ns=work[0][-1])


def projection(account, kind, left, right, claims):
    keys = sorted(left.keys() | right.keys())
    require(keys and len(claims) == (len(keys)+31)//32 and left, "incomplete tiled projection")
    verdict = True
    for n, claim in enumerate(claims):
        tile = keys[n*32:(n+1)*32]
        a = [i for i, point in enumerate(tile, 1) if point in left]
        b = [i for i, point in enumerate(tile, 1) if point in right]
        atoms = {}
        for key in tile:
            for bank in (left, right):
                if key in bank:
                    atoms.setdefault(bank[key], len(atoms)+1)
        x = [atoms[left[tile[i-1]]] for i in a]
        y = [atoms[right[tile[i-1]]] for i in b]
        common = [p for p in tile if p in left and p in right]
        equal = sum(left[p] == right[p] for p in common)
        account.add(a, x, b, y, len(common), equal)
        require(claim == (len(a), len(b), len(common), equal), "incorrect projection cardinality")
        verdict &= equal == len(tile)
    require(verdict == (left == right), "bad projection decision")
    account.events[kind + ("_yes" if verdict else "_no")] += 1
    return verdict


def quotient(account, kind, observations, proposal, claim):
    require(observations and all(i > 0 and g in (1, 2) and r > 0 for i, g, r in observations),
            "invalid observation")
    require([e for e, _, _ in observations] == sorted({e for e, _, _ in observations}), "duplicate readings")
    atoms = list(dict.fromkeys((g, y) for _, g, y in observations))
    keys = [g for g, _ in atoms]
    results = labels(y for _, y in atoms)
    outcomes = []
    # A row is in the same quotient class exactly when it has the
    # same condition and answer. Counts retain the actual atom domain.
    for grouping in ([1]*len(keys), keys):
        joint = list(zip(grouping, results, strict=True))
        pull = size_of_square(grouping)
        equal = size_of_square(joint)
        account.add(grouping, results, grouping, results, pull, equal, True)
        outcomes.extend((pull, equal, len(set(joint))))
    selected = {r for _, g, r in observations if g == 1}
    verdict = selected == {proposal}
    outcomes.extend((len(selected), int(verdict)))
    require(tuple(outcomes) == claim, "incorrect empirical quotient")
    account.events[kind + ("_yes" if verdict else "_no")] += 1
    account.events["atoms"] += len(atoms)
    account.events["empirical" if not kind.startswith("period_") else "hypothetical"] += len(observations)
    account.events["ambiguous"] += len(selected) > 1
    account.events["refined_unique"] += len(selected) == 1 and len(set(results)) > 1
    account.events["uncovered"] += not selected
    return verdict
