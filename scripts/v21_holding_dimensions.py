"""Learn support for a holding decision on one domain and rebind it on another."""
from collections import Counter
from time import perf_counter_ns

from scripts.v21_dimension_program import identify, require
from tests.bench.v21_inverse_review_hold import FEATURES, concepts, hold_distances, refine


def readers(catalog):
    port, add = catalog.port, catalog.combine
    occupancy, op = port("occupancy"), port("transfer")
    fixed, actual = port("protected_site"), port("observed_occupancy")
    prediction = add("predicted_occupancy", "move", occupancy, op)
    first = add("fixed_site", "fixed", fixed, op)
    other = add("other_moves", "unfixed_other", occupancy, fixed, op)
    cover = add("still_covered", "contains", prediction, fixed)
    change = add("occupancy_changes", "different", occupancy, prediction)
    return dict(features=dict(zip(FEATURES, (first, other, cover, change), strict=True)),
                direct=add("predicted_change_while_covered", "all", cover, change),
                coverage=add("observed_coverage", "contains", actual, fixed),
                changed=add("observed_change", "different", occupancy, actual),
                check=add("occupancy_forecast_checked", "equal", prediction, actual), truth=port("hold_step"))


def binding(graph, state, key, protected):
    positions = graph["states"][state]
    require(protected in positions, "not a holding domain")
    # All definitions use Julia site numbers. Only the audit graph is zero-based.
    return dict(occupancy=[i+1 for i in positions], transfer=[i+1 for i in graph["moves"][key]],
                protected_site=protected+1)


def domain(graph, target, branches):
    """Derive labels from the observed successors for this target alone."""
    states = graph["states"]
    wanted = set(graph["targets"])
    require(target in wanted and len(wanted) > 1, "missing joint target")
    eligible = {i for i, sites in enumerate(states) if target in sites and set(sites) != wanted}
    edges = {i: [None]*len(graph["moves"]) for i in eligible}
    covered = set()
    for row in branches:
        s, k, dest = row["state"], row["choice"], row["dest"]
        require(s in eligible and 0 <= k < len(graph["moves"]) and 0 <= dest < len(states)
                and edges[s][k] is None and row["trial"] not in covered, "ambiguous observed transition")
        covered.add(row["trial"])
        edges[s][k] = ("lost" if target not in states[dest] else
                       "complete" if set(states[dest]) == wanted else dest)
    require(all(None not in row for row in edges.values()), "incomplete command domain remains unknown")
    distance, predecessors = hold_distances(edges)
    classes = refine(edges, distance, predecessors)
    positives = set()
    for row in branches:
        state, key = row["state"], row["choice"]
        after = edges[state][key]
        remaining = 0 if after == "complete" else distance.get(after, -1)
        if distance[state] > 0 and remaining == distance[state]-1:
            positives.add(row["trial"])
    return positives, classes


def observed(catalog, ports, graph, target, branches, positives):
    rows, facts = {}, {}
    for row in branches:
        trial, s, k = row["trial"], row["state"], row["choice"]
        fields = binding(graph, s, k, target)
        fields["observed_occupancy"] = [i+1 for i in graph["states"][row["dest"]]]
        fields["hold_step"] = trial in positives
        e = catalog.bind(fields)
        attrs = {name: e.get(key, "predict", "before").value for name, key in ports["features"].items()}
        require(e.get(ports["check"]).value and e.get(ports["coverage"]).value == attrs["still_covered"]
                and e.get(ports["changed"]).value == attrs["occupancy_changes"],
                "observed motion contradicts pre-dispatch features")
        rows[trial] = {a for a in attrs if attrs[a]}
        e.get(ports["direct"], "predict", "before")
        e.get(ports["truth"])
        facts[trial] = e
    return rows, facts


def materialize(lib, token, identity, target, branches, facts, origin):
    """The label uses the complete domain. Per-edge readings do not."""
    run = lib.run(token, identity)
    events = {row["trial"]: lib.source(run, str(row["trial"]), n, row)
              for n, row in enumerate(branches)}
    seal = lib.source(run, "domain", len(events), dict(target=target, digest=identify(branches)))
    registered = {}
    graph = lib.grounds(seal, "graph", events.values())
    for trial, evaluation in facts.items():
        refs = dict(edge=(events[trial],), graph=graph)
        registered[trial] = lib.record(seal, str(trial), dict(trial=trial, source=origin), evaluation,
            dependencies=refs, basis_by_role={"transfer": "edge", "outcome": "edge", "distance": "graph"})
    return run, events, registered


def induction(lib, token, identity, graph, target, branches):
    start = perf_counter_ns()
    positives, classes = domain(graph, target, branches)
    ports = readers(lib.catalog)
    rows, facts = observed(lib.catalog, ports, graph, target, branches, positives)
    concept = concepts(rows, positives)
    generators = {}
    for group in concept["minimal_generators"]:
        name = "+".join(group)
        args = [ports["features"][field] for field in group]
        key = args[0] if len(args) == 1 else lib.catalog.combine("hold_"+"_".join(group), "all", *args)
        generators[name] = key
    elapsed = perf_counter_ns()-start
    signature = lib.publish()
    direct = set()
    for trial, e in facts.items():
        if e.get(ports["direct"], "filter", "before").value:
            direct.add(trial)
        for key in generators.values():
            require(e.get(key, "predict", "before").value is (trial in positives), "incomplete discovery")
    _, sources, values = materialize(lib, token, identity, target, branches, facts, signature)
    proofs = []
    for name, key in generators.items():
        reason = dict(method="closure", attributes=name.split("+"), input_scope=signature, run=token,
                      baseline=ports["direct"], effect="reduce_remaining_while_holding")
        witnesses = {"label": [ids[ports["truth"]] for ids in values.values()],
                     "support": [values[i][key] for i in sorted(positives)],
                     "rejected": [values[i][key] for i in sorted(values.keys()-positives)]}
        for field, example in concept["deletion_witnesses"][name].items():
            witnesses["delete_"+field] = [values[example][ports["features"][field]]]
        proofs.append(lib.explain(key, token, reason, elapsed if not proofs else 0, witnesses))
    # Use independent measures. The code and a proof for using it are separate objects.
    first, second = list(sources.values())[:2]
    revisions = []
    total = lib.statistics()["reading"]
    for source, withdraw in ((first, True), (second, True), (first, False), (second, False)):
        result = lib.revise(source, withdraw, "public source dependency check")
        valid = lib.proofs(token)
        revisions.append(dict(examined=result["examined"], changed=len(result["changed"]),
                              recheck=result["recheck"], proofs=len(valid), checked=lib.verify()))
        require(revisions[-1]["checked"] == total and bool(valid) == (len(revisions) == 4),
                "stale proof after overlapping withdrawals")
    return dict(used=token, target=target, events=len(branches), proof_ids=proofs, concept=concept,
                false_positives=sorted(direct-positives), false_negatives=sorted(positives-direct),
                signatures=signature, generators=generators, revisions=revisions, elapsed_ns=elapsed,
                partition_sizes=classes["partition_sizes"])


def choose(lib, task, graph, protected, *, mode="plan"):
    """Invoke the restored programs with a fresh, strictly before-command binding."""
    proofs = lib.proofs(task)
    require(proofs and mode in ("plan", "predict"), "no intact control hypothesis")
    c = lib.catalog
    legacy = c.by_name["predicted_change_while_covered", 1]
    stats, choices, contrasts = Counter(), {}, []
    for state, occupied in enumerate(graph["states"]):
        if protected not in occupied or set(occupied) == set(graph["targets"]):
            continue
        options = []
        for k in range(len(graph["moves"])):
            e = c.bind(binding(graph, state, k, protected))
            naive = e.get(legacy, "filter", "before").value
            values = [e.get(key, mode, "before").value for _, key in proofs]
            selected = all(value is True for value in values)
            stats["options"] += 1
            stats["selected"] += selected
            stats["unresolved"] += len(set(values)) != 1 or None in values
            stats["prior"] += naive
            stats["calculations"] += len(e.readings)
            if naive != selected:
                contrasts.append(dict(state=state, command=k, before=naive, after=selected))
            if selected:
                options.append(k)
        choices[state] = options
    return choices, dict(stats), contrasts
