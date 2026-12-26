"""Inverse policies over unordered occupation. Site, role and action keys are one based.
State IDs within the finite graph are zero based. A negative distance never denotes a path.
"""

from itertools import combinations
from math import comb

from tests.bench import v21_inverse_review as inverse
from tests.bench.v21_control_cap_inputs import stamp
from tests.bench.v21_unseen_protocol import require


ARMS = ("exact", "pooled")


def question_key(menu, model, question):
    """Reopen when the measured law, question or currently covered targets change.

    Do not replan every phase of an unchanged law. The competing arm will
    still receive the same cut if it has a question there.
    """
    ops = [(op["command"], op["move"], len(op["raw"]), op["alternatives"], op["blocks"])
           for op in model["operations"]]
    covered = sorted(set(question["start"]).intersection(question["targets"]))
    return stamp([menu, model["members"], ops, model["residual"]["mode"], question["color"],
                  question["refs"], question["relations"], question["targets"], covered])


def openings(meta, views, seen):
    """No data after this receipt is needed to decide if a comparison is due."""
    if not meta["consecutive"]:
        seen.clear()
    notes = []
    for arm in ARMS:
        view = views[arm]
        for rank, query in enumerate(view.get("goals", []), 1):
            if query["reason"] != "ready":
                continue
            signature = question_key(meta["menu"], view, query)
            key = arm, signature
            origin = seen.setdefault(key, meta["index"])
            notes.append(dict(arm=arm, rank=rank, signature=signature, first=origin))
    return notes


def graph_size(model, query):
    return comb(len(model["members"]), len(query["start"]))


def graph(model, query):
    cells = model["members"]
    moves = [[i-1 for i in op["move"]] for op in model["operations"]]
    targets = [i-1 for i in query["targets"]]
    states = list(combinations(range(len(cells)), len(query["start"])))
    ids = {state: i for i, state in enumerate(states)}
    table = [[ids[tuple(sorted(move[i] for i in state))] for move in moves] for state in states]
    subsets = [[i for i, state in enumerate(states) if goal in state] for goal in targets]
    return dict(cells=cells, moves=moves, states=[list(s) for s in states], table=table,
                targets=targets, subsets=subsets, color=query["color"])


def descending(table, distance, state):
    """Take the first available forward command that decreases native distance."""
    if distance[state] < 0:
        return None
    path = []
    while distance[state] > 0:
        action, state = next((k, j) for k, j in enumerate(table[state]) if distance[j] == distance[state]-1)
        path.append(action)
    return tuple(path)


def completion(table, distance, start, first):
    state = table[start][first]
    suffix = descending(table, distance, state)
    return None if suffix is None else (first, *suffix)


def earliest_stable(table, distance, held, start):
    """First possible persistent arrival along a jointly shortest path."""
    if distance[start] < 0:
        return None
    work = [(start, ())]
    seen = {start}
    for state, prefix in work:
        if held[state] == distance[state]:
            return dict(at=len(prefix), state=state,
                        keys=[k+1 for k in (*prefix, *descending(table, held, state))])
        for key, dest in enumerate(table[state]):
            if dest not in seen and distance[dest] == distance[state]-1:
                work.append((dest, (*prefix, key)))
                seen.add(dest)
    raise ValueError("missing shortest stable suffix")


def policy(g, query, cap):
    """Each scheduled physical sequence keeps all its semantic reasons."""
    table = g["table"]
    start = g["states"].index([i-1 for i in query["start"]])
    joint = cap["layers"][0]["distances"]
    length = joint[start]
    paths = {}

    def add(keys, reason, **attributes):
        if keys:
            paths.setdefault(tuple(keys), []).append(dict(reason=reason, **attributes))

    partial, alternatives, stable_paths = [], [], []
    covered = sorted(set(query["start"]).intersection(query["targets"]))
    for role, target in enumerate(query["targets"]):
        first, hold = (cap["layers"][2*role+i]["distances"] for i in (1, 2))
        stable = earliest_stable(table, joint, hold, start)
        if stable and stable["keys"]:
            add(stable["keys"], "stable", target=target, at=stable["at"])
            stable_paths.append((stable["at"], stable["keys"]))
        earliest = []
        for state, prefix in inverse.witnesses(table, first, start).items():
            keys = [k+1 for k in prefix]
            earliest.append(dict(state=state, keys=keys, remaining=joint[state], keep=hold[state]))
            if joint[state] < 0:
                add(keys, "partial_only", target=target, at=len(keys))
                continue
            add(keys+[k+1 for k in descending(table, joint, state)],
                "first_then_finish", target=target, at=len(keys))
            if hold[state] >= 0:
                add(keys+[k+1 for k in descending(table, hold, state)],
                    "first_then_keep", target=target, at=len(keys))
        # A position outside the holding domain is not evidence of a blocked route.
        partial.append(dict(target=target, first=first[start], stable=stable, witnesses=earliest,
                            holding=hold[start] if target in covered else None))
    if length > 0:
        chosen = min(stable_paths)[1]
        add(chosen, "selected")
    else:
        chosen = []
    if length != 0:
        for k, next_state in enumerate(table[start]):
            path = completion(table, joint, start, k)
            keys = [k+1] if path is None else [x+1 for x in path]
            alternatives.append(dict(key=k+1, state=next_state, remaining=joint[next_state],
                                     held=[t for t in covered if t-1 in g["states"][next_state]]))
            add(keys, "unreachable_probe" if path is None else "force_first", key=k+1)
    answer = dict(start=start, distance=length, count=str(inverse.count_paths(table, joint)[start]),
                  partial=partial, covered=covered, selected=chosen, alternatives=alternatives)
    return answer, paths


def final_support(model, query, keys, budget):
    """Bind edges lazily, retaining each choice across repeated uses.

    This answers final agreement including detours. Native conditioning on
    every intermediate forecast answers a different, stricter question.
    """
    ops = model["operations"]
    total = 1
    for op in ops:
        total *= int(op["alternatives"])
    domains = [{i: b["targets"] for b in op["blocks"] for i in b["sources"]} for op in ops]
    assigned = [{} for _ in ops]
    used = [set() for _ in ops]
    answer = [0, 0]
    work = 0

    def unfold(t, now, after, count):
        nonlocal work
        if work >= budget:
            return
        work += 1
        if t == len(keys):
            answer[int(sorted(now) == query["targets"])] += count
            return
        if len(after) == len(now):
            unfold(t+1, after, (), count)
            return
        op = keys[t]-1
        source = now[len(after)]
        if source in assigned[op] or source not in domains[op]:
            destination = assigned[op].get(source, source)
            unfold(t, now, (*after, destination), count)
            return
        options = [j for j in domains[op][source] if j not in used[op]]
        require(options and count % len(options) == 0, "lost correspondence mass")
        for destination in options:
            assigned[op][source] = destination
            used[op].add(destination)
            unfold(t, now, (*after, destination), count//len(options))
            used[op].remove(destination)
            del assigned[op][source]
            if work >= budget:
                break

    unfold(0, query["start"], (), total)
    return dict(yes=str(answer[1]), no=str(answer[0]), pending=str(total-sum(answer)), work=work)
