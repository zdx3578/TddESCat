"""Enumerate reachable joint inputs from the frozen concrete transition table."""

from scripts.v14_public_validation import semantic_digest
from scripts.v21_lift_conflicts import checked_probe_catalog, commands, require


def checked_trajectories(problem, members, initial, successor, guard):
    search = problem["trajectory"]
    scope = problem["scope"]
    proof = scope["proof"]
    inputs = proof.get("projected_inputs", {})
    frontier = set(inputs.get("frontier", ()))
    depth = inputs.get("prefix", {}).get("depth")
    enabled = {e["state"]: set(map(tuple, e["actions"])) for e in proof["enabled"]}
    hold, read = guard

    def domain(s):
        if not scope.get("task_domain"):
            return enabled[s]
        if s in proof["goal"]:
            return set()
        return {a for a in enabled[s] if successor([s], a)[0]}

    pending = [(members, [])]
    seen = {tuple(members)}
    blocked = []
    choices = []
    digest = semantic_digest(problem)
    for index, (states, path) in enumerate(pending, 1):
        if index == 1:
            probes = problem["probes"]
            domains = initial
        else:
            require(index <= len(search["tested"])+1, "untested reachable joint input")
            row = search["tested"][index-2]
            mapping = dict(zip(members, states, strict=True))
            cores = [dict(core=[mapping[s] for s in c["core"]]) for c in problem["cores"]]
            domains = commands(row["domains"])
            require(row["path"] == path and row["index"] == index and row["states"] == states
                    and row["cores"] == cores and list(domains) == states
                    and domains == {s: domain(s) for s in states}, "changed delayed member or command")
            probes = row["probes"]
            endpoint = dict(problem, inputs=[dict(state=s) for s in states], cores=cores, probes=probes,
                            scope=dict(scope, prefix=scope["prefix"] + path))
            eligible = checked_probe_catalog(endpoint, states, domains, [set(c["core"]) for c in cores],
                                              successor, guard, digest)
            for a, (marker, support) in eligible.items():
                after = marker["after"]
                order = (not after["certified"], after["rank"]+len(path) if after["certified"] else 0,
                         after["partial"], after["unresolved"], after["additional"], -after["guaranteed"],
                         -after["conditional_cores"], -after["conditional"], len(path))
                marker.update(trail=scope["prefix"]+path, route=index, origin=members)
                choices.append((order, (index, a), (marker, support)))
        if (frontier.intersection(states) or any(hold(s) is None for s in states) or
                set.intersection(*(enabled[s] for s in states)) - set.intersection(*domains.values())):
            blocked.append(dict(index=index, action=None, reason="open_scope"))
        for p in probes:
            a, reason = tuple(p["action"]), p["after"]["status"]
            if reason in ("incomplete_response", "partial_rule"):
                blocked.append(dict(index=index, action=list(a), reason=reason))
                continue
            if reason != "no_separation":
                continue
            outcomes = [successor([s], a)[0] for s in states]
            labels = set().union(*(r.keys() for r in outcomes))
            if depth is not None and len(scope["prefix"])+len(path)+1 >= depth:
                reason = "prefix_boundary"
            elif len(labels) != 1 or any(len(next(iter(r.values()))) != 1 for r in outcomes):
                reason = "branching"
            else:
                label, = labels
                targets = [next(iter(r[label])) for r in outcomes]
                if len(set(targets)) == 1:
                    continue
                if len(set(targets)) != len(states):
                    reason = "partial_merge"
                elif any(hold(s) is not True for s in states + targets) or any(read((s,))["lost"] for s in targets):
                    reason = "goal_or_preservation"
                else:
                    if tuple(targets) not in seen:
                        step = dict(action=list(a), label=label, states=states, targets=targets)
                        seen.add(tuple(targets))
                        pending.append((targets, [*path, step]))
                    continue
            blocked.append(dict(index=index, action=list(a), reason=reason))
    status = "separable" if choices else "open" if blocked else "no_path_in_scope"
    require(len(pending) == 1 + len(search["tested"]) and search["blocked"] == blocked
            and search["status"] == status, "changed path closure")
    return {key: pair for _, key, pair in sorted(choices, key=lambda item: item[0])}


def check_paid_trail(marker, proof):
    require(proof and "comparison" in proof, "delayed command has no complete preparation")
    nodes = {row["id"]: row for row in proof["nodes"]}
    at = nodes[proof["root"]]
    for step in marker["trail"]:
        require(at["action"] == step["action"] and len(at["branches"]) == 1 and
                at["branches"][0]["label"] == step["label"], "different delayed preparation")
        if "states" in step:
            targets = {s["state"]: s["targets"] for s in at["scopes"]}
            require(targets == {s: [t] for s, t in zip(step["states"], step["targets"], strict=True)},
                    "permuted delayed hypotheses")
        at = nodes[at["branches"][0]["next"]]
    require(at["action"] is None and at["belief"] == sorted(marker["members"]), "lost terminal explanation")


def check_realizations(problem, enabled, allowed, mapping, successor):
    """Reconstruct the quotient and the abstract command id in deterministic state order."""
    from fractions import Fraction

    scope = problem["scope"]
    proof = scope["proof"]
    goals = set(proof["goal"])
    states = set(proof["belief"])
    queue = list(states)
    domain = {}
    targets = {}
    for s in queue:
        domain[s] = set()
        if s in goals:
            continue
        for a in enabled[s]:
            outcomes, _ = successor([s], a)
            if not outcomes:
                continue
            domain[s].add(a)
            destinations = targets[s, a] = set().union(*outcomes.values())
            queue.extend(destinations - states)
            states.update(destinations)
    ordered = sorted(states, key=str)
    require(ordered == [c["state"] for c in scope["classes"]] and
            allowed == {s: domain[s] for s in allowed}, "changed task reachability or permitted intervention")
    classes = {c["state"]: c for c in scope["classes"]}
    menus = {r["state"]: r["labels"] for r in proof["observations"]}
    observations = {}
    for s, c in classes.items():
        require(c["queries"] and c["queries"][0] is (s in goals) and c["public"]
                and all(observations.setdefault(x, c["public"]) == c["public"] for x in menus[s]),
                "changed goal predicate or public condition")
    extra = {(r["state"], tuple(r["action"])): r for r in scope["special"]}
    require(extra.keys() <= targets.keys() and len(extra) == len(scope["special"]), "detached weighted command")

    def partition(signatures):
        codes = {}
        return {s: codes.setdefault(signatures[s], len(codes)+1) for s in ordered}

    cells = partition({s: semantic_digest([r["public"], r["queries"]]) for s, r in classes.items()})
    while True:
        tokens = {}
        bindings = {}
        for s in ordered:
            bindings[s] = {}
            for a in sorted(domain[s], key=repr):
                image = tuple(sorted({cells[t] for t in targets[s, a]}, key=str))
                facts = extra.get((s, a), {})
                mass = None
                if facts.get("weights") is not None:
                    weights = {int(t): Fraction(str(w)) for t, w in facts["weights"].items()}
                    total = sum(weights.values())
                    require(weights.keys() == targets[s, a] and min(weights.values()) >= 0 and total > 0,
                            "incomplete successor mass")
                    mass = tuple(sum(w for t, w in weights.items() if cells[t] == j)/total for j in image)
                key = a[0], facts.get("kind", "sufficient"), image, mass
                op = tokens.setdefault(key, len(tokens)+1)
                bindings[s].setdefault(op, set()).add(a)
        refined = partition({s: (cells[s], frozenset(bindings[s])) for s in ordered})
        if refined == cells:
            break
        cells = refined
    require(cells == {s: r["cell"] for s, r in classes.items()} and problem["token"] in tokens.values()
            and mapping == {s: bindings[s].get(problem["token"], set()) for s in mapping},
            "changed abstract command realization")
