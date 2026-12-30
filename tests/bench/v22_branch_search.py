"""Independent finite semantics of conditional refinement and its controls.

A signed ordinal -p filters the remaining demonstrations by p. A positive
ordinal does that, then tries returning a singleton image. Failure is absence,
never a majority label. Absolute data columns and ordinal instructions have
separate namespaces. Negative data columns only denote raw screen addresses.
"""
from dataclasses import dataclass, replace
from itertools import combinations, permutations, product

import numpy as np


@dataclass
class Work:
    tried: int = 0
    reads: int = 0
    tests: int = 0
    terms: int = 0


@dataclass(frozen=True)
class Binding:
    rows: tuple
    labels: tuple
    raw: tuple
    fields: tuple


def value(row, screen, p):
    if p < 0:
        return screen[-p-1] if -p <= len(screen) else -1
    return row[p] if p < len(row) else -1


def column(b, p):
    return tuple(value(r, f, p) for r, f in zip(b.rows, b.raw, strict=True))


def remaining(b, ports=()):
    return [(i, j) for i, j in combinations(range(len(b.rows)), 2)
            if b.labels[i] != b.labels[j] and b.rows[i][0] == b.rows[j][0]
            and all(value(b.rows[i], b.raw[i], p) == value(b.rows[j], b.raw[j], p) for p in ports)]


def probes(b):
    yield from range(1, len(b.rows[0]))
    yield from range(-1, -len(b.raw[0])-1, -1)


def attach(rows, labels, retained, raw=None, *, meter=None):
    """Rediscover the separating field. No new slot, purpose or held-out answer enters."""
    if not rows or not retained or not 1 <= len(retained) <= 2 or len(set(retained)) != len(retained):
        return
    b = Binding(tuple(map(tuple, rows)), tuple(labels), tuple(raw or [b""]*len(rows)), tuple(retained))
    if (len(set(map(len, rows))) != 1 or len(rows) != len(labels) or len(rows) != len(b.raw)
            or len(set(map(len, b.raw))) != 1 or any(p <= 0 or -1 in column(b, p) for p in retained)
            or any(r[0] == -1 for r in rows)):
        return
    pairs = remaining(b, retained)
    if not pairs:
        return
    for p in probes(b):
        if p in retained:
            continue
        if meter is not None:
            meter.tried += 1
        vals = column(b, p)
        if -1 not in vals and all(vals[i] != vals[j] for i, j in pairs):
            return replace(b, fields=(*retained, p))


def evaluate(b, q, program, raw=b"", *, meter=None):
    if (b is None or not q or not program or program[-1] <= 0
            or sorted(map(abs, program)) != list(range(1, len(b.fields)+1))):
        return
    current = [i for i, row in enumerate(b.rows) if row[0] == q[0]]
    for t in program:
        if not current:
            return
        p = b.fields[abs(t)-1]
        v = value(q, raw, p)
        if meter is not None:
            meter.reads += 1
            meter.tests += len(current)
        if v == -1:
            return
        current = [i for i in current if value(b.rows[i], b.raw[i], p) == v]
        if t > 0:
            out = {b.labels[i] for i in current}
            if len(out) == 1:
                return next(iter(out))


def language(n):
    # Every instruction consumes one unused axis. Width three is the
    # registered diagnostic frontier, never an implicit universal closure.
    if 1 <= n <= 3:
        for order in permutations(range(1, n+1)):
            for signs in product((1, -1), repeat=n-1):
                yield tuple(s*v for s, v in zip((*signs, 1), order, strict=True))


def programs(b, observations=(), meter=None):
    for seq in language(len(b.fields)):
        if meter is not None:
            meter.terms += 1
        if (all(evaluate(b, q, seq, f, meter=meter) == y for q, f, y in observations)
                and all(evaluate(b, r, seq, f, meter=meter) == y
                        for r, f, y in zip(b.rows, b.raw, b.labels, strict=True))):
            yield seq


def teach(b, q, paid, raw=b""):
    if b is None or paid is None or any(not remaining(b, (p,)) for p in b.fields):
        return set()
    # Refuse a repair that was already returned by the full joined key.
    if evaluate(b, q, (*range(-1, -len(b.fields), -1), len(b.fields)), raw) is not None:
        return set()
    return set(programs(b, [(q, raw, paid)]))


def generalize(contributions):
    # One source, two members of one event or competing directions do
    # not identify a portable instruction sequence.
    if len({s["role"] for s in contributions}) < 2:
        return
    seen = set()
    for c in contributions:
        if not c["roots"] or seen.intersection(c["roots"]):
            return
        seen.update(c["roots"])
    common = set.intersection(*(s["allowed"] for s in contributions))
    return next(iter(common)) if len(common) == 1 else None


def shape(values):
    names = {}
    return tuple(names.setdefault(v, len(names)+1) for v in values)


def alternatives(b):
    if len(b.fields) >= 3:
        return
    seen = set()
    for p in probes(b):
        if p in b.fields:
            continue
        values = column(b, p)
        if -1 in values or len(set(values)) < 2:
            continue
        pattern = shape(values)
        if pattern in seen:
            continue
        seen.add(pattern)
        yield pattern, replace(b, fields=(*b.fields, p))


def instantiate(b, pattern):
    if not pattern:
        return b
    return next((v for t, v in alternatives(b) if t == tuple(pattern)), None)


def transport(b,q,raw,axis):
    """Only unique finite bijective extensions are admissible hypotheses.

    Fix an observed value x of one axis. Other observed contexts give a
    partial mapping from the output at x to the output at the requested
    axis value. Compute all possible images for this query under every
    bijective extension, never assuming a numeric action on the alphabet.
    """
    if b is None or len(b.fields)!=2 or axis not in (1,2) or not q:
        return
    a,c = b.fields[axis-1],b.fields[2-axis]
    goal,context = value(q,raw,a),value(q,raw,c)
    if -1 in (goal,context):
        return
    entries = {(value(r,f,a),value(r,f,c)):y for r,f,y in zip(b.rows,b.raw,b.labels)
               if r[0]==q[0]}
    if (goal,context) in entries:
        return
    alphabet = set(entries.values())
    candidates = set()
    for (origin,k),y in entries.items():
        if k!=context:
            continue
        pairs = {(label,entries[goal,index]) for (x,index),label in entries.items()
                 if x==origin and (goal,index) in entries}
        if not pairs or len(dict(pairs))!=len(pairs) or len({w for _,w in pairs})!=len(pairs):
            continue
        images = dict(pairs)
        candidates.update({images[y]} if y in images else alphabet-set(images.values()))
    if len(candidates)==1:
        return next(iter(candidates))


def forecast(b,q,raw,rule,*,meter=None):
    if "transport" in rule:
        axis = rule["transport"]
        path = [b.fields[axis-1],b.fields[2-axis]]
        y = transport(b,q,raw,axis)
        if meter is not None:
            meter.reads += len(path)
            meter.tests += len(b.rows)
        if y is not None:
            return y,path
        return evaluate(b,q,rule["program"],raw),path
    work = Work()
    y = evaluate(b,q,rule["program"],raw,meter=work)
    if meter is not None:
        meter.reads += work.reads
        meter.tests += work.tests
    return y,[b.fields[abs(p)-1] for p in rule["program"]][:work.reads]


def recover(b, observations, *, parent=None):
    """Replay the failed program as a new task. Never give it the future query."""
    if not observations or any(y is None for _, _, y in observations):
        return

    def search(pattern, item):
        options = []
        for seq in programs(item, observations):
            work = Work()
            for q, f, _ in observations:
                evaluate(item, q, seq, f, meter=work)
            for r, f in zip(item.rows, item.raw):
                evaluate(item, r, seq, f, meter=work)
            options.append((work.reads, work.tests, tuple(map(abs, seq)), tuple(-k for k in seq), seq))
        if options:
            return dict(program=min(options)[-1], shape=pattern)
    r = search((), b)
    if r:
        return r
    if parent and len(b.fields)==2 and sorted(map(abs,parent))==[1,2]:
        for axis in (1,2):
            candidate = dict(program=parent,shape=(),transport=axis)
            if all(forecast(b,q,f,candidate)[0]==y for q,f,y in observations):
                return candidate
    for pattern, extended in alternatives(b):
        r = search(pattern, extended)
        if r:
            return r


def closure(b, q, raw=b"", *, retain=False):
    """Exact global-key closure, permitting arbitrary legal subsets, including no columns.

    For each possible witness row i, E_i is the largest legal column set on
    which i agrees with q. Every key giving q support from i is a subset of
    E_i. If any conflicting pair still agrees on E_i, no subset works.
    Otherwise the returned representatives suffice, one per conflict pair.
    """
    if len(q) != len(b.rows[0]) or (raw and len(raw) != len(b.raw[0])):
        raise ValueError("unbound query width")
    witnesses = []
    answers = set()
    pairs = remaining(b)
    local = [p for p in range(1, len(q)) if q[p] != -1 and -1 not in column(b, p)]
    if raw:
        frames = [np.frombuffer(f, dtype=np.uint8) for f in b.raw]
        future = np.frombuffer(raw, dtype=np.uint8)
    for i, r in enumerate(b.rows):
        if q[0] != r[0]:
            continue
        match = [p for p in local if q[p] == r[p]]
        if retain and not set(b.fields[:-1]) <= set(match):
            continue
        if raw:
            readable = frames[i] == future
        columns = []
        collision = None
        for a, d in pairs:
            p = next((p for p in match if b.rows[a][p] != b.rows[d][p]), None)
            if p is None and raw:
                found = np.flatnonzero(readable & (frames[a] != frames[d]))
                p = -int(found[0])-1 if found.size else None
            if p is None:
                collision = [a, d]
                break
            columns.append(p)
        if collision is None:
            answers.add(b.labels[i])
        witnesses.append(dict(row=i, columns=columns, collision=collision))
    return dict(answers=sorted(answers), pairs=pairs, witnesses=witnesses)
