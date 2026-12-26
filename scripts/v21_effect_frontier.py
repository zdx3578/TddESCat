"""Minimal differences between visible instances, independent of game identity."""
from collections import Counter
from dataclasses import dataclass

from scripts.v21_dimension_program import encode, require


def positions(bits):
    while bits:
        low = bits & -bits
        yield low.bit_length() - 1
        bits ^= low


@dataclass(frozen=True)
class Neighbourhood:
    """One minimal set of differences, including all witnesses sharing that set."""
    different: tuple
    records: int


class Frontier:
    """A key is for provenance and exclusion only, never an input to similarity."""

    def __init__(self):
        self.labels = []
        self.ordinal = {}
        self.items = {}
        self.present = {}
        self.postings = {}
        self.active = 0
        self.work = Counter()

    def _remove(self, i):
        keep = ~(1 << i)
        for key, value in self.items.pop(i, {}).items():
            self.present[key] &= keep
            table = self.postings[key]
            table[value] &= keep
            if not table[value]:
                del table[value]
        self.active &= keep

    def discard(self, label):
        if label in self.ordinal:
            self._remove(self.ordinal[label])

    def put(self, label, values):
        """Replace a binding atomically. A missing dimension is never an equality."""
        fields = {k: encode(v) for k, v in values.items() if v is not None}
        if label not in self.ordinal:
            self.ordinal[label] = len(self.labels)
            self.labels.append(label)
        i = self.ordinal[label]
        bit = 1 << i
        if self.items.get(i) == fields:
            return bit
        self._remove(i)
        self.items[i] = fields
        for key, value in fields.items():
            self.present[key] = self.present.get(key, 0) | bit
            table = self.postings.setdefault(key, {})
            table[value] = table.get(value, 0) | bit
        self.active |= bit
        self.work["updates"] += 1
        return bit

    def refresh(self, library, keys, **options):
        """Synchronize with the transaction after a projection, withdrawal or restoration."""
        before = self.active
        visited = 0
        for label, values in library.vectors(keys, **options):
            visited |= self.put(label, values)
        for i in positions(before & ~visited):
            self._remove(i)
        return dict(live=visited.bit_count(), lost=(before & ~visited).bit_count(),
                    added=(visited & ~before).bit_count())

    def witnesses(self, mask):
        return tuple(self.labels[i] for i in positions(mask & self.active))

    def matching(self, key, value):
        return self.postings.get(key, {}).get(encode(value), 0)

    def at(self, label, *, eligible=None):
        i = self.ordinal[label]
        mask = self.active if eligible is None else self.active & eligible
        return self._search(self.items[i], mask & ~(1 << i))

    def query(self, values, *, eligible=None):
        fields = {k: encode(v) for k, v in values.items() if v is not None}
        return self._search(fields, self.active if eligible is None else self.active & eligible)

    def _search(self, fields, eligible):
        require(fields, "empty comparison")
        self.work["queries"] += 1
        self.work["scoped"] += eligible.bit_count()
        tests = []
        for k, v in fields.items():
            eligible &= self.present.get(k, 0)
            if not eligible:
                return ()
            tests.append((k, self.postings[k].get(v, 0)))
        self.work["complete"] += eligible.bit_count()
        result = []
        while eligible:
            # Any maximal set of jointly attainable equalities is sufficient
            # to produce one inclusion minimum. A greedy pass finds one.
            tier = dominated = eligible
            missing = []
            for key, equal in tests:
                common = tier & equal
                if common:
                    tier = common
                else:
                    missing.append(key)
                    dominated &= ~equal
            result.append(Neighbourhood(tuple(missing), tier))
            self.work["tests"] += len(tests)
            self.work["classes"] += 1
            self.work["witnesses"] += tier.bit_count()
            # Remove all and only supersets of this difference set, including
            # the complete tie class just returned. No quadratic pair table.
            eligible &= ~dominated
        return tuple(result)


def readers(catalog, *, settled):
    """The same expression graph over two time-typed sets of input ports."""
    prefix = "settled_" if settled else "proposed_"
    inputs = {k: catalog.port(prefix+k) for k in (
        "origin", "offset", "members", "substrate", "content", "pitch",
        "old_port", "new_port", "menu_size", "capacity", "previous_edit_count")}
    direction = catalog.combine(prefix+"heading", "primitive_direction", inputs["offset"])
    operations = {
        "direction": direction,
        "stride": catalog.combine(prefix+"stride", "step_count", inputs["offset"]),
        "size": catalog.combine(prefix+"size", "member_count", inputs["members"]),
        "along": catalog.combine(prefix+"along", "along_extent", inputs["members"], direction),
        "across": catalog.combine(prefix+"across", "across_extent", inputs["members"], direction),
    }
    return inputs, operations


def describe(catalog, definitions, fields, *, settled):
    prefix = "settled_" if settled else "proposed_"
    evaluation = catalog.bind({prefix+k: v for k, v in fields.items()})
    use, time = ("recall", "final") if settled else ("predict", "before")
    return {name: evaluation.get(key, use, time).value for name, key in definitions.items()}
