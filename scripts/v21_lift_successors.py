"""Check every declared alternative, including omitted portions of a public reply."""

from collections import defaultdict
from functools import cache

from scripts.v14_public_validation import semantic_digest
from scripts.v19_family_audit import replay_tree
from scripts.v21_policy_conflicts import minimal_cores


def require(condition, reason):
    if not condition:
        raise ValueError("Joint successor " + reason)


def guarded_solver(proof, successor):
    inputs = proof.get("projected_inputs", {})
    boundary = inputs.get("contact_boundary")
    frontier = set(inputs.get("frontier", []))
    goal = set(proof["goal"])
    enabled = {r["state"]: set(map(tuple, r["actions"])) for r in proof["enabled"]}

    def hold(s):
        return True if boundary is None else boundary["rows"][s-1]["maintain"]

    if boundary is not None:
        require(boundary["scope"]["phase"] == "command_boundary", "unsupported preservation domain")
        for s in enabled:
            settled = boundary["rows"][s-1]["settled"]
            if hold(s) is None or s in goal and settled is None:
                frontier.add(s)
            if hold(s) is not True or settled is not True:
                goal.discard(s)
    possible = set(proof["goal"]) | frontier
    edges = {(r["state"], tuple(r["action"])): r for r in proof["transitions"]}
    parents = defaultdict(set)
    for s, commands in enabled.items():
        for a in commands:
            row = edges.get((s, a))
            if not row or not row["complete"] or row["failed"] or row["domain"] != "proven":
                possible.add(s)
            if row:
                for t in row["successors"]:
                    parents[t].add(s)
    queue = list(possible)
    for t in queue:
        for s in parents[t] - possible:
            possible.add(s)
            queue.append(s)

    @cache
    def solve(states):
        initial = frozenset(states)
        lost = sorted(initial - possible)
        broken = [s for s in states if hold(s) is False]
        if lost or broken:
            return dict(status="lost", lost=lost, broken=broken, rank=None)
        # Construct only the belief graph reachable from this child. A
        # transition requiring unknown preservation cannot certify a path.
        graph, ranks = {}, {}
        queue = [initial]
        discovered = {initial}
        missing = False
        for cell in queue:
            missing |= bool(frontier & cell)
            alternatives = graph[cell] = []
            if cell <= goal:
                ranks[cell] = 0
                if cell != initial:
                    continue
            for a in set.intersection(*(enabled[s] for s in cell)):
                branches, _ = successor(cell, a)
                if (not branches or any(hold(s) is not True for s in cell)
                        or any(hold(t) is not True for child in branches.values() for t in child)):
                    missing = True
                    continue
                alternatives.append(set(branches.values()))
                for child in branches.values():
                    if child not in discovered:
                        discovered.add(child)
                        queue.append(child)
        while initial not in ranks:
            ready = {cell: min(1 + max(ranks[child] for child in action)
                               for action in actions if action <= ranks.keys())
                     for cell, actions in graph.items() if cell not in ranks and any(
                         action <= ranks.keys() for action in actions)}
            if not ready:
                break
            ranks.update(ready)
        status = "solved" if initial in ranks else "open" if missing else "conflict"
        return dict(status=status, lost=lost, broken=broken, rank=ranks.get(initial))

    def inspect(cell):
        status = solve(cell)["status"]
        return "conflict" if status == "lost" else status

    @cache
    def read(states):
        return dict(states=list(states), family=minimal_cores(inspect, states), **solve(states))

    return hold, read


def read_classes(proof, labels):
    yield from (dict(mask=7, labels=[label]) for label in labels)
    if views := proof.get("projected_inputs", {}).get("views"):
        fields = {semantic_digest({k: v[k] for k in ("frame", "shape", "actions")}):
                  (v["frame"], tuple(v["shape"]), tuple(v["actions"])) for v in views}
        for mask in range(1, 7):
            groups = defaultdict(list)
            for label in labels:
                groups[tuple(value for i, value in enumerate(fields[label]) if mask & (1 << i))].append(label)
            for members in groups.values():
                yield dict(mask=mask, labels=members)
    yield dict(mask=0, labels=labels)


def verify_support(proof, p, action):
    edges = {(r["state"], tuple(r["action"])): r for r in proof["transitions"]}
    labels = {r["state"]: r["labels"] for r in proof["observations"]}
    bindings = {(r["state"], tuple(r["action"])): r for r in proof.get("projected_inputs", {}).get("bindings", [])}
    closed = True
    for row in p["support"]:
        edge = edges.get((row["state"], action)) or {}
        destinations = edge.get("successors", [])
        complete = bool(destinations and edge["domain"] == "proven" and edge["complete"]
                        and not edge["failed"] and all(labels[t] for t in destinations))
        outcomes = sorted({label for t in destinations for label in labels[t]})
        reads = edge.get("reads", [])
        if rule := bindings.get((row["state"], action), {}).get("binding"):
            full = bindings[1, action]
            closed &= {e["target"] for e in full["edges"] if e["rule"] == rule} == set(destinations)
            sources = {ref for r in full["receipts"] if r["rule"] == rule for ref in r["reads"]}
            reads = sorted(sources | {rule} | {r for r in reads if r.startswith("projection-refutation:")})
        require(complete is row["complete"] and row["labels"] == outcomes and row["reads"] == reads,
                "changed the unselected action's reads or response")
    return closed


def check_after(problem, p, action, cores, successor, guard, usable):
    proof = problem["scope"]["proof"]
    complete = verify_support(proof, p, action)
    blocked = ("pending_family" if problem["status"] != "closed" else
               "missing_realization" if any(len(c) == 1 for c in cores) else
               "incomplete_response" if p["worst"] is None else "partial_rule" if not complete else
               "no_separation" if not usable else None)
    after = p["after"]
    if blocked:
        require(after == dict(status=blocked), "incorrect reason for non-dispatch")
        return False, (1, repr(action))
    roots = [r["state"] for r in problem["inputs"]]
    hold, read = guard
    replies, _ = successor(roots, action)
    require(replies, "missing complete action")
    source = defaultdict(set)
    for s in roots:
        for targets in successor([s], action)[0].values():
            for t in targets:
                source[t].add(s)
    cells, ids, branches = [], {}, []
    for row in read_classes(proof, sorted(replies)):
        targets = tuple(sorted(set().union(*(replies[x] for x in row["labels"]))))
        live = [s for s in roots if any(s in source[t] for t in targets)]
        retained = [i for i, core in enumerate(cores, 1) if core.issubset(live)]
        if targets not in ids:
            cell = read(targets)
            conflicts = []
            for blocked_set in cell["family"]["cores"]:
                parents = sorted(set().union(*(source[t] for t in blocked_set)))
                inherited = [i for i, core in enumerate(cores, 1) if core.issubset(parents)]
                conflicts.append(dict(core=blocked_set, parents=parents, inherited=inherited, added=not inherited))
            require(len(cells) < len(after["cells"]), "dropped policy cell")
            tree = after["cells"][len(cells)]["tree"]
            if cell["status"] == "solved":
                rank, ok = replay_tree(tree, dict(proof, belief=list(targets)), successor)
                require(ok and rank == cell["rank"], "unverified policy or nonminimal worst rank")
            else:
                require(tree == [], "policy claimed for unresolved successor")
            cells.append(dict(cell, conflicts=conflicts, tree=tree))
            ids[targets] = len(cells)
        branches.append(dict(row, survivors=live, remaining=retained, cell=ids[targets]))
    depth = proof.get("projected_inputs", {}).get("prefix", {}).get("depth")
    remaining = None if depth is None else depth - len(problem["scope"]["prefix"]) - 1
    lost = any(c["status"] == "lost" for c in cells) or any(hold(s) is False for s in roots)
    solved = all(c["status"] == "solved" for c in cells) and all(hold(s) is True for s in roots)
    partial = any(c["family"]["status"] != "closed" for c in cells)
    rank = max(c["rank"] for c in cells) if solved else None
    certified = solved and (remaining is None or rank <= remaining)
    sizes = [len(b["survivors"]) for b in branches if b["mask"] == 7]
    n = len(roots)
    more = max(sum(r["added"] for r in c["conflicts"]) for c in cells)
    unresolved = max(len(c["conflicts"]) for c in cells)
    status = ("necessary_loss" if lost else "common_policy" if certified else "deadline" if solved else
              "open" if partial else "no_common_policy")
    expected = dict(status=status, cells=cells, branches=branches, remaining=remaining, rank=rank, certified=certified,
                    partial=partial, additional=more, unresolved=unresolved, conditional=n-max(sizes), guaranteed=0,
                    best=n-min(sizes), bits_log2=[n, n], readable_bits_log2=[n, max(sizes)],
                    conditional_cores=len(cores)-p["worst"], guaranteed_cores=0)
    require(semantic_digest(after) == semantic_digest(expected), "changed a policy, hidden response or worst bound")
    key = (0, not certified, rank if certified else 0, partial, unresolved, more, 0,
           -expected["conditional_cores"], -expected["conditional"], repr(action))
    return not lost, (1, repr(action)) if lost else key
