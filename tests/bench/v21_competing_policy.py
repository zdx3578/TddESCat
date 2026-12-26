"""Conditional control from finite measured permutations, before any intervention."""

from collections import Counter, deque
from math import prod

from tests.bench.v21_competing_graphs import images, layout, mass, normalize
from tests.bench.v21_control_cap_inputs import stamp
from tests.bench.v21_unseen_protocol import require


def before(plan):
    height, width = plan["extent"]
    require(height*width == len(plan["reference"]), "changed image")
    return tuple(plan["reference"][y+height*x] for x, y in plan["sites"])


def occupancy(values, color):
    return tuple(i for i, v in enumerate(values, 1) if v == color)


def condition(op, move):
    """Retain the preferred completion where compatible, otherwise use a canonical matching."""
    result = list(range(1, len(move)+1))
    for x, y in op:
        proposed = tuple(move[i-1] for i in x)
        for i, j in zip(x, proposed if tuple(sorted(proposed)) == y else y, strict=True):
            result[i-1] = j
    return tuple(result)


def nominal_distance(moves, start, goal):
    distance = {start: 0}
    todo = deque([start])
    while todo:
        v = todo.popleft()
        if v == goal:
            return distance[v]
        for move in moves:
            nxt = tuple(sorted(move[i-1] for i in v))
            if nxt not in distance:
                distance[nxt] = distance[v]+1
                todo.append(nxt)
    return -1


def closed_set(ops, start, goal, n, limit):
    """Find a site subset admitting a preserving completion of every command.

    Equal source and destination counts inside each signature block are
    necessary and sufficient to choose such a completion. Failure to find
    this certificate says nothing about reachability.
    """
    equations = [(set(x), set(y)) for op in ops for x, y in op]
    slots = set(range(1, n+1))
    todo = [({i}, set(goal)) for i in sorted(set(start)-set(goal))]
    work = 0
    while todo and work < limit:
        yes, no = todo.pop()
        work += 1
        feasible = True
        size = -1
        while feasible and size != len(yes)+len(no):
            size = len(yes)+len(no)
            for x, y in equations:
                lo, hi = max(len(x & yes), len(y & yes)), min(len(x-no), len(y-no))
                if lo > hi:
                    feasible = False
                    break
                if lo == hi:
                    for z in (x, y):
                        if len(z-no) == lo:
                            yes.update(z-no)
                        if len(z & yes) == hi:
                            no.update(z-yes)
        if not feasible or yes & no:
            continue
        if len(yes)+len(no) == n:
            require(set(start) & yes and not set(goal) & yes, "bad separating set")
            return tuple(sorted(yes)), work
        free = min(slots-yes-no)
        todo.extend([(yes | {free}, no.copy()), (yes.copy(), no | {free})])
    return None, work


def preserving(ops, cut):
    inside = set(cut)
    fixed = []
    for op in ops:
        result = []
        for a, b in op:
            for domain in (True, False):
                x = [i for i in a if (i in inside) == domain]
                y = [j for j in b if (j in inside) == domain]
                result.extend(((i,), (j,)) for i, j in zip(x, y, strict=True))
        fixed.append(normalize(result))
    return tuple(fixed)


def order(node):
    """Compare finite assignment counts, without treating them as probabilities."""
    return (-node["covered"], node["worst"], node["total_steps"], node["reads"], node.get("key", 0))


def status(node):
    if node["covered"] == 0:
        return "no_policy"
    if node["covered"] < node["worlds"]:
        return "conditional"
    return "fixed" if node["kind"] == "tail" else "all_branches"


def descend(graph, state, priority, total):
    plan = graph.shortest(state, priority)
    if plan is None:
        return dict(kind="unresolved", graph=graph.key, worlds=total, covered=0, worst=0, total_steps=0, reads=0)
    length = len(plan["keys"])
    return dict(kind="tail", worlds=total, covered=total, worst=length, total_steps=length*total, reads=0, **plan)


class Planner:
    """Try one measured command for a bounded number of public readings.

    The same command may repeat while it distinguishes witnesses. Other
    commands remain uncertain. Its conditional suffix must preserve the
    entire target occupation at every step for *all* remaining assignments.
    """

    def __init__(self, graphs, *, probes=2, outcomes=256, nodes=1024):
        self.graphs = graphs
        self.probes, self.outcomes, self.nodes = probes, outcomes, nodes
        self.cost = Counter()
        self.cache = {}

    def branch(self, ops, values, j, depth, capacity):
        n = len(values)
        current = occupancy(values, self.color)
        worlds = prod(map(mass, ops))
        policy = self.graphs.build(n, self.goal, ops)
        tail = descend(policy, current, (), worlds)
        if depth == 0 or tail["covered"] and tail["worst"] <= 1 or mass(ops[j]) == 1:
            return tail
        outcomes = images(ops[j], values, self.outcomes)
        if outcomes is None or len(outcomes) > capacity[0]:
            self.cost["budget_rejections"] += 1
            return tail
        capacity[0] -= len(outcomes)
        self.cost["possible_readings"] += len(outcomes)
        if tuple(outcomes) == (values,):
            return tail
        # Even a fully observed completion cannot beat its own shortest
        # distance. Avoid expanding a further probe when that bound is tight.
        if tail["covered"]:
            fixed = [condition(op, move) for op, move in zip(ops, self.moves, strict=True)]
            if nominal_distance(fixed, current, self.goal) == tail["worst"]:
                self.cost["tight"] += 1
                return tail
        children = []
        for after, split in sorted(outcomes.items()):
            next_ops = (*ops[:j], split, *ops[j+1:])
            future = self.branch(next_ops, after, j, depth-1, capacity)
            children.append(dict(values=list(after), next=future))
        require(sum(child["next"]["worlds"] for child in children) == worlds, "missing public branch")
        valid = [item["next"] for item in children if item["next"]["covered"]]
        if not valid:
            return tail
        alternative = dict(kind="read", key=j+1, graph=policy.key, worlds=worlds, children=children,
                           covered=sum(node["covered"] for node in valid), reads=1+sum(n["reads"] for n in valid),
                           total_steps=sum(node["total_steps"]+node["covered"] for node in valid),
                           worst=1+max(node["worst"] for node in valid))
        return min(tail, alternative, key=order)

    def solve(self, plan):
        ops = layout(plan)
        values = before(plan)
        n = len(values)
        q = plan["question"]
        self.color = q["color"]
        self.goal = tuple(q["targets"])
        self.moves = tuple(map(tuple, plan["moves"]))
        start = occupancy(values, self.color)
        require(list(start) == q["start"] and start != self.goal and not q.get("components"), "unhandled role")
        key = (ops, self.color, self.goal, self.moves, values, tuple(plan["path"]))
        self.cost["queries"] += 1
        if key in self.cache:
            return self.cache[key]
        worlds = prod(map(mass, ops))
        uniform = descend(self.graphs.build(n, self.goal, ops), start, plan["path"], worlds)
        lower = nominal_distance(self.moves, start, self.goal)
        require(lower == len(plan["path"]), "preferred distance differs")
        options = [uniform]
        counterexample = None
        if not uniform["covered"] or uniform["worst"] > lower:
            if not uniform["covered"]:
                cut, work = closed_set(ops, start, self.goal, n, self.nodes)
                self.cost["cut_nodes"] += work
                if cut:
                    witness = self.graphs.build(n, self.goal, preserving(ops, cut))
                    require(witness.distance[witness.graph.index[start]] < 0, "inconsistent separating set")
                    counterexample = dict(cut=list(cut), graph=witness.key)
            for j, op in enumerate(ops):
                if mass(op) > 1:
                    options.append(self.branch(ops, values, j, self.probes, [self.nodes]))
        chosen = min(options, key=order)
        require(not counterexample or chosen["covered"] < worlds, "unreachable witness was ignored")
        if chosen["covered"] == worlds:
            require(chosen["worst"] >= lower, "invalid guarantee")
        self.cost["distinct"] += 1
        summary = dict(uniform=uniform, selected=chosen, counterexample=counterexample, preferred=lower,
                       status=status(chosen), optimal=chosen["covered"] == worlds and chosen["worst"] == lower,
                       alternatives=[{k: v for k, v in b.items() if k not in ("children", "keys", "occupied")}
                                     for b in options])
        summary["id"] = stamp(summary)
        self.cache[key] = summary
        return summary
