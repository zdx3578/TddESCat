"""Compare Julia inverse certificates to the independently sealed finite model."""
from collections import Counter
import json

if __package__:
    from .v21_inverse_review import count_paths, digest, observe, require
else:
    from v21_inverse_review import count_paths, digest, observe, require


def validate_stage(record, live, selected, stats):
    """Accept unordered, one-based occupied sites. Count command multiplicity exactly."""
    graph, cap = record["graph"], record["cap"]
    table = graph["table"]
    numbers = {tuple(state): i for i, state in enumerate(graph["states"])}

    def state(positions):
        require(all(type(v) is int for v in positions), "non-integer slot")
        key = tuple(sorted(v-1 for v in positions))
        require(key in numbers, "unknown occupied sites")
        return numbers[key]

    def action(key):
        require(type(key) is int and 1 <= key <= len(graph["moves"]), "unknown forward command")
        return key-1

    require([k-1 for k in live["targets"]] == graph["targets"] and state(live["start"]) == stats["start"]
            and [[x-1 for x in move] for move in live["moves"]] == graph["moves"], "other Julia graph")
    distance = cap["layers"][0]["distances"]
    paths = count_paths(table, distance)
    counters = Counter()

    def layer(rows, expected, name):
        seen = set()
        for row in rows:
            i = state(row["state"])
            require(i not in seen and row["distance"] == expected[i], f"duplicate or wrong {name} distance")
            seen.add(i)
        require(all(x < 0 or i in seen for i, x in enumerate(expected)), f"missing reachable {name} state")
        counters[name+"_listed"] += len(seen)
        counters[name+"_checked"] += len(expected)

    layer(live["joint"], distance, "joint")
    for row in live["joint"]:
        i = state(row["state"])
        require(str(paths[i]) == row["count"], "wrong number of shortest suffixes")
        expected = [(k, j) for k, j in enumerate(table[i]) if distance[i] > 0 and distance[j] == distance[i]-1]
        observed = sorted((action(k), state(after)) for k, after in row["edges"])
        require(expected == observed, "incorrect or incomplete optimal DAG")
        counters["edges"] += len(expected)
        counters["counts"] += 1

    def route(path):
        trace = observe(table, stats["start"], map(action, path))
        require(len(path) == stats["minimum"] and distance[trace[-1]] == 0, "selected path is not shortest")
        return trace

    chain = route(selected)
    baseline = route(live["baseline"])
    require(str(paths[stats["start"]]) == live["count"], "wrong start count")
    require(live.get("path", selected) == selected, "different inverse and forward commitments")
    seen, milestones = set(), []
    for task in live["partial"]:
        site = task["site"]-1
        require(task["role"] == 1 and site in graph["targets"] and site not in seen, "missing or repeated subgoal")
        seen.add(site)
        rank = graph["targets"].index(site)
        expected = stats["targets"][rank]
        require(task["first"] == expected["first"], "wrong first arrival")
        counters["first"] += 1
        layer(task["reach"], cap["layers"][1+2*rank]["distances"], "reach")
        layer(task["holding"], cap["layers"][2+2*rank]["distances"], "holding")
        stable = task["stable"]
        at = expected["earliest_stable"]

        def since(trace, target=site):
            return 1+max((j for j, i in enumerate(trace) if target not in graph["states"][i]), default=-1)

        count = expected["stable"][str(at)]
        witness = route(stable["path"])
        require(stable["at"] == at and str(stable["count"]) == str(count)
                and since(witness) == at and state(stable["state"]) == witness[at]
                and stable["remaining"] == len(witness)-at-1, "wrong sustained optimum, count or witness")
        milestones.append(dict(site=site, first=expected["first"], earliest_stable=at, count=count,
                               baseline_since=since(baseline), selected_since=since(chain),
                               witness_selected=selected == stable["path"]))
    require(seen == set(graph["targets"]), "missing subgoal")
    return dict(counters, milestones=milestones, selected_zero_based=[action(k) for k in selected],
                baseline_zero_based=[action(k) for k in live["baseline"]])


def validate_policy(live, graph, holding, probes):
    """Relabel a Julia quotient by concrete member sets, then check every arrow."""
    policy = live["policy"]
    require(policy["scope"] == "bound_model" and policy["domain"] == holding["starts"]
            and policy["reachable"] == holding["starts"]-holding["remaining"].get(-1, 0)
            and policy["reach_classes"] == holding["ability_classes"]
            and policy["distance_classes"] == holding["distance_classes"]
            and policy["exchanges"] == holding["inferred_exchanges"],
            "wrong Julia policy scope")
    part = policy["partition"]
    numbers = {tuple(state): i for i, state in enumerate(graph["states"])}
    order = [numbers[tuple(sorted(v-1 for v in state))] for state in live["policy_states"]]
    groups = holding["quotient"]
    representatives = {s: c["group"] for c in groups for s in c["members"]}
    require(len(order) == len(set(order)) and set(order) == set(representatives)
            and part["rounds"] == holding["partition_sizes"] and len(part["quotient"]) == len(groups),
            "wrong partition domain or refinement")
    aliases = {-1: "lost", 0: "complete"}
    for s, g in zip(order, part["labels"], strict=True):
        require(1 <= g <= len(groups) and aliases.setdefault(g, representatives[s]) == representatives[s],
                "mixed Julia quotient class")
    require(len(aliases) == len(groups)+2, "lost a quotient class")
    for i, transitions in enumerate(part["quotient"], 1):
        require([aliases[k] for k in transitions] == groups[aliases[i]]["transitions"],
                "altered quotient transition")

    names = {"fixed": "fixed_site", "other": "other_moves", "covered": "still_covered",
             "changed": "occupancy_changes"}
    claims = policy["concepts"]
    require(claims["status"] == "closed" and claims["unknown"] == claims["extraneous"] == 0
            and claims["examples"] == len(probes) and claims["positive"] == holding["extent"]
            and sorted(names[k] for k in claims["closure"]) == holding["common"]
            and claims["support"] == [holding["single"][k] for k in names.values()], "incorrect Julia closure")
    if "known" in claims or "raw_support" in claims:
        require(claims["known"] == len(probes) and claims["raw_support"] == claims["support"],
                "unexpected uncertainty in full Julia support")
    observations = {(row["source"], row["key"]): row for row in probes}
    rows = [observations[s, k] for s in order for k in range(len(graph["moves"]))]
    for row, fields in zip(rows, live["policy_attributes"], strict=True):
        attrs = dict(zip(names, row["attrs"], strict=True))
        require(fields == dict(attrs, exchange=attrs["covered"] and not attrs["fixed"]),
                "wrong Julia branch properties")
    generators, witnesses = [], []
    for generator in claims["generators"]:
        keys = generator["reads"]
        generators.append(sorted(names[k] for k in keys))
        for dropped, index in zip(keys, generator["witnesses"], strict=True):
            require(1 <= index <= len(rows), "unknown generator witness")
            example = rows[index-1]
            fields = dict(zip(names, example["attrs"], strict=True))
            require(not example["advances"] and not fields[dropped] and all(fields[k] for k in keys if k != dropped),
                    "inconsistent deletion witness")
            witnesses.append(dict(trial=example["trial"], dropped=names[dropped]))
    require(sorted(generators) == holding["minimal_generators"], "missing or redundant generator")
    return dict(states=len(order), class_count=len(groups), quotient_entries=sum(map(len, part["quotient"])),
                examples=len(rows), attributes_checked=len(rows), deletion_witnesses=witnesses)


def phase_check(graph, start, minimum):
    """Use every origin and both numberings of a learned single cycle."""
    move, = graph["moves"]
    target, = graph["targets"]
    source, = graph["states"][start]
    order, point = {}, target
    while point not in order:
        order[point] = len(order)
        point = move[point]
    n = len(order)
    require(point == target and n == len(move), "phase numbering needs one cycle")
    probes = 0
    for origin in range(n):
        for stride in (-1, 1):
            labels = {i: (origin+stride*p) % n for i, p in order.items()}
            require(all((labels[i]+stride) % n == labels[j] for i, j in enumerate(move)),
                    "inconsistent relabelling")
            require((stride*(labels[target]-labels[source])) % n == minimum, "changed phase solution")
            probes += 1
    return dict(period=n, numberings=probes, steps=minimum)


def selected_screen(stage, graph, trial, samples):
    """Replay the producer's additional screen writes for the selected path only."""
    height, width = stage["extent"]
    projected = list(stage["reference"])
    source = list(range(1, len(graph["cells"])+1))
    rows = []
    for j, (key, trace, step, sid) in enumerate(zip(
            trial["path"], stage["trace"], stage["steps"], trial["ids"], strict=True), 1):
        previous = source.copy()
        for i, target in enumerate(graph["moves"][key]):
            source[target] = previous[i]
        require(source == step["source"] and step["command"] == graph["bindings"][key]
                and sorted(i-1 for i in trace) == graph["states"][trial["chain"][j]], "wrong frozen prefix")
        before = projected.copy()
        for x, y, old, new in step["writes"]:
            index = x*height+y
            require(0 <= x < width and 0 <= y < height and projected[index] == before[index] == old
                    and old != new, "invalid cumulative edit")
            projected[index] = new
        images = samples[sid][1]
        actual = [v for col in zip(*images[0], strict=True) for v in col]
        require(all(projected[x*height+y] == actual[x*height+y] == color
                    for cells, color in zip(graph["cells"], step["values"], strict=True) for x, y in cells),
                "producer and independent member reads differ")
        errors = sum(a != b for a, b in zip(projected, actual, strict=True))
        hits = sum(actual[x*height+y] == new for x, y, _, new in step["writes"])
        rows.append(dict(step=j, writes=len(step["writes"]), hits=hits, screen_errors=errors,
                         switched=len(images) > 1))
    return rows


def compare_production(path, plan, stages, holding, probes, arrivals, samples):
    certificate = json.loads(path.read_bytes())
    require(plan["forecast"] == certificate.get("forecast", certificate.get("source")), "wrong solver artifact")
    require(stages.keys() == certificate["stages"].keys(), "incomplete stage coverage")
    results = {}
    for name, stage in stages.items():
        level = name.removesuffix("_rebound")
        stats = plan["reports"][level]["starts"][name]
        live = certificate["stages"][name]
        answer = validate_stage(plan["studies"][level], live, stage["path"], stats)
        for source in ("baseline", "selected"):
            trial, = [r["trial"] for r in arrivals if r["name"] == name and r["kind"] == "joint"
                      and r["path"] == answer[source+"_zero_based"] and r["completed"]]
            answer[source+"_trial"] = trial
        graph = plan["studies"][level]["graph"]
        answer["selected_screen"] = selected_screen(stage, graph, arrivals[answer["selected_trial"]], samples)
        if level == "joint":
            answer["policy"] = validate_policy(live, graph, holding, probes)
        else:
            answer["phase"] = phase_check(graph, stats["start"], stats["minimum"])
        if answer["baseline_trial"] != answer["selected_trial"]:
            base, chosen = (arrivals[answer[k+"_trial"]] for k in ("baseline", "selected"))
            i = next(j for j, (x, y) in enumerate(zip(base["path"], chosen["path"], strict=True)) if x != y)
            require(base["ids"][:i] == chosen["ids"][:i], "different history before first changed command")
            answer["first_difference"] = dict(step=i+1, source=base["chain"][i],
                                               commands=[graph["bindings"][r["path"][i]] for r in (base, chosen)],
                                               after=[r["chain"][i+1] for r in (base, chosen)])
        results[name] = answer
    return dict(sha256=digest(path), stages=results)
