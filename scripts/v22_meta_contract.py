"""Infer preserved projections from the *executed* row emission plan.

The certificate is conditional on successful execution. A missing lookup
aborts the entire map. The endpoint guard must reject conflicting writes,
out-of-bounds writes and mismatched old values rather than dropping rows.
"""
from collections.abc import Callable
from dataclasses import dataclass, field
from operator import itemgetter
from types import MethodType

from scripts.v22_view_construction import project


@dataclass(frozen=True)
class RowMap:
    """Each emission selects two fields from the input row and a computed value.

    An empty tuple discards a row. Multiple emissions copy it. The field
    origins used for inference come from the same selectors as execution.
    """
    emissions: tuple
    add: Callable
    _selectors: tuple = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        object.__setattr__(self, "_selectors", tuple(itemgetter(*pair) for pair in self.emissions))

    def __get__(self, instance, owner):
        return self if instance is None else MethodType(self, instance)

    def __call__(self, law, table):
        translation = dict(law.mapping)
        result = []
        for role, point in table:
            change = translation.get(project(role, law.fields))
            if change is None:
                return None
            row = role, point, self.add(point, change)
            for select in self._selectors:
                result.append(select(row))
        return tuple(result)


@dataclass(frozen=True)
class RowBranch:
    """Dispatch each occurrence exactly once. A rejected branch aborts the map."""

    predicate: Callable
    yes: object
    no: object

    def __get__(self, instance, owner):
        return self if instance is None else MethodType(self, instance)

    def __call__(self, law, table):
        result = []
        for row in table:
            operation = self.yes if self.predicate(*row) else self.no
            part = operation(law, (row,))
            if part is None:
                return None
            result.extend(part)
        return tuple(result)


def _effect(operation, origins):
    if type(operation) is RowBranch:
        left, right = (_effect(branch, origins) for branch in (operation.yes, operation.no))
        if left[0] != 1 or right[0] != 1:
            return None, ()
        return 1, tuple(a if a == b else None for a, b in zip(left[1], right[1], strict=True))
    if type(operation) is not RowMap or type(operation.emissions) is not tuple:
        return None, ()
    count = len(operation.emissions)
    if count != 1:
        return count, ()
    fields, = operation.emissions
    if type(fields) is not tuple or len(fields) != len(origins) or any(
            type(index) is not int or not 0 <= index <= len(origins) for index in fields):
        return None, ()
    return 1, project((*origins, None), fields)


def contract(*operations):
    """Propagate input origins through single-emission maps, failing closed.

    The final Law always consumes the source table, even when its parameters
    are recursively generated from other maps. Its guarantee is independent
    of those parameters. Additional sequential maps can be checked together.
    """
    if not operations:
        from scripts.v22_meta_factor import Law
        operations = (Law.apply,)
    origins = (0, 1)
    for operation in operations:
        count, origins = _effect(operation, origins)
        if count != 1:
            return dict(primitive="unknown" if count is None else "row_map/v1",
                        emitted=count, origins=(), preserved=())
    preserved = tuple(index for index, origin in enumerate(origins) if origin == index)
    return dict(primitive="row_map/v1", emitted=1, origins=origins, preserved=preserved)


def diagnose(table, active_scopes, live, past):
    """Read the pre-learning source index at settlement, without creating slots.

    The index keys are canonical roles, including the rank within each
    distinct role. Equality of these keys tests equality with multiplicity.
    This rules out only the fixed active family, never a separate repair.
    """
    proof = contract()
    if not table or 0 not in proof["preserved"]:
        return dict(proof, kind="unknown", matching=(), prior=(), excluded=False)
    target = tuple(role for role, _ in table)
    prior, matching = set(), set()
    learned = False
    for scope in active_scopes:
        source = past.get(scope, {}).get(target)
        if source is not None:
            prior.add(source.event)
        active = live.get(scope)
        if active is not None and tuple(role for role, _ in active.table) == target:
            matching.add(active.event)
            learned |= bool(active.programs)
    if matching:
        kind = "repeat_active" if learned else "only_one_active_support"
    else:
        kind = "past_inactive" if prior else "new_hist"
    return dict(proof, kind=kind, matching=tuple(sorted(matching)),
                prior=tuple(sorted(prior)), excluded=not matching)
