"""Extract a cheaper existence test from repeated selector construction."""
from collections import Counter
from dataclasses import dataclass

from scripts.v22_failure_algebra import require
from scripts.v22_relational_learner import Descent
from scripts.v22_view_construction import project, subsets


def projections(grid):
    # One equality-pattern field follows the address fields.
    return subsets(len(grid.shape) + 1)


@dataclass(frozen=True)
class Run:
    event: int
    roots: frozenset
    fields: tuple
    checked: int


@dataclass(frozen=True)
class Section:
    """A reachable projection is injective on the complete public address space."""
    fields: tuple
    runs: tuple

    @property
    def roots(self):
        return tuple(sorted(set().union(*(r.roots for r in self.runs))))

    def reduce(self, columns, after, meter):
        """Decide exactly the same deletions, in the same order, as re-synthesis.

        Necessity: a changed address has to read its target somewhere.
        Sufficiency: the unchanged addresses have column zero, including all
        protected cells. An injective permitted key gives independent choices
        on the other addresses. Search skipping that key already has a solution.
        Rebuild the actual minimal selectors once, after deciding existence.
        """
        before, *rest = columns.values()
        require(next(iter(columns)) == ("before",) and before != after and
                all(len(column) == len(after) for column in columns.values()), "wrong section target")
        rows = []
        for site, (old, new) in enumerate(zip(before, after, strict=True)):
            if old != new:
                mask = sum(1 << i for i, col in enumerate(rest) if col[site] == new)
                if not mask:
                    meter["no_cover"] += 1
                    return None, ((-1, site),)
                rows.append((site, mask))
        meter["address_tests"] += len(after)
        meter["read_tests"] += len(rows) * len(rest)
        keep = (1 << len(rest)) - 1
        cuts = []
        for index in reversed(range(len(rest))):
            trial = keep ^ (1 << index)
            for site, support in rows:
                meter["intersections"] += 1
                if not trial & support:
                    cuts.append((index, site))
                    break
            else:
                keep = trial
        meter.update(calls=1, deletions=len(rest), removed=len(rest)-len(cuts))
        slots = tuple(columns)
        selected = {slot: columns[slot] for j, slot in enumerate(slots) if not j or keep & (1 << (j-1))}
        return selected, tuple(cuts)


class ProjectionLearner:
    """Only materialize after reuse, independent support and measured verification work."""
    def __init__(self, grid, verify):
        self.grid = grid
        self.native = Descent(verify)
        self.samples = []
        self.section = None
        self.meter = Counter()
        self.last = None

    def observe(self, event, roots, repair, checked):
        if self.section or checked <= 0:
            return
        require(event in roots and max(roots) == event, "unbound selector trace")
        trial = Run(event, frozenset(roots), tuple(s.fields for s in repair.selectors), checked)
        other = next((r for r in self.samples if r.roots.isdisjoint(trial.roots)), None)
        self.samples.append(trial)
        if other is None:
            self.meter["no_disjoint_pair"] += 1
            return
        if sum(r.checked for r in self.samples) <= len(self.grid.keys):
            self.meter["below_build_cost"] += 1
            return
        # Only keys available to the real constructor are admissible. Retain
        # the observed address dimensions first, then refine until injective.
        known = {i for r in (other, trial) for fields in r.fields for i in fields
                 if i < len(self.grid.shape)}
        for fields in projections(self.grid):
            if not known.issubset(fields) or len(self.grid.shape) in fields:
                continue
            keys = [project(key, fields) for key in self.grid.keys]
            if self.native.check(keys, self.grid.keys, self.meter) is None:
                self.section = Section(fields, (other, trial))
                self.meter["materialized"] += 1
                return
        self.meter["no_injective_projection"] += 1

    def apply(self, event, columns, after):
        program = self.section
        require(program is not None and max(program.roots) < event, "unpaid section")
        selected, cuts = program.reduce(columns, after, self.meter)
        self.last = dict(roots=program.roots, fields=program.fields, cuts=cuts,
                         retained=tuple(selected or ()), event=event)
        return selected

    def withdraw(self, event):
        self.samples = [r for r in self.samples if event not in r.roots]
        if self.section and event in self.section.roots:
            self.section = None
            self.meter["withdrawn"] += 1
        self.last = None
