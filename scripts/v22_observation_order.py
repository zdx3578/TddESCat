"""Independent support, erasure alternatives and order changes for issued observation uses.

The reader is fixed before this observer runs. Unless explicitly stated, an
alternative must preserve every supporting historical row of that application.
"""
from itertools import chain

import numpy as np

from scripts.v22_generated_reads import Prefix, obstructions, read_factor
from scripts.v22_guard_orders import joint_order
from scripts.v22_operational import require
from scripts.v22_phase_availability import decision, reduce_key


def signature(prefix, program):
    require(program["status"] == "known" and type(program["value"]) is bool and program["key"],
            "unpaid availability predicate")
    reads = [s.before for s in prefix.samples]+[prefix.samples[-1].event]
    plan = dict(before=reads[-1], command=prefix.command, reads=reads)
    require(decision(prefix, plan, program["phase"]) == program, "different historical condition")
    return [tuple(program["path"][k-1]) for k in program["key"]]


class WithoutLabel(Prefix):
    """Filter eligible training answers without splicing two different times together."""
    def __init__(self, original, withheld):
        require(0 <= withheld < len(original.samples), "out-of-scope omitted payment")
        self.original = original
        self.ids = [i for i in range(len(original.samples)+1) if i != withheld]
        super().__init__([original.samples[i] for i in self.ids[:-1]],
                         original.current.reshape(-1, original.width), original.command)

    def value(self, i, port):
        return self.original.value(self.ids[i], port)

    def ports(self, a, b):
        return self.original.ports(self.ids[a], self.ids[b])


def masked(prefix, program, event):
    indices = [i for i, s in enumerate(prefix.samples) if s.event == event]
    require(len(indices) == 1, "absent or repeated label")
    smaller = WithoutLabel(prefix, indices[0])
    labels = [len(sample.windows) >= program["phase"] for sample in smaller.samples]
    if len(set(labels)) != 2:
        return dict(status="no_contrast", effect="lost", output=None, selected=[], pivots=0)
    restored = rebuild(smaller, labels, program, None)
    restored.pop("retained")
    return restored


class Suppress:
    """Omit a port at every pivot, including those found only after the erasure."""
    def __init__(self, port):
        self.port = port

    def __contains__(self, entry):
        return entry[-1] == self.port


def rebuild(prefix, labels, program, port):
    status, path, active, pivots, _ = prefix.query(labels, excluded=Suppress(port) if port is not None else None)
    require(not any(tuple(g[:2]) == port for g in path), "reused forbidden port")
    selected, result = [], None
    if status == "known":
        value = labels[active[0]]
        key, _, missing = reduce_key(prefix, labels, value, path)
        if missing is None:
            result = value
            selected = [path[k-1] for k in key]
        else:
            status = "missing_read"
    effect = "lost" if result is None else "same" if result == program["value"] else "reversed"
    return dict(status=status, effect=effect, selected=selected, output=result,
                pivots=len(pivots), retained=set(s+1 for s in active) == set(program["active"]))


def reductions(rows, width, signed):
    """Factor all covers into nonredundant clauses and inspect opposite deletion orders."""
    full = set(range(1, width+1))
    require(rows and all(hit and hit <= full for hit in rows.values()), "missing conflict in signed path")
    clauses = list(obstructions(rows).values())

    def minimize(order, omitted=None):
        kept = full-{omitted}
        if any(not kept.intersection(hit) for hit in clauses):
            return None
        for k in order:
            if all(hit.intersection(kept-{k}) for hit in clauses):
                kept.discard(k)
        require(all(kept.intersection(edge) for edge in rows.values()) and
                all(any(edge.intersection(kept) == {k} for edge in clauses) for k in kept),
                "not an inclusion-minimal observation binding")
        return sorted(kept)

    order = list(range(width, 0, -1))
    require(minimize(order) == signed, "different signed deletion order")
    return dict(clauses=[sorted(hit) for hit in clauses], reversed=minimize(reversed(order)),
                substitutes={k: minimize(order, k) for k in signed})


def conditions(prefix, program):
    """Try every admissible port of the selected solver conflicts.

    First discard candidates which would split the supporting fibre. A
    full cover exists exactly when their measured cuts cover every opposing
    row. Do not enumerate all combinations to test that question.
    """
    chosen = signature(prefix, program)
    labels = [len(s.windows) >= program["phase"] for s in prefix.samples]
    _, _, active, steps, _ = prefix.query(labels)
    dissent = {i for i, v in enumerate(labels) if v != program["value"]}
    cuts = {}
    names = [p[:2] for p in chosen]
    sources = chain(names, (tuple(g[:2]) for g in program["path"]),
                    (p for i, j, *_ in steps for p in prefix.ports(i, j)))
    addresses = dict.fromkeys(sources)
    for p in addresses:
        column = prefix.column(p)
        if column[-1] == -1 or any(column[i] != column[-1] for i in active):
            continue
        opposed = {i for i in dissent if column[i] not in (-1, column[-1])}
        if opposed:
            cuts[p] = opposed
    require(all(p in cuts for p in names) and set.union(*(cuts[p] for p in names)) == dissent,
            "invalid effective inputs")
    bad = {i: {k for k, g in enumerate(program["path"], 1) if i in cuts.get(tuple(g[:2]), ())}
           for i in sorted(dissent)}
    family = reductions(bad, len(program["path"]), program["key"])
    extras = {p: edge for p, edge in cuts.items() if p not in names}
    rows = []
    for i, (k, j) in enumerate(program["witnesses"]):
        p = names[i]
        others = [g for g in names if g != p]
        remainder = dissent.difference(*(cuts[q] for q in others))
        require(k == program["key"][i] and j-1 in remainder and remainder <= cuts[p], "false erasure claim")
        available = {q: hit & remainder for q, hit in extras.items() if not hit.isdisjoint(remainder)}
        blocked = remainder.difference(*available.values())
        alternative = []
        if blocked:
            complete = sorted(r for r in blocked if all(prefix.column(q)[r] != -1 for q in others))
            state = "required" if complete else "partial"
            witness = complete[0] if complete else min(blocked)
        else:
            witness = j-1
            aliases = [q for q in available if cuts[q] == cuts[p]]
            if aliases:
                alternative = aliases[:1]
                state = "alias"
            else:
                need = remainder.copy()
                while need:
                    port = max(available, key=lambda x: len(available[x] & need))
                    alternative.append(port)
                    need -= available[port]
                for q in reversed(alternative):
                    if not remainder.difference(*(available[x] for x in alternative if x != q)):
                        alternative.remove(q)
                state = "single" if len(alternative) == 1 else "joint"
            require(not remainder.difference(*(cuts[q] for q in alternative)), "incomplete replacement")
        rows.append(dict(index=k, test=list(chosen[i]), state=state, witness=prefix.samples[witness].event,
                         window=len(prefix.samples[witness].windows), measured=prefix.column(p)[witness],
                         rebuild=rebuild(prefix, labels, program, p),
                         original=prefix.samples[j-1].event, alternatives=len(available), blocked=len(blocked),
                         replacement=[[*q, prefix.column(q)[-1]] for q in alternative]))
    square = None
    if len(chosen) >= 2:
        square = joint_order(prefix, dict(conditions=dict(guards=program["path"])), program["key"])
    return dict(cuts=rows, palette=len(addresses), eligible=len(cuts), square=square, family=family)


def refinement(prefix, program, actual):
    """Compute the historical factor and re-open precisely the affected fibre."""
    require(type(actual) is bool, "unmeasured availability has no outgoing factor")
    key = signature(prefix, program)
    keep = [prefix.column((lag, p)) for lag, p, _ in key]
    classes = {}
    rows, values, origins = [], [], []
    for i, cells in enumerate(zip(*keep, strict=True)):
        if -1 in cells:
            continue
        rows.append(classes.setdefault(cells, len(classes)))
        if i < len(prefix.samples):
            source = prefix.samples[i]
            values.append(int(len(source.windows) >= program["phase"]))
            origins.append(source.event)
        else:
            values.append(int(actual))
            origins.append("later")
    require(len(origins) >= 2 and origins[-1] == "later", "late or unused input")
    earlier = read_factor(rows[:-1], values[:-1])
    current = read_factor(rows, values)
    live = [i for i, row in enumerate(rows[:-1]) if row == rows[-1]]
    require(live and {values[i] for i in live} == {int(program["value"])}, "invalid historical prediction")
    changed = program["value"] != actual
    return dict(before=earlier["status"], after=current["status"],
                broken=earlier["status"] == "factor" and current["status"] == "conflict",
                collision=[origins[live[0]], "later"] if changed else None,
                classes=len(classes), support=len(live), omitted=len(keep[0])-len(rows))


def usage(prefix, program, request, sample, use):
    require(request["id"] == use["notice"] and sample.event == use["event"]
            and request["command"] == prefix.command == sample.command
            and request["phase"] == program["phase"] and use["status"] in ("refuted", "supported"),
            "unbound availability use")
    effect = refinement(prefix, program, len(sample.windows) >= request["phase"])
    require((effect["collision"] is not None) == (use["status"] == "refuted"),
            "changed later eligibility")
    support = [prefix.samples[i-1] for i in program["active"]]
    same = next((r.event for r in support if r.command == sample.command
                 and np.array_equal(r.prior, sample.prior)), None)
    return dict(notice=request["id"], parent=request["parent"], generation=request["generation"],
                source=request["source"], role=request["issuer"], program=program["id"], event=sample.event,
                lost=request["failure"], direct=same, hypothesis=support[0].event, status=use["status"],
                path=[program["path"][k-1] for k in program["key"]], predicted=program["value"],
                measured=use["present"], amount=len(use["colours"] or []), order=effect)


def triggered(prefix, old, current):
    """Hold the old collision fixed when judging a changed program."""
    require(old["status"] == "refuted" and old["program"] == current["lost"]
            and old["notice"] == current["parent"] and old["role"] == current["role"]
            and old["source"] == current["source"] and old["generation"]+1 == current["generation"],
            "foreign or unrefuted availability precursor")
    indices = {r.event: i for i, r in enumerate(prefix.samples)}
    pair = [old["direct"] or old["hypothesis"], old["event"]]
    i, j = [indices[e] for e in pair]
    require(i < j and current["event"] not in indices, "later evidence in the historical comparison")
    a, b = prefix.samples[i], prefix.samples[j]
    identical = a.command == b.command and np.array_equal(a.prior, b.prior)
    require(identical == (old["direct"] is not None), "not the challenged context")
    revived = a.command == prefix.command and np.array_equal(a.prior, prefix.current)
    new_ports = [g[:2] for g in current["path"]]
    hit = None
    for port in new_ports:
        column = prefix.column(tuple(port))
        if -1 not in (column[i], column[j]) and column[i] != column[j]:
            hit = port
            break
    require(not identical or not hit or hit[0] > 0, "same direct input separated without a prior observation")
    replayed = all(prefix.column(tuple(p))[j] == prefix.column(tuple(p))[-1] for p in new_ports)
    return dict(pair=pair, reactivated=replayed, earlier=old["program"], later=current["program"], event=current["event"],
                same_image=identical, same_later=revived, difference=hit,
                new_key=set(map(tuple, new_ports)) != {tuple(g[:2]) for g in old["path"]},
                changed=old["predicted"] != current["predicted"], status=current["status"], amount=current["amount"])
