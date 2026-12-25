"""Review sustained control on observed branches. This module never calls the SDK."""
from collections import Counter, defaultdict, deque

if __package__:
    from .v21_inverse_review import require
else:
    from v21_inverse_review import require


FEATURES = ("fixed_site", "other_moves", "still_covered", "occupancy_changes")


def concepts(rows, positives):
    """Find all irreducible generators by descending from the common intent.

    Any deletion admitting a negative example precludes further deletions from
    that child. A missing label, an empty label or an inexact closure fails.
    """
    require(positives and positives <= rows.keys(), "missing positive examples")
    common = frozenset.intersection(*(frozenset(rows[i]) for i in positives))
    extents = {}

    def extension(keys):
        if keys not in extents:
            extents[keys] = {i for i, values in rows.items() if keys <= values}
        return extents[keys]

    require(extension(common) == positives, "properties do not separate this outcome")
    stack, seen, minimal, witnesses = [common], {common}, [], {}
    while stack:
        keys = stack.pop()
        excludes = {}
        for key in sorted(keys):
            child = keys - {key}
            extra = extension(child) - positives
            if extra:
                excludes[key] = min(extra)
            elif child not in seen:
                stack.append(child)
                seen.add(child)
        if len(excludes) == len(keys):
            minimal.append(sorted(keys))
            witnesses["+".join(sorted(keys))] = excludes
    return dict(common=sorted(common), extent=len(positives), minimal_generators=sorted(minimal),
                single=dict(Counter(key for values in rows.values() for key in values)),
                deletion_witnesses=witnesses, checked_extents=len(extents))


def hold_distances(edges):
    """Lengths from observed commands. 'lost' and 'complete' are terminal outputs."""
    predecessors = defaultdict(set)
    for source, row in edges.items():
        for after in row:
            require(after in edges or after in ("lost", "complete"), "unknown successor")
            predecessors[after].add(source)
    distance, todo = {"complete": 0}, deque(["complete"])
    while todo:
        after = todo.popleft()
        for before in predecessors[after]:
            if before not in distance:
                distance[before] = distance[after]+1
                todo.append(before)
    return {s: distance.get(s, -1) for s in edges}, predecessors


def refine(edges, distance, predecessors):
    """Refine command-ordered signatures. Check each incremental round exhaustively."""
    labels = dict.fromkeys(edges, min(edges))
    dirty = set(edges)
    signatures = {}
    sizes, updates, total = [1], [], 0
    while True:
        def signature(s, current=labels):
            return tuple(current.get(t, t) for t in edges[s])

        updates.append(len(dirty))
        total += len(edges)
        for s in dirty:
            signatures[s] = signature(s)
        require(all(signatures[s] == signature(s) for s in edges), "stale cached signature")
        leaders = {}
        new = {s: leaders.setdefault(signatures[s], s) for s in sorted(edges)}
        if new == labels:
            break
        require(len(leaders) > sizes[-1], "refinement merged old distinctions")
        sizes.append(len(leaders))
        dirty = {p for s, k in new.items() if labels[s] != k for p in predecessors[s]}
        labels = new
    groups = defaultdict(list)
    for s in sorted(edges):
        groups[labels[s]].append(s)
    ids = {s: i for i, s in enumerate(groups)}
    quotient = []
    for leader, members in groups.items():
        require(all(distance[s] == distance[leader] for s in members), "quotient lost distance")
        quotient.append(dict(group=ids[leader], members=members, steps=distance[leader],
                             transitions=[ids.get(k, k) for k in signatures[leader]]))
    return dict(partition_sizes=sizes, quotient=quotient, updated=updates, rechecked=total,
                ability_classes=len({d >= 0 for d in distance.values()}),
                distance_classes=len(set(distance.values())))


def interventions(graph, layers, probes):
    """Use measurements for edges and labels. Keep identity inferences separate.

    probes contain one complete, observed continuation for each branch. The
    source, choice and all destinations are decoded from public frames/actions.
    """
    states, targets = graph["states"], graph["targets"]
    wanted = set(targets)
    require(len(wanted) == 2, "expected two targets")
    active = {s: next(iter(hits)) for s, occupied in enumerate(states)
              if len(hits := wanted.intersection(occupied)) == 1}
    commands = range(len(graph["moves"]))
    facts, rows, transitions = {}, {}, {}
    for p in probes:
        source, key = p["source"], p["key"]
        label = source, key
        require(source in active and key in commands and label not in rows, "foreign or duplicate intervention")
        require(p["after"] and all(0 <= s < len(states) for s in p["after"]), "missing intervention receipt")
        dest = p["after"][0]
        target = active[source]
        other, = set(states[source]) - {target}
        op = graph["moves"][key]
        covered = target in states[dest]
        flags = [op[target] == target, op[other] != other, covered, source != dest]
        require(flags == p["attrs"], "branch property prediction differs")
        facts[label] = {k for k, yes in zip(FEATURES, flags, strict=True) if yes}
        rows[label] = p
        transitions[label] = ("lost" if not covered else
                              "complete" if set(states[dest]) == wanted else dest)
    require(len(rows) == len(active)*len(commands) > 0, "missing intervention")
    edges = {s: [transitions[s, k] for k in commands] for s in active}
    distance, predecessors = hold_distances(edges)
    for s, target in active.items():
        claim = layers[2*targets.index(target)+2]["distances"][s]
        require(distance[s] == claim, f"held distance mismatch for {s}")
    outcomes, trace, advances = Counter(), [], set()
    for (s, k), row in sorted(rows.items()):
        target, dest = active[s], row["after"][0]
        result, d = transitions[s, k], distance[s]
        step = d > 0 and (d == 1 if result == "complete" else distance.get(result, -1) == d-1)
        require(step == row["advances"] and d == row["remaining"], "control commitment differs")
        if step:
            category = "advance"
            advances.add((s, k))
            require(len(row["after"]) == d and row["completed"]
                    and set(states[row["after"][-1]]) == wanted
                    and all(target in states[a] and distance.get(a, 0) == d-i
                            for i, a in enumerate(row["after"], 1)), "broken or non-minimal continuation")
        else:
            require(len(row["after"]) == 1 and not row["completed"], "unplanned continuation")
            category = ("lost" if result == "lost" else "unchanged" if dest == s else
                        "blocked" if distance[dest] < 0 else "other")
        outcomes[category] += 1
        trace.append([row["trial"], s, k, dest, d, category])
    naive = {i for i, values in facts.items() if {"still_covered", "occupancy_changes"} <= values}
    alternatives = sorted(naive-advances)
    details = []
    for s, k in alternatives:
        target = active[s]
        other, = set(states[s]) - {target}
        op = graph["moves"][k]
        dest = transitions[s, k]
        details.append(dict(trial=rows[s, k]["trial"], source=s, action=k, dest=dest,
                            before=[graph["sites"][i] for i in states[s]], command=graph["bindings"][k],
                            after=[graph["sites"][i] for i in states[dest]],
                            self_only=all(t in ("lost", dest) for t in edges[dest]),
                            inferred_exchange=op[target] != target and op[other] == target))
    unreachable = Counter(sum(t not in ("lost", s) for t in edges[s]) for s, d in distance.items() if d < 0)
    exchanges = sum("still_covered" in f and "fixed_site" not in f for f in facts.values())
    return dict(starts=len(active), observed_edges=len(rows), outcomes=dict(outcomes),
                remaining=dict(Counter(distance.values())), inferred_exchanges=exchanges,
                suffix_actions=sum(len(rows[i]["after"]) for i in advances), nonfinishing_moves=dict(unreachable),
                naive=len(naive), alternatives=alternatives, counterexamples=details, trace=trace,
                **concepts(facts, advances), **refine(edges, distance, predecessors))
