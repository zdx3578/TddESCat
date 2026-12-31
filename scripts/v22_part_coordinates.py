"""Recover the member origins discarded by independent shape normalization."""
from itertools import combinations

from scripts.v22_operational import digest, require


def refine(identity, colors, peers, sites, command, old, *, limit=4096):
    from scripts.v22_motion_revisions import partition, project
    n = len(colors)
    slots = [r["slot"] for r in peers]
    events = [r["event"] for r in peers]
    past = [r["positions"] for r in peers]
    current = [sites[c][0] for c in colors]
    require(n > 1 and sorted(set(slots)) == slots and len(events) == len(set(events)) and all(events)
            and all(r["command"] == command and n == len(r["positions"]) == len(r["parts"])
                    and None not in r["parts"] for r in peers), "unbound part read")
    ops = [(a, b, k) for a, b in combinations(range(1, n+1), 2) for k in (1, 2)]

    def measure(origins):
        return [origins[b-1][k-1]-origins[a-1][k-1] for a, b, k in ops]

    rows = list(map(measure, past))
    query = measure(current)
    vectors = [r["parts"] for r in peers]
    states = [len(set(v)) == 1 for v in vectors]
    labels, kinds = partition(vectors), partition(states)
    require(len(set(labels)) > 1 and old is (states[0] if len(set(states)) == 1 else None),
            "not a shape conflict")
    precise = project(rows, labels, query, limit=limit)
    shared = labels == kinds
    general = project(rows, kinds, query, limit=limit) if old is None and not shared else None
    coarse = precise if shared else general
    parts = vectors[labels.index(precise["answer"])] if precise["answer"] else None
    conditional = old
    if old is None and coarse["answer"]:
        conditional = states[kinds.index(coarse["answer"])]
    clash = parts is not None and conditional is not None and (len(set(parts)) == 1) != conditional
    if clash:
        parts, conditional = None, old
    anchored = None
    if precise["status"] == "inseparable":
        def expand(values, anchors):
            return [*values, *(x for p in anchors for x in p)]
        expanded = [expand(row, positions) for row, positions in zip(rows, past, strict=True)]
        proof = project(expanded, labels, expand(query, current), limit=limit)
        candidate = vectors[labels.index(proof["answer"])] if proof["answer"] else None
        anchored = dict(proof=proof, candidate=candidate, authority=False)
    source = digest([identity, colors, command, slots, events, past, vectors, current])
    body = dict(version=1, authority=False, source=source, events=events, ops=ops, query=query, labels=labels,
                kinds=kinds, old=old, precise=precise, general=general, shared=shared, clash=clash, anchored=anchored)
    ref = digest([command, slots, conditional, parts, body])
    return dict(command=command, slots=slots, conditional=conditional, parts=parts, refinement=dict(body, ref=ref))


def outcome(hypothesis, known, parts, coupled, separate):
    r = hypothesis["refinement"]
    body = {k: v for k, v in r.items() if k != "ref"}
    require(r["version"] == 1 and r["authority"] is False and r["ref"] == digest(
        [hypothesis["command"], hypothesis["slots"], hypothesis["conditional"], hypothesis["parts"], body]),
        "changed part hypothesis")
    candidate = (r["anchored"] or {}).get("candidate")
    absolute = None if not known or candidate is None else digest(candidate) == digest(parts)
    return dict(ref=r["ref"], known=known, conditional=coupled if r["old"] is None else None,
                positions=separate, absolute=absolute, authority=False)
