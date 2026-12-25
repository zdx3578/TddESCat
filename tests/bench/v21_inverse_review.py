"""Seal an exhaustive, finite control study from the Julia solver's published maps.

Runtime code does not import this module. Slot and operator IDs in this review
are zero based. Julia arrays and the private GAP wire are one based. Only the
three boundary conversions in model(), native() and study() change numbering.
"""
import argparse
from collections import Counter, deque
import gzip
from hashlib import sha256
from itertools import combinations
import json
from math import comb
from pathlib import Path
import subprocess
import time
import tomllib


PACKAGES = ("gap", "CAP", "FinSetsForCAP", "MonoidalCategories", "CartesianCategories", "Toposes", "ToolsForHomalg")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def encode(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def save(path, data):
    with path.open("xb") as stream:
        stream.write(encode(data) + b"\n")


def columns(members, stage):
    h, w = stage["extent"]
    pixels = stage["reference"]
    require(len(pixels) == h*w and all(0 <= x < w and 0 <= y < h for group in members for x, y in group),
            "reference extent differs")
    return [[pixels[x*h+y] for x, y in group] for group in members]


def model(stage, bound):
    """Check support, translation of every member and the full joint action."""
    q = stage["question"]
    require("components" not in q and not stage["report"]["projection"]["required"]
            and not stage["report"]["projection"]["unknown"], "expected a single unguarded label")
    cells, sites = stage["members"], stage["sites"]
    n = len(cells)
    positions = list(range(n))
    require(len(sites) == n and all(g and g[0] == p for p, g in zip(sites, cells, strict=True)),
            "missing role or origin")
    require(sum(map(len, cells)) == len({tuple(point) for group in cells for point in group}),
            "duplicate member")
    targets = [i-1 for i in q["targets"]]
    require(len(set(targets)) == len(targets) > 0 and set(targets) <= set(positions), "invalid targets")
    require(comb(n, len(targets)) <= bound, "finite review budget exceeded")
    offsets = [[(x-x0, y-y0) for x, y in group] for (x0, y0), group in zip(sites, cells, strict=True)]
    bindings = stage["bindings"]
    require(len({tuple(cmd) for cmd in bindings}) == len(bindings) == len(stage["moves"]) > 0,
            "missing or duplicate binding")
    moves = []
    for command, move in zip(bindings, stage["moves"], strict=True):
        action, x, y = command
        require(action in stage["menu"] and ((action in range(1, 6) and x == y == -1) or
                (action == 6 and 0 <= x < 64 and 0 <= y < 64)), "illegal command")
        indices = [i-1 for i in move]
        require(sorted(indices) == positions and all(offsets[i] == offsets[j] for i, j in enumerate(indices)),
                "non-bijective action or inconsistent role transport")
        moves.append(indices)
    states = list(combinations(positions, len(targets)))
    number = {s: i for i, s in enumerate(states)}
    table = [[number[tuple(sorted(p[i] for i in s))] for p in moves] for s in states]
    subsets = [[i for i, s in enumerate(states) if point in s] for point in targets]
    return dict(cells=cells, sites=sites, bindings=bindings, moves=moves, targets=targets,
                color=q["color"], states=[list(s) for s in states], table=table, subsets=subsets)


def projections(graph, output):
    """Check both pullback legs and every inverse image using a pixel transport.

    A state reads a set of sites with indistinguishable content. Transport its
    entire member set before reading the destination. The inverse lookup is
    derived from that operation, independent of the abstract transition table.
    """
    lines = iter(line.split() for line in output.splitlines())
    header = next(lines)
    require(header[0] == "native", "invalid GAP output")
    groups = graph["cells"]
    site = {tuple(p): i for i, cells in enumerate(groups) for p in cells}
    positions = {tuple(s): i for i, s in enumerate(graph["states"])}
    counters = Counter()
    predecessors = []
    for k, move in enumerate(graph["moves"]):
        transport = {tuple(p): tuple(q) for i, j in enumerate(move)
                     for p, q in zip(groups[i], groups[j], strict=True)}
        require(set(transport) == set(transport.values()) == set(site), "non-bijective role transport")
        previous = {}
        for s, state in enumerate(graph["states"]):
            pixels = {transport[tuple(p)] for i in state for p in groups[i]}
            occupied = tuple(sorted({site[p] for p in pixels}))
            require(occupied in positions and len(pixels) == sum(len(groups[i]) for i in occupied),
                    "partial role after transport")
            dest = positions[occupied]
            require(dest == graph["table"][s][k] and dest not in previous, "projection does not commute")
            previous[dest] = s
            counters.update(dict(actions=1, cell_transports=len(pixels)))
        predecessors.append(previous)

    joint, *parts = graph["subsets"]
    for part in parts:
        legs = []
        for label, target in (("left", joint), ("right", part)):
            name, *entries = next(lines)
            require(label == name and all(1 <= int(x) <= len(target) for x in entries), "invalid pullback leg")
            legs.append([target[int(x)-1] for x in entries])
            counters["leg_maps"] += 1
            counters["leg_members"] += len(entries)
        joint = sorted(set(joint).intersection(part))
        require(legs[0] == legs[1] and sorted(legs[0]) == joint, "pullback does not commute")
    meet = next(lines)
    require(meet == ["joint_ids", str(len(parts)), *(str(i+1) for i in joint)], "incorrect pullback")
    pending, layers = [], []
    for name, *row in lines:
        if name == "inverse":
            pending.append(list(map(int, row)))
            continue
        queries, *distances = map(int, row)
        require(len(distances) == len(positions) and queries == len(pending)
                and queries == len(predecessors)*(1+max(distances)), "missing inverse image")
        levels = {}
        for i, value in enumerate(distances):
            levels.setdefault(value, []).append(i)
        for index, (d, k, *members) in enumerate(pending):
            require((d, k-1) == divmod(index, len(predecessors)), "missing inverse query")
            expected = sorted(predecessors[k-1][j]+1 for j in levels[d])
            require(members == expected, "wrong native equalizer")
            counters["equalizers"] += 1
            counters["inverse_members"] += len(expected)
        pending.clear()
        layers.append(dict(name=name, queries=queries, distances=distances))
    require(not pending, "unclosed native layer")
    return header[1:], joint, layers, dict(counters)


def wire(graph):
    table, subsets = graph["table"], graph["subsets"]
    rows = [[len(table), len(table[0]), len(subsets)]]
    for column in (*zip(*table, strict=True), *subsets):
        rows.append([i+1 for i in column])
    return "".join(" ".join(map(str, row))+"\n" for row in rows).encode()


def native(graph, gap, roots, config, directory):
    content = wire(graph)
    program = Path(__file__).with_suffix(".g")
    directory.mkdir()
    args = [str(gap), "-l", roots, "-b", "-q", "-r", "-A", "--quitonbreak", "--alwaystrace", str(program)]
    (directory/"input.txt").write_bytes(content)
    save(directory/"command.json", args)
    start = time.perf_counter_ns()
    proc = subprocess.run(args, input=content, capture_output=True)
    elapsed = time.perf_counter_ns()-start
    (directory/"output.txt").write_bytes(proc.stdout)
    (directory/"error.log").write_bytes(proc.stderr)
    proc.check_returncode()
    packages_seen, joint, layers, proof = projections(graph, proc.stdout.decode())
    versions = dict(zip(PACKAGES, packages_seen, strict=True))
    wanted = tomllib.loads(config.read_text())["versions"]
    require(all(versions[p] == wanted[p] for p in PACKAGES[:3]), "wrong native version")
    return dict(versions=versions, pullbacks=len(graph["subsets"])-1, joint=joint, layers=layers, projection=proof,
                elapsed_ns=elapsed, binary=digest(gap), implementation=digest(program),
                input_sha256=sha256(content).hexdigest(), output_sha256=sha256(proc.stdout).hexdigest(),
                input_bytes=len(content), output_bytes=len(proc.stdout), stderr_bytes=len(proc.stderr))


def forward(table, start, goals, *, allowed=None, sticky=None, costs=None):
    """Independent forward BFS. Once a sticky predicate holds it may never be released."""
    if allowed is not None and start not in allowed:
        return -1
    seen = {start}
    queue = deque([(start, 0)])
    edges = 0
    while queue:
        state, depth = queue.popleft()
        if state in goals:
            break
        for dest in table[state]:
            edges += 1
            if (dest in seen or (allowed is not None and dest not in allowed)
                    or (sticky is not None and state in sticky and dest not in sticky)):
                continue
            seen.add(dest)
            queue.append((dest, depth+1))
    else:
        depth = -1
    if costs is not None:
        costs.update(dict(searches=1, seen=len(seen), edges=edges))
    return depth


def check_distances(graph, cap):
    """Recompute every answer, including all states outside a holding domain."""
    elapsed = time.perf_counter_ns()
    table, parts = graph["table"], list(map(set, graph["subsets"]))
    joint = set.intersection(*parts)
    require(sorted(joint) == cap["joint"], "wrong meeting")
    tasks = [("joint", joint, None)]
    for part in parts:
        tasks.extend([("reach", part, None), ("keep", joint, part)])
    counters = Counter()
    for (name, goal, scope), layer in zip(tasks, cap["layers"], strict=True):
        values = layer["distances"]
        require(name == layer["name"] and len(values) == len(table), "incomplete layer")
        for state, claim in enumerate(values):
            result = forward(table, state, goal, allowed=scope, costs=counters)
            require(result == claim, f"wrong {name} distance at {state}, computed {result}, reported {claim}")
            counters["checked"] += 1
            counters["unreachable"] += result < 0
            counters["outside_scope"] += scope is not None and state not in scope
            counters["blocked"] += result < 0 and (scope is None or state in scope)
        expected = len(table[0])*(max(values)+1)
        require(expected == layer["queries"], "equalizer count differs")
        counters["equalizers"] += expected
    return dict(counters, elapsed_ns=time.perf_counter_ns()-elapsed)


def optimal(table, distance, start):
    """Enumerate only distance-decreasing edges. Different commands stay distinct."""
    if distance[start] == 0:
        yield ()
    elif distance[start] > 0:
        for k, dest in enumerate(table[start]):
            if distance[dest] == distance[start]-1:
                for suffix in optimal(table, distance, dest):
                    yield (k, *suffix)


def observe(table, start, path):
    ids = [start]
    for key in path:
        ids.append(table[ids[-1]][key])
    return ids


def count_paths(table, distance):
    result = [0] * len(distance)
    for state in sorted(range(len(table)), key=distance.__getitem__):
        d = distance[state]
        if d >= 0:
            result[state] = 1 if not d else sum(result[t] for t in table[state] if distance[t] == d-1)
    return result


def witnesses(table, distance, start):
    """One earliest path per exact arrival state. Merging only by the goal bit is unsound."""
    result, seen = {}, {start}
    waiting = [(start, ())]
    for state, path in waiting:
        d = distance[state]
        if d == 0:
            result[state] = path
            continue
        for k, after in enumerate(table[state]):
            if d > 0 and distance[after] == d-1 and after not in seen:
                seen.add(after)
                waiting.append((after, (*path, k)))
    return result


def study(graph, cap, stage, limit):
    table = graph["table"]
    values = columns(graph["cells"], stage)
    require(all(len(set(group)) == 1 for group in values), "split role at origin")
    occupied = [i for i, xs in enumerate(values) if xs[0] == graph["color"]]
    require(occupied == [i-1 for i in stage["question"]["start"]], "stale role binding")
    start = graph["states"].index(occupied)
    joint = cap["layers"][0]["distances"]
    n = count_paths(table, joint)[start]
    require(0 < n <= limit, "unreachable goal or path budget exceeded")
    shortest = list(optimal(table, joint, start))
    require(len(set(shortest)) == n and tuple(i-1 for i in stage["path"]) in shortest,
            "path count or production plan differs")
    cases = [("joint", seq) for seq in shortest]
    details = []
    for rank, point in enumerate(graph["targets"]):
        first, keep = [cap["layers"][2*rank+i]["distances"] for i in (1, 2)]
        scope = set(graph["subsets"][rank])
        earliest = []
        for state, path in witnesses(table, first, start).items():
            require(len(path) == first[start], "not a first hit")
            earliest.append(dict(state=state, path=path, remaining=joint[state], keep=keep[state],
                                 choices=table[state]))
            if joint[state] > 0:
                cases.append(("first_then_finish", path + next(optimal(table, joint, state))))
                cases.extend(("one_step_probe", (*path, key)) for key in range(len(table[state])))
        stable = Counter()
        best = None
        witness = None
        for path in shortest:
            chain = observe(table, start, path)
            when = 1 + max((i for i, s in enumerate(chain) if s not in scope), default=-1)
            require(when + keep[chain[when]] == joint[start], "first stable arrival is not viable")
            stable[when] += 1
            if best is None or best > when:
                best = when
                witness = dict(path=path, state=chain[when], remaining=keep[chain[when]])
        sticky = forward(table, start, set(cap["joint"]), sticky=scope)
        details.append(dict(target=point, first=first[start], witnesses=earliest, stable=dict(stable),
                            earliest_stable=best, chosen=witness, first_touch_locked=sticky))
    return dict(start=start, minimum=joint[start], count=n, targets=details), cases


def forks(graph, cap, start):
    """Construct the same-history alternatives before observing any fork outcome."""
    table, states, targets = (graph[k] for k in ("table", "states", "targets"))
    require(len(targets) == 2, "two-target review only")
    routes = {start: ()}
    todo = [start]
    for state in todo:
        for key, after in enumerate(table[state]):
            if after not in routes and after not in cap["joint"]:
                routes[after] = (*routes[state], key)
                todo.append(after)
    for state, occupied in enumerate(states):
        hits = set(targets).intersection(occupied)
        if len(hits) != 1:
            continue
        target, = hits
        other, = set(occupied)-hits
        keep = cap["layers"][2*targets.index(target)+2]["distances"]
        require(state in routes, "missing reachable fork state")
        path = routes[state]
        for key, dest in enumerate(table[state]):
            op = graph["moves"][key]
            attrs = [op[target] == target, op[other] != other, target in states[dest], dest != state]
            advances = keep[state] > 0 and keep[dest] == keep[state]-1
            suffix = next(optimal(table, keep, dest)) if advances else ()
            yield dict(state=state, target=target, choice=key, cut=len(path), remaining=keep[state],
                       attrs=attrs, advances=advances, path=(*path, key, *suffix))


def freeze(graph, stage, start, path):
    """Compose a single mapping from the original public frame for every prefix."""
    cells = graph["cells"]
    reference = columns(cells, stage)
    source = list(range(len(cells)))
    state = start
    predictions = []
    for command in path:
        state = graph["table"][state][command]
        previous = source.copy()
        for origin, dest in enumerate(graph["moves"][command]):
            source[dest] = previous[origin]
        result = [value for group in source for value in reference[group]]
        predictions.append(dict(command=graph["bindings"][command], state=state, values=result))
    return predictions


def commitments(graph, cap, stages, key, limit):
    facts, cases = {}, {"arrivals": [], "held": []}
    for name in (key+"_rebound", key):
        stage = stages[name]
        stats, trials = study(graph, cap, stage, limit)
        facts[name] = stats
        for kind, path in trials:
            cases["arrivals"].append(dict(stage=name, kind=kind, path=path,
                                          forecasts=freeze(graph, stage, stats["start"], path)))
        if key == "joint" and stage["reset"]:
            for fork in forks(graph, cap, stats["start"]):
                cases["held"].append(dict(fork, stage=name, kind="held",
                                          forecasts=freeze(graph, stage, stats["start"], fork["path"])))
    return facts, cases


def seal(args):
    out = args.output
    out.mkdir(parents=True, exist_ok=False)
    manifest = json.loads(args.forecast.read_bytes())
    require(digest(args.capture) == manifest["source"], "different learning source")
    stages = manifest["stages"]
    reports, studies, plans = {}, {}, {"arrivals": [], "held": []}
    for key in ("initial", "joint"):
        graph = model(stages[key], args.max_states)
        require(graph == model(stages[key+"_rebound"], args.max_states), "rebound changed the measured map")
        cap = native(graph, args.gap, args.gap_root, args.config, out/key)
        stats = check_distances(graph, cap)
        facts, cases = commitments(graph, cap, stages, key, args.max_paths)
        reports[key] = dict(states=len(graph["states"]), layers=stats,
                            native={k: v for k, v in cap.items() if k != "layers"}, starts=facts)
        studies[key] = dict(graph=graph, cap=cap)
        for batch, rows in cases.items():
            plans[batch].extend(rows)
    record = dict(schema=1, forecast=digest(args.forecast), capture=digest(args.capture),
                  game=args.capture.name.split(".")[0], binary=manifest["binary"],
                  producer=digest(Path(__file__)), reports=reports, studies=studies, plans=plans)
    if args.production:
        require(json.loads(args.production.read_bytes())["forecast"] == record["forecast"],
                "inverse projection refers to another forecast")
        record["inverse"] = digest(args.production)
    sealfile = out/"plans.json.gz"
    with sealfile.open("xb") as stream:
        stream.write(gzip.compress(encode(record), mtime=0))
    save(out/"native.json", dict(seal=digest(sealfile), reports=reports, plans={b: len(p) for b, p in plans.items()}))
    print({key: dict(count=len(rows), commands=sum(len(row["path"]) for row in rows)) for key, rows in plans.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--forecast", type=Path, required=True)
    parser.add_argument("--capture", type=Path, required=True)
    parser.add_argument("--gap", type=Path, required=True)
    parser.add_argument("--gap-root", required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--production", type=Path, help="Seal the Julia certificate hash before execution")
    parser.add_argument("--max-states", type=int, default=10000)
    parser.add_argument("--max-paths", type=int, default=10000)
    parser.add_argument("output", type=Path)
    seal(parser.parse_args())
