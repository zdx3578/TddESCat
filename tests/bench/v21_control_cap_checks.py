"""Independent finite checks on native transcripts and selected policies."""

from collections import Counter, deque
from hashlib import sha256
from itertools import combinations, permutations, product
from math import factorial, prod
from pathlib import Path
import tomllib

from tests.bench import v21_inverse_review as inverse
from tests.bench.v21_control_cap_inputs import records, stamp
from tests.bench.v21_control_cap_pixels import labels
from tests.bench.v21_unseen_protocol import digest, require


def check_binding(row):
    """Rebuild the full correspondence via grouped signature equality."""
    request, actual = row["request"], row["result"]
    require(stamp(request) == row["key"], "mutated finite question")
    a, b = request["left"], request["right"]
    names = {i for i in range(1, len(a)+1)}
    require(sorted(request["move"]) == sorted(names) and Counter(a) == Counter(b), "nonbijection")
    pairs = sorted((i, j) for v in set(a)
                   for i in [k+1 for k, tag in enumerate(a) if tag == v]
                   for j in [k+1 for k, tag in enumerate(b) if tag == v])
    obtained = sorted(zip(actual["left"], actual["right"], strict=True))
    require(pairs == obtained, "wrong finite pullback")
    agreed = [i+1 for i, j in enumerate(request["move"]) if a[i] == b[j-1]]
    require(agreed == sorted(names) == sorted(actual["agreement"]), "wrong binding equalizer")
    require(labels([a])[0] == labels([actual["classes"]])[0], "wrong quotient partition")
    require(int(actual["count"]) == prod(factorial(v) for v in Counter(a).values()), "wrong multiplicity")
    text = ["binding", len(pairs), len(names), *actual["left"], *actual["right"],
            *actual["agreement"], *actual["classes"]]
    require(row["reply"] == " ".join(map(str, text))+"\n", "transcript differs")


def reconstruct(view, question):
    """Transport full pixel sets to determine transitions instead of projecting marks."""
    members = view["members"]
    cells = [set(map(tuple, group)) for group in members]
    owner = {p: n for n, group in enumerate(cells) for p in group}
    marked = list(combinations(range(len(members)), len(question["targets"])))
    ids = {state: i for i, state in enumerate(marked)}
    masks = [set().union(*(cells[i] for i in state)) for state in marked]
    maps = []
    table = [[] for _ in marked]
    for op in view["operations"]:
        move = [i-1 for i in op["move"]]
        transport = {tuple(a): tuple(b) for i, j in enumerate(move)
                     for a, b in zip(members[i], members[j], strict=True)}
        require(set(transport) == set(transport.values()) == set(owner), "partial transport")
        maps.append(move)
        for source, mask in enumerate(masks):
            transported = {transport[p] for p in mask}
            slot = ids[tuple(sorted({owner[p] for p in transported}))]
            require(masks[slot] == transported, "noncommuting abstraction")
            table[source].append(slot)
    targets = [i-1 for i in question["targets"]]
    groups = [[n for n, mask in enumerate(masks) if cells[target] <= mask] for target in targets]
    return dict(states=[list(s) for s in marked], cells=members, moves=maps, subsets=groups,
                targets=targets, table=table, color=question["color"])


class Diagrams:
    def __init__(self, folder, project, gap):
        self.lookup = {}
        self.already = set()
        self.counts = Counter()
        config = tomllib.loads((project/"config/v21_local_run.toml").read_text())["versions"]
        for row in records(folder/"native.jsonl.gz"):
            key = row["key"]
            require(key not in self.lookup, "duplicated native operation")
            if row["kind"] == "binding":
                check_binding(row)
                self.counts["bindings"] += 1
            else:
                info = row["result"]
                require(row["kind"] == "layers" and
                        sha256(row["request"].encode()).hexdigest() == key == info["input_sha256"]
                        and sha256(row["reply"].encode()).hexdigest() == info["output_sha256"],
                        "unbound native operation")
                require(len(row["request"].encode()) == info["input_bytes"] and
                        len(row["reply"].encode()) == info["output_bytes"] and info["stderr_bytes"] == 0,
                        "incorrect native costs")
                require(info["implementation"] == digest(Path(inverse.__file__).with_suffix(".g"))
                        and info["binary"] == digest(gap) and
                        all(info["versions"][k] == config[k] for k in inverse.PACKAGES[:3]),
                        "unrecognized GAP build")
                self.counts["layers"] += 1
            self.lookup[key] = row

    def binding(self, key, req):
        item = self.lookup[key]
        require(item["kind"] == "binding" and item["request"] == req, "bound to different readings")
        self.already.add(key)
        self.counts["binding_queries"] += 1
        return int(item["result"]["count"])

    def graph(self, key, data):
        item = self.lookup[key]
        request = inverse.wire(data)
        require(item["kind"] == "layers" and request == item["request"].encode(), "wrong state dynamics")
        info = item["result"]
        if key not in self.already:
            versions, joint, layers, proof = inverse.projections(data, item["reply"])
            require(dict(zip(inverse.PACKAGES, versions, strict=True)) == info["versions"] and
                    joint == info["joint"] and layers == info["layers"] and proof == info["projection"] and
                    len(data["targets"])-1 == info["pullbacks"], "layer transcript differs")
            direct = inverse.check_distances(data, info)
            self.counts.update({k: v for k, v in direct.items() if k != "elapsed_ns"})
            self.counts["pullbacks"] += info["pullbacks"]
            self.already.add(key)
        self.counts["layer_queries"] += 1
        return info


def paths_to(table, start, query, held=None):
    """BFS first encounters, independent of all distance labels. Preserve distinct stops."""
    if held is not None and start not in held:
        return {}
    paths = {}
    queue = deque([(start, [])])
    seen = {start}
    first = None
    while queue:
        state, path = queue.popleft()
        if first is not None and len(path) > first:
            break
        if state in query:
            first = len(path)
            paths[state] = path
            continue
        for k, dest in enumerate(table[state], 1):
            if dest not in seen and (held is None or dest in held):
                seen.add(dest)
                queue.append((dest, path+[k]))
    return paths


def first_path(table, start, query, held=None):
    return next(iter(paths_to(table, start, query, held).values()), None)


def direct_count(table, start, target):
    """Forward path multiplicity including distinct commands with the same successor."""
    counts = Counter({start: 1})
    covered = set()
    while counts:
        if target in counts:
            return counts[target]
        covered.update(counts)
        layer = Counter()
        for state, count in counts.items():
            for after in table[state]:
                if after not in covered:
                    layer[after] += count
        counts = layer
    return 0


def check_policy(data, question, result, cap):
    table, states = data["table"], data["states"]
    start = states.index([i-1 for i in question["start"]])
    aim = states.index([i-1 for i in question["targets"]])
    joint = cap["layers"][0]["distances"]
    length = joint[start]
    answer = result["answer"]
    covered = sorted(set(question["start"]).intersection(question["targets"]))
    require(answer["start"] == start and answer["distance"] == length and answer["covered"] == covered and
            int(answer["count"]) == direct_count(table, start, aim), "wrong shortest answer")
    require(len(answer["partial"]) == len(question["targets"]), "missing partial question")
    horizon = {}
    proposals = {}

    def candidate(path, reason, **kw):
        if path:
            proposals.setdefault(tuple(path), []).append(dict(reason=reason, **kw))

    stable = []
    for rank, target in enumerate(question["targets"]):
        part = answer["partial"][rank]
        allowed = set(data["subsets"][rank])
        keep = cap["layers"][2*rank+2]["distances"]
        earliest = paths_to(table, start, allowed)
        d = len(next(iter(earliest.values()))) if earliest else -1
        require(part["first"] == d and part["target"] == target and
                part["holding"] == (keep[start] if start in allowed else None), "incorrect partial distance")
        expected = []
        if length >= 0:
            # No inverse descent. Compute all forward shortest prefixes and
            # test whether the remaining constrained suffix fits the budget.
            if not horizon:
                horizon[start] = []
                queue = [start]
                for state in queue:
                    path = horizon[state]
                    if len(path) == length:
                        continue
                    for k, after in enumerate(table[state], 1):
                        if after not in horizon:
                            horizon[after] = path+[k]
                            queue.append(after)
            when, opening, state = min((len(p), p, i) for i, p in horizon.items()
                                       if i in allowed and keep[i] >= 0 and len(p)+keep[i] == length)
            seq = opening+first_path(table, state, {aim}, allowed)
            require(part["stable"] == dict(at=when, keys=seq, state=state), "late or invalid stable arrival")
            candidate(seq, "stable", target=target, at=when)
            stable.append((when, seq))
        else:
            require(part["stable"] is None, "fabricated stable route")
        for state, keys in earliest.items():
            next_goal = first_path(table, state, {aim})
            locked = first_path(table, state, {aim}, allowed)
            expected.append(dict(keys=keys, state=state, remaining=joint[state], keep=keep[state]))
            if next_goal is None:
                candidate(keys, "partial_only", target=target, at=d)
            else:
                candidate(keys+next_goal, "first_then_finish", target=target, at=d)
                if locked is not None:
                    candidate(keys+locked, "first_then_keep", target=target, at=d)
        require(expected == part["witnesses"], "wrong first-arrival states")
    selected = min(stable)[1] if length > 0 else []
    require(answer["selected"] == selected, "wrong primary command sequence")
    candidate(selected, "selected")
    firsts = []
    if length:
        for key, after in enumerate(table[start], 1):
            suffix = first_path(table, after, {aim})
            firsts.append(dict(key=key, state=after, remaining=joint[after],
                               held=[t for t in covered if t-1 in states[after]]))
            candidate([key]+(suffix or []), "unreachable_probe" if suffix is None else "force_first", key=key)
    require(firsts == answer["alternatives"], "missing first-action comparison")
    actual = [(tuple(b["keys"]), b["roles"]) for b in result["branches"]]
    require(actual == sorted(proposals.items()), "missing or duplicate path")


def assignments(view):
    """Independent audit for bounded cases only, without expanding unneeded colour states."""
    ops = view["operations"]
    choices = []
    for op in ops:
        blocks = op["blocks"]
        moving = [b for b in blocks if len(b["sources"]) > 1]
        options = []
        for selections in product(*(permutations(b["targets"]) for b in moving)):
            move = op["move"][:]
            for block, choice in zip(moving, selections, strict=True):
                for source, dest in zip(block["sources"], choice, strict=True):
                    move[source-1] = dest
            options.append(move)
        choices.append(options)
    return product(*choices)


def trajectory(diagrams, view, requests, question, result, branch, vectors, budget):
    marks = [[x == question["color"] for x in frame] for frame in vectors]
    route = [[j+1 for j, value in enumerate(marked) if value] for marked in marks]
    require(route == branch["occupied"], "different abstract trajectory")
    expected = dict(occupancy=1, contents=1)
    evidence = branch["evidence"]
    cases = 1
    for k, (op, req, refs) in enumerate(zip(view["operations"], requests, evidence["components"], strict=True), 1):
        cases *= diagrams.binding(result["support"]["bindings"][k-1], req)
        indices = [t for t, key in enumerate(branch["keys"]) if key == k]
        for label, readings in (("occupancy", marks), ("contents", vectors)):
            signatures = []
            for name, offset in (("left", 0), ("right", 1)):
                signatures.append([(group, *(readings[i+offset][slot-1] for i in indices))
                                   for group, slot in zip(req[name], op["bindings"], strict=True)])
            a, b = labels(signatures)
            key = refs[label]
            expected[label] *= diagrams.binding(key, dict(left=a, right=b, move=req["move"]))
    require(all(int(evidence[k]) == v for k, v in expected.items()) and
            0 < expected["contents"] <= expected["occupancy"] <= cases, "wrong compatible forecasts")
    final = branch["final"]
    require(cases == int(result["support"]["alternatives"]) and int(final["pending"]) == 0
            and int(final["no"])+int(final["yes"]) == cases and cases <= budget,
            "unresolved final support exceeds independent audit budget")
    wins = 0
    for moves in assignments(view):
        slots = question["start"]
        for key in branch["keys"]:
            slots = [moves[key-1][n-1] for n in slots]
        wins += sorted(slots) == question["targets"]
    require(wins == int(final["yes"]), "wrong final support")
    diagrams.counts.update(complete_ambiguity_cases=cases, complete_ambiguity_wins=wins)
