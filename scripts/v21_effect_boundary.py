"""Compute directional guard obligations from confirmed public operands.

The verifier ranks finite decision trees by exhaustive Boolean partitions,
and prices emitted rows by separately following their source membership.
"""

from collections import Counter, defaultdict
from functools import lru_cache
import heapq

from scripts.v21_effect_tasks import require
from tests.bench.v21_handler_replay import CONDITIONS, decide, reference_reply


TESTS = ("closed", "numeric", "unbounded", "lower_met", "past_limit", "unread", "can_wake")


def decision(kinds):
    active = {0 if k == "presence" else 2 for k in kinds}
    require(active and set(kinds) <= {"presence", "count"}, "Unknown destination predicate")
    abstract = {}
    # These predicates have no finite upper bound. Enumerate zero,
    # the threshold and multiple representatives of its positive tail.
    for i in active:
        for n in (0, 1, 2, 4):
            for phase in ("end", "read", "wake", "gap"):
                bits = (phase == "end", i == 2, True, i == 2 or n > 0, False,
                        phase == "read", phase == "wake")
                answer = reference_reply(i, n, phase)
                require(abstract.setdefault(bits, answer) == answer, "Missing destination discriminator")

    @lru_cache(maxsize=None)
    def best(domain):
        results = {abstract[x] for x in domain}
        if len(results) == 1:
            return 0, results.pop()
        candidates = []
        for j, name in enumerate(TESTS):
            yes = frozenset(x for x in domain if x[j])
            no = domain - yes
            if not yes or not no:
                continue
            a, left = best(yes)
            b, right = best(no)
            candidates.append((1+a+b, j, (name, left, right)))
        cost, _, tree = min(candidates)
        return cost, tree

    code = []

    def emit(tree):
        if isinstance(tree, str):
            clause = dict(test=tree, left=0, right=0)
        else:
            name, left, right = tree
            clause = dict(test=name, left=emit(left), right=emit(right))
        if clause not in code:
            code.append(clause)
        return code.index(clause) + 1

    emit(best(frozenset(abstract))[1])
    for i in active:
        for n in (0, 1, 4):
            for phase in ("end", "read", "wake", "gap"):
                require(decide(code, CONDITIONS[i], n, phase) == reference_reply(i, n, phase),
                        "Unproved destination decision")
    return code


def minimum(witnesses):
    queue = [(0, 0, ())]
    seen = {()}
    while queue:
        _, _, key = heapq.heappop(queue)
        missed = next((w["cut"] for w in witnesses if set(key).isdisjoint(w["cut"])), None)
        if missed is None:
            return key
        for bit in missed:
            child = tuple(sorted((*key, bit)))
            if child not in seen:
                seen.add(child)
                heapq.heappush(queue, (len(child) + int(child[-1] > 3), len(child), child))
    raise ValueError("No valid motion cover")


def conflict(rows, values, indices):
    seen = {}
    for j, ((_, _, move), vector) in enumerate(zip(rows, values, strict=True), 1):
        key = tuple(vector[i-1] for i in indices)
        before, previous = seen.setdefault(key, (j, move))
        if previous != move:
            return [before, j]
    return None


def colour_after_shift(frame, point, d):
    x, y = point[0]+d[0], point[1]+d[1]
    return frame[y][x] if 0 <= x < len(frame[0]) and 0 <= y < len(frame) else -1


def extend(records, previous, frames, direction):
    a, b = previous["alias"]

    def observe(j):
        sample, group, _ = records[j-1]
        return Counter(colour_after_shift(frames[sample-1], p, direction) for p in group)

    trace = dict(arity=previous["arity"], alias=[a, b])
    if observe(a) == observe(b):
        sites = sum(len(records[i-1][1]) for i in (a, b))
        return dict(**trace, observations=2, sites=sites, status="equal_destination")
    histograms = [observe(j+1) for j in range(len(records))]
    trace.update(observations=len(records), sites=sum(h.total() for h in histograms))
    vectors = [[len(g), len({x for x, y in g}), len({y for x, y in g})] for _, g, _ in records]
    fields, first_alias = [], None
    for kind in ("presence", "count"):
        for colour in sorted(set().union(*histograms)):
            column = [(int(h[colour] > 0) if kind == "presence" else h[colour]) for h in histograms]
            if len(set(column)) == 1:
                continue
            fields.append(dict(colour=colour, kind=kind))
            for v, n in zip(vectors, column, strict=True):
                v.append(n)
        collision = conflict(records, vectors, range(1, len(fields)+4))
        if collision:
            if first_alias:
                return dict(**trace, status="unseparated_destination", first_alias=first_alias, collision=collision)
            first_alias = collision
            continue
        witnesses = []
        while True:
            selected = minimum(witnesses)
            pair = conflict(records, vectors, selected)
            if not pair:
                break
            i, j = (k-1 for k in pair)
            cut = [k for k, (x, y) in enumerate(zip(vectors[i], vectors[j], strict=True), 1) if x != y]
            require(cut, "Unresolvable destination ambiguity")
            witnesses.append(dict(conflict=pair, selected=list(selected), cut=cut,
                                  deletion=[dict(omitted=1, assignment=[records[i][2], records[j][2]])]))
        positive, negative = defaultdict(set), set()
        for (source, _, bit), v in zip(records, vectors, strict=True):
            key = tuple(v[k-1] for k in selected)
            if bit:
                positive[key].add(source)
            else:
                negative.add(key)
        trace["boundary"] = fields
        if any(len(h) < 2 for h in positive.values()):
            return dict(**trace, status="sparse_motion")
        guards = [dict(g=[list(k)], origins=sorted(positive[k])) for k in sorted(positive)]
        code = decision([fields[j-4]["kind"] for j in selected if j > 3])
        return dict(**trace, status="candidate", ambiguity=first_alias, guards=guards, witnesses=witnesses,
                    selected=list(selected), fixed=list(map(list, sorted(negative))), code=code)
    raise ValueError("Lost unresolved directional alias")


def traversal(group, arity):
    # The semantic oracle above treats a component as a set. Only pricing
    # a prefix depends on the published neighbor and breadth-first order.
    steps = [(1, 0), (-1, 0), (0, 1), (0, -1)]
    if arity == 8:
        steps.extend([(1, 1), (1, -1), (-1, 1), (-1, -1)])
    points = [min(group)]
    visited = set(points)
    for x, y in points:
        for i, j in steps:
            q = (x+i, y+j)
            if q in group and q not in visited:
                points.append(q)
                visited.add(q)
    require(visited == group, "Incomplete component order")
    return points


def signature(frame, part, reader, meter):
    colours = [colour_after_shift(frame, p, reader["direction"]) for p in traversal(part, reader["arity"])]
    examined = updates = 0
    values = []
    meter["positions"] += len(part)
    for field in reader["fields"]:
        if "axis" in field:
            axis = field["axis"]
            values.append(len({p[axis-1] for p in part}) if axis else len(part))
            updates += len(part)
            continue
        exists = field["kind"] == "presence"
        value = colours.count(field["colour"])
        prefix = colours.index(field["colour"])+1 if value and exists else len(part)
        values.append(int(value > 0) if exists else value)
        meter["existence" if exists else "numeric"] += 1
        meter["replies"] += 1
        meter["short"] += int(prefix < len(part))
        updates += prefix
        examined = max(prefix, examined)
    meter["examined"] += examined
    return tuple(values), updates
