"""Independent observation-space oracle. Keep actual sets and refine by
continuations, without consuming the native supports or their partition.
"""
from dataclasses import dataclass
from collections import defaultdict

from scripts.v22_operational import require


def labels(rows):
    names = {}
    return [names.setdefault(value, len(names)+1) for value in rows]


@dataclass(frozen=True)
class Interface:
    states: list
    paths: list
    members: list
    partition: list
    trace: list
    strict: list
    work: int

    def decompose(self, i):
        return [self.members[p][0] for p in self.paths[i]]


def interface(sample, column, use="exists", budget=None):
    require(column in (1, 2, 3) and use in ("exists", "count", "identity") and len(sample.windows)
            and sample.prior.size, "invalid whole consumer")
    groups = defaultdict(list)
    for site, word in sorted(sample.words.items()):
        require(0 < site <= sample.prior.size and word, "unbound member")
        groups[frozenset(row[column-1] for row in word)].append(site)
    if len(sample.words) < sample.prior.size:
        groups[frozenset()] = [next(i for i in range(1, sample.prior.size+1) if i not in sample.words)]
    universe = (frozenset(range(1, len(sample.windows)+1)) if column == 1
                else frozenset().union(*groups))
    # Descending tuples compare by the highest differing witness. This
    # reproduces the ordinal order independently of the packed encoding.
    letters = sorted(groups, key=lambda item: sorted(item, reverse=True))
    states = [universe]
    paths = [()]
    known = {universe: 0}
    transitions = []
    work = 0
    for origin, state in enumerate(states):
        if state:
            work += len(letters)
            if budget is not None and work > budget:
                return None
        result = []
        for slot, letter in enumerate(letters):
            value = state & letter
            if value not in known:
                known[value] = len(states)
                states.append(value)
                paths.append(paths[origin]+(slot,))
            result.append(known[value])
        transitions.append(result)
    observe = {"exists": bool, "count": len, "identity": frozenset}[use]
    partition = labels(map(observe, states))
    trace = [max(partition)]
    while True:
        new = labels((partition[i], tuple(partition[j] for j in destinations))
                     for i, destinations in enumerate(transitions))
        if partition == new:
            break
        require(max(new) > trace[-1], "unstable refinement")
        partition = new
        trace.append(max(new))
    representatives = {}
    for i, key in enumerate(partition):
        representatives.setdefault(key, i)
    strict = [i for i in representatives.values() if states[i] and len(paths[i]) >= 2]
    return Interface(states, paths, [groups[k] for k in letters], partition, trace, strict, work)


def contrast(a):
    membership = defaultdict(set)
    for x in a.strict:
        for key in a.states[x]:
            membership[key].add(x)
    for x in a.strict:
        adjacent = set().union(*(membership[key] for key in a.states[x]))
        if len(adjacent) < len(a.strict):
            y = next(z for z in a.strict if z not in adjacent)
            alt = next((z for z in a.strict if z in adjacent and z != x), x)
            return x, y, alt
    return None


def first_conflict(keys, answers):
    first = {}
    for j, key in enumerate(keys, 1):
        i = first.setdefault(key, j)
        if answers[i-1] != answers[j-1]:
            return [i, j]
    return None


def order(a):
    parts = [labels(map(bool, a.states)), labels(map(len, a.states)), a.partition, list(range(1, len(a.states)+1))]
    names = labels(map(tuple, parts))
    distinct = [parts[names.index(i)] for i in range(1, max(names)+1)]
    edges = [(i, j) for i, p in enumerate(distinct, 1) for j, q in enumerate(distinct, 1)
             if i != j and not first_conflict(p, q)]
    bypassed = {(i, j) for i, k in edges for m, j in edges if k == m}
    return dict(variables=["exists", "count", "boundary", "identity"], aliases=names,
                direct=sorted(set(edges)-bypassed), composite=sorted(bypassed))


def span(paths):
    vertices = {}
    positioned = {}
    edges = [[2, 1]]
    legs = []
    for path in paths:
        require(len(set(path)) == len(path), "duplicated member in one decomposition")
        row = [1]
        for p in path:
            site = vertices.setdefault(p, len(vertices)+4)
            if p not in positioned:
                edges.append([1, site])
                positioned[p] = len(edges)
            edges.append([site, 3])
            row.extend((positioned[p], len(edges)))
        legs.append(row)
    return dict(version=2, edges=edges, legs=legs)


def readings(sample, column):
    return {p: frozenset(e[column-1] for e in word) for p, word in sample.words.items()}


def guard(frame, paths):
    prior = frame.ravel()
    return [[int(prior[k-1]) for k in path] for path in paths]


def certificate(sample, column, a, paths):
    source = readings(sample, column)
    left, right, equal = contrast(a)
    supports = [frozenset.intersection(*(source[k] for k in path)) for path in paths]
    require(supports == [a.states[left], a.states[right]] and all(supports)
            and not supports[0] & supports[1], "witnesses do not separate")
    # Derive an isolating context for each observable equivalence class.
    # One retained key per inclusion-maximal generator support.
    origins = defaultdict(set)
    for site, observed in source.items():
        for key in observed:
            origins[key].add(site)
    distinct = {}
    for key in sorted(a.states[0]):
        distinct.setdefault(frozenset(origins[key]), key)
    retained = sorted(v for key, v in distinct.items() if not any(key < other for other in distinct))
    require(labels(s.intersection(retained) for s in a.states) == a.partition, "nonminimal partition")
    alt = paths[0] if equal == left else a.decompose(equal)
    witness = sorted(supports[0] & a.states[equal])
    require(witness, "missing positive substitute")
    pairs = [(left, equal), (left, right), (equal, left), (right, left)]
    observations = labels(map(bool, a.states))
    answers = [observations[a.states.index(a.states[i] & a.states[j])] for i, j in pairs]
    failures = [first_conflict(((x[i], y[j]) for i, j in pairs), answers)
                for x, y in [(observations, observations), (a.partition, observations),
                             (observations, a.partition), (a.partition, a.partition)]]
    require(all(failures[:3]) and not failures[3], "unrepaired slot collision")
    base = dict(event=sample.event, column=column, use="exists")
    failure = dict(base, failure=dict(examples=[[i+1, j+1] for i, j in pairs[:2]], answers=answers[:2], removed=[2]),
                   failures=failures, covers=[3], verified=len(pairs))
    generators = {a.partition[a.states.index(source.get(s[0], frozenset()))] for s in a.members}
    cert = dict(base, states=len(a.states), classes=a.trace[-1], slots=2, rows=len(a.states)*len(a.members),
                classes_checked=len(generators)*a.trace[-1], order=order(a))
    slots = {}
    positions = [[slots.setdefault(p, len(slots)+1) for p in path] for path in paths]
    core = list(slots)
    for p in slots:
        if not frozenset.intersection(*(source[k] for k in core if k != p)):
            core.remove(p)
    return dict(cert=cert, retained=retained, boundaries=[sorted(s.intersection(retained)) for s in supports],
                outputs=list(map(sorted, supports)), slots=positions, alt=alt, support=witness,
                spans=[span([paths[0], alt]), span([paths[1]])], failure=failure,
                core=core, work=a.work, wires=2*sum(map(len, paths))-1)



def substitutions(source, frame, column, a, retained, bound):
    # Recover generators independently as actual sets of public witnesses.
    observed = readings(source, column)
    original = [observed.get(points[0], frozenset()) for points in a.members]
    universe = frozenset(retained)
    images = [u & universe for u in original]
    def meet(columns, selected):
        return universe.intersection(*(columns[j] for j in selected))
    flat = frame.ravel()
    prior_sites = source.prior.ravel()
    bound_sites = [next((p for p in sites if prior_sites[p-1] == flat[p-1]), None) for sites in a.members]
    choice = contrast(a)
    results = []
    for position, i in enumerate(choice[:2], 1):
        target = a.states[i] & universe
        for active, banned in ((ok, k) for ok in (True, False) for k in a.paths[i]):
            indices = [k for k, image in enumerate(images) if k != banned and target <= image
                       and (not active or bound_sites[k] is not None)]
            if meet(images, indices) != target:
                continue
            for k in indices.copy():
                if meet(images, [j for j in indices if j != k]) == target:
                    indices.remove(k)
            witnesses = [min(meet(images, [j for j in indices if j != k])-target) for k in indices]
            sites = [bound_sites[k] if active else a.members[k][0] for k in indices]
            raw = frozenset.intersection(*(original[k] for k in indices))
            require(len(sites) >= 2 and a.partition[a.states.index(raw)] == a.partition[i],
                    "invalid replacement")
            prior = guard(source.prior, [sites])[0]
            require(active == (prior == guard(frame, [sites])[0]), "wrong substitution domain")
            contexts = [[a.members[k][0] for k, image in enumerate(images) if w in image] for w in witnesses]
            for j, points in enumerate(contexts):
                common = frozenset.intersection(*(observed[p] for p in points))
                remaining = frozenset.intersection(*(observed[p] for k, p in enumerate(sites) if k != j))
                require(not common & raw and common & remaining, "undetectable deletion")
            new_paths = bound.copy()
            new_paths[position-1] = sites
            ports = {}
            slots = [[ports.setdefault(k, len(ports)+1) for k in path] for path in new_paths]
            require(not frozenset.intersection(*(observed[k] for k in ports)), "lost parent conflict")
            results.append(dict(position=position, sites=sites, witnesses=witnesses, prior=prior,
                                contexts=contexts, slots=slots, span=span([sites]),
                                output=sorted(raw), raw_equal=raw == a.states[i],
                                active=active))
            break
    return results
