"""Independent menu choice and payment totals for fresh, non-coordinate experiments."""
from collections import Counter, defaultdict
from itertools import pairwise

from scripts.v22_operational import digest, require


def select(before, samples, menu):
    """Use only the menu and commands settled in the current continuous prefix."""
    require(not samples or samples[-1].event == before, "disconnected menu history")
    choices = {(a, -1, -1) for a in menu if type(a) is int and 1 <= a <= 5}
    if not choices:
        return None
    commands = [tuple(row.command) for row in samples]
    previous = commands[-1] if commands else None
    paid = Counter(commands)
    pairs = Counter(c for p, c in pairwise(commands) if p == previous)
    offers = sorted([pairs[c], paid[c], list(c)] for c in choices)
    body = dict(version=1, before=before, previous=list(previous) if previous else None,
                command=offers[0][-1], offers=offers, control=False)
    return dict(**body, id=digest(body))


class SelectionTotals:
    """Keep absent questions, absent predictions, and absent observations distinct."""

    def __init__(self):
        self.no_phase = self.with_phase = 0
        self.counts, self.reasons = Counter(), Counter()
        self.cells, self.groups = defaultdict(Counter), defaultdict(Counter)
        self.windows = []

    def record(self, step, result):
        require(step == self.no_phase+self.with_phase+1, "unpaid menu step")
        if result is not None:
            counts = Counter(result["counts"])
            cells = result["cells"]
            require(counts["announced"] > 0 and counts["announced"] == counts["comparable"]+
                    counts["unavailable"]+counts["boundary"]+counts["withdrawn"] and
                    {"raw", "candidate"} <= cells.keys(), "partial projection totals")
            for mode, outcomes in cells.items():
                require(sum(outcomes.values()) == counts["announced"] and
                        outcomes.get("unknown", 0) == counts["unavailable"] and
                        outcomes.get("boundary", 0) == counts["boundary"] and
                        outcomes.get("withdrawn", 0) == counts["withdrawn"], "unbalanced projection payments")
            self.counts.update(counts)
            self.reasons.update(result.get("reasons", {}))
            for mode, outcomes in cells.items():
                self.cells[mode].update(outcomes)
            for mode, outcomes in result.get("groups", {}).items():
                self.groups[mode].update(outcomes)
            self.with_phase += 1
        else:
            self.no_phase += 1
        if (step-1) % 5 == 0:
            self.windows.append(Counter(first=step))
        window = self.windows[-1]
        window["last"] = step
        if result is None:
            window["no_phase"] += 1
            return
        window.update(counts)
        window.update(with_phase=1, fixed=cells["candidate"].get("wrong_right", 0),
                      added=cells["candidate"].get("right_wrong", 0),
                      missing_on_comparable=self.missing(cells["raw"]))

    @staticmethod
    def missing(raw):
        return raw.get("right_missing", 0)+raw.get("wrong_missing", 0)

    def finish(self):
        return dict(no_phase=self.no_phase, with_phase=self.with_phase, counts=dict(self.counts),
                    missing_on_comparable=self.missing(self.cells.get("raw", {})),
                    cells=dict(self.cells), groups=dict(self.groups), reasons=dict(self.reasons), windows=self.windows)
