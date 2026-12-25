"""Independently check the pre-dispatch distinction and keep its supporting receipts."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import combinations
from time import perf_counter_ns

from scripts.v21_dimension_program import identify, require

FIELDS = ("last_action", "last_column", "last_row", "last_delta", "menu_code", "contrast_first", "contrast_second")


@dataclass
class Context:
    source: int
    previous: int | None
    command: list
    last: tuple
    menu: list
    frame: object
    after: object

    def read(self, points):
        height, width = self.frame.shape
        require(len(points) <= 2 and all(0 <= x < width and 0 <= y < height for x, y in points),
                "condition outside the prior frame")
        return (*self.last, sum(1 << k for k in self.menu), *(int(self.frame[y, x]) for x, y in points))

    def follows(self, rule):
        groups = rule["members"]
        return all(int(self.frame[y, x]) == int(self.after[b, a])
                   for i, j in enumerate(rule["move"]) for (x, y), (a, b)
                   in zip(groups[i], groups[j-1], strict=True))


def projection(values, indices):
    return tuple(values[i] for i in indices)


def smallest(yes, no):
    """When a full row occurs on both sides it must map to its own unresolved fiber."""
    for n in range(len(next(iter(yes)))+1):
        for columns in combinations(range(len(next(iter(yes)))), n):
            possible = defaultdict(set)
            for value in yes:
                possible[projection(value, columns)].add(value)
            if all(possible.get(projection(row, columns), set()) <= {row} for row in no):
                return columns
    raise ValueError("cannot separate distinct full rows")


def verify_guard(rule, history, now):
    condition = rule["condition"]
    points, mask = condition["points"], condition["mask"]
    positive, negative = condition["accepted"], condition["rejected"]
    refs = set(positive + negative)
    require(positive == rule["sources"] and positive and negative and len(refs) == len(positive)+len(negative)
            and refs == {uid for uid, ctx in history.items() if ctx.command == rule["command"]},
            "incomplete or foreign guard evidence")
    require(type(mask) is int and 0 < mask < (1 << (len(points)+5)), "unbound condition")
    columns = tuple(i for i in range(len(FIELDS)) if (1 << i) & mask)
    values = {uid: history[uid].read(points) for uid in positive + negative}
    yes = {values[i] for i in positive}
    no = {values[i] for i in negative}
    require(condition["unresolved"] == len(yes & no), "unresolved guard count")
    allowed = {projection(v, columns) for v in yes-no}
    denied = {projection(v, columns) for v in no}
    shared = {projection(v, columns) for v in yes & no}
    require(allowed.isdisjoint(denied) and len(shared) == len(yes & no)
            and shared.isdisjoint(projection(v, columns) for v in no-yes)
            and projection(now.read(points), columns) in allowed, "unsafe guard")
    # Test minimum cardinality independently. The different traversal order may select a tied mask.
    require(len(smallest(yes, no)) == len(columns), "larger than necessary distinction")
    group = defaultdict(list)
    for witness in condition["deletion"]:
        field = witness["field"]-1
        a, b = witness["positive"], witness["negative"]
        require(field in columns and a in positive and b in negative
                and [i for i in columns if values[a][i] != values[b][i]] == [field],
                "unsupported condition deletion")
        group[field].append((a, b))
    require(set(group) == set(columns) and all(len(pairs) == 1 for pairs in group.values()),
            "missing or repeated deletion evidence")
    return columns, values


class Conditions:
    def __init__(self, library):
        self.library = library
        self.rows = {}
        self.origins = set()
        self.stats = Counter()

    def clear(self):
        self.rows.clear()
        self.origins.clear()

    def check(self, rule, history, now):
        guard = rule["condition"]
        start = perf_counter_ns()
        columns, values = verify_guard(rule, history, now)
        points = guard["points"]
        costs = perf_counter_ns()-start
        lib = self.library
        keys = [lib.catalog.port(FIELDS[i]) for i in columns]
        key = lib.catalog.combine(f"condition_{guard['mask']}", "project", *keys)
        if key not in lib.ids:
            lib.publish()
        self.stats["verified"] += 1
        self.stats["deletions"] += len(columns)
        self.stats["unresolved"] += guard["unresolved"]
        self.stats["mask_"+str(guard["mask"])] += 1
        self.stats["validation_ns"] += costs
        self.stats["negative_map_matches"] += sum(history[ref].follows(rule) for ref in guard["rejected"])

        def materialize(ctx, raw):
            instance = dict(points=points, source=ctx.source)
            handle = identify([key, instance])
            if handle in self.rows:
                self.stats["reused"] += 1
                return self.rows[handle]
            evaluation = lib.catalog.bind({FIELDS[i]: raw[i] for i in columns})
            predicted = evaluation.get(key, "filter", "before")
            require(predicted.value == list(projection(raw, columns)), "invalid rebound condition")
            parents = [] if ctx.previous is None else [ctx.previous]
            recorded = lib.record(ctx.source, "condition-"+handle, instance, evaluation,
                                  dependencies={"previous": parents}, basis_by_role={"condition": "previous"})
            self.rows[handle] = recorded[key]
            self.stats["materialized"] += 1
            return recorded[key]

        origin = identify([key, guard, rule["members"], rule["move"]])
        if origin not in self.origins:
            refs = {ref: materialize(history[ref], raw) for ref, raw in values.items()}
            witnesses = {name: [refs[i] for i in guard[name]] for name in ("accepted", "rejected")}
            for w in guard["deletion"]:
                for role in ("positive", "negative"):
                    witnesses[f"without_{FIELDS[w['field']-1]}_{role}"] = [refs[w[role]]]
            self.origins.add(origin)
            lib.explain(key, "conditional_motion", dict(id=origin, command=rule["command"], guard=guard,
                        basis=identify([rule["members"], rule["move"]]), installed_at=now.source),
                        costs, witnesses)
            self.stats["origins"] += 1
        return materialize(now, now.read(points))
