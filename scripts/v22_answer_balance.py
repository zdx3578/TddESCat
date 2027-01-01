"""Paired predictions on a fixed population. None denotes abstention only."""
from collections import Counter, defaultdict

LABELS = ("right", "wrong", "unknown")
CELLS = tuple(a + "_to_" + b for a in LABELS for b in LABELS)


def verdict(value, actual):
    if actual is None:
        raise ValueError("missing observations cannot score as abstentions")
    return "unknown" if value is None else "right" if value == actual else "wrong"


def compare(old, new, actual):
    return verdict(old, actual) + "_to_" + verdict(new, actual)


def counts(cells):
    if not cells.keys() <= set(CELLS) or any(type(v) is not int or v < 0 for v in cells.values()):
        raise ValueError("invalid outcome table")
    c = Counter(cells)
    prior = {a: sum(c[a + "_to_" + b] for b in LABELS) for a in LABELS}
    after = {b: sum(c[a + "_to_" + b] for a in LABELS) for b in LABELS}
    net = after["right"] - prior["right"]
    return dict(opportunities=sum(c.values()), original=prior, candidate=after,
                changes={k: c[k] for k in CELLS},
                joint=sum(c[a + "_to_" + b] for a in LABELS[:2] for b in LABELS[:2]),
                net_correct=net, net_errors=after["wrong"] - prior["wrong"],
                net_coverage=prior["unknown"] - after["unknown"])


class Balance:
    def __init__(self):
        self.groups = defaultdict(Counter)

    def record(self, group, old, new, actual):
        self.groups[group][compare(old, new, actual)] += 1

    def summarize(self, costs=None):
        overall = sum(self.groups.values(), Counter())
        table = counts(overall)
        rows = {name: counts(c) for name, c in sorted(self.groups.items())}
        top = max(rows, key=lambda k: rows[k]["net_correct"], default=None)
        without = counts(overall - self.groups[top]) if top is not None else None
        blockers = []
        if table["net_correct"] < 0:
            blockers.append("lost_correct")
        if table["net_errors"] > 0:
            blockers.append("more_errors")
        if table["net_coverage"] < 0:
            blockers.append("less_coverage")
        if without is None or without["net_correct"] <= 0:
            blockers.append("no_gain_without_largest")
        if costs is None:
            blockers.append("unmeasured_cost")
        elif (set(costs) != {"original_ns", "candidate_ns"} or
              any(type(v) is not int or v < 0 for v in costs.values())):
            raise ValueError("cost requires paired, non-overlapping elapsed times")
        return dict(all=table, groups=rows, largest=top, without_largest=without,
                    costs=costs, limitations=blockers, automatic_promotion=False)
