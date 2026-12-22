"""Independently recheck local cut proofs and the full consumer population."""
from scripts.v20_target_audit import require
from tests.bench.v14_computation_process import canonical, digest


def check_source(source, definition, owner, trials):
    cmd, slot = source["scope"]["command"], source["scope"]["slot"]
    scope = dict(rule=owner["rule"], command=cmd, slot=slot, phase="before")
    ids, before = source["ids"], source["predecessors"]
    requires = sorted(set(ids + before))
    count = len(ids)
    require(source["kind"] in ("port", "joint") and source["scope"] == scope
            and type(slot) is int and slot > 0 and count == len(set(ids))
            and source["reads"] == requires and all(len(source[k]) == count for k in
                ("predecessors", "counts", "positive", "members"))
            and all(type(x) is str and len(x) == 64 for x in source["members"])
            and all(type(x) is bool for x in source["positive"])
            and all(x is None or type(x) is int for x in source["counts"]), "Wrong contrast source")
    program = definition["program"]
    known = [i for i, v in enumerate(source["counts"]) if v is not None]
    cut = [(source["counts"][i] >= program["minimum"]) == program["positive"] for i in known]
    outcome = [source["positive"][i] for i in known]
    require(source["known"] == [i+1 for i in known] and len(set(cut)) == 2
            and set(outcome) == {False, True}, "Incomplete local contrast")
    classes = {v: {label for a, label in zip(cut, outcome) if a == v} for v in set(cut)}
    domain = canonical(dict(scope=dict(scope, definition=definition["name"]), ids=[ids[i] for i in known],
                            dependencies=requires, use="predict"))
    columns = dict(subject=[0]*len(known), measure=[source["counts"][i] for i in known],
                   cut=cut, outcome=outcome)
    inputs = [[before[i]] for i in known]
    evaluation = dict(domain=domain, columns=columns)
    proof = evaluation
    if "positions" in source or "evaluation" in source:
        positions = dict(subject=inputs, measure=inputs, cut=inputs, outcome=[[before[i], ids[i]] for i in known])
        require(source.get("positions") == positions and source.get("evaluation") == canonical(evaluation),
                "Changed local column source or position")
        proof = dict(evaluation, origins=positions)
    require(source["revision"] == canonical(proof)
            and source["refines"] is all(len(s) == 1 for s in classes.values()), "Wrong local partition")
    same = source["kind"] == owner["kind"] and (owner["kind"] == "joint" or owner["slot"] == slot)
    for i, name in enumerate(ids):
        if name not in trials:
            require(owner["kind"] == "port" and owner["command"] != cmd, "Missing in-scope participant")
            continue
        row = trials[name]
        require(row["before"] == before[i] and row["command"] == cmd, "Wrong contrast binding")
        if same:
            require(row["label"] is source["positive"][i], "Relabelled contrast")
        v = source["counts"][i]
        expected = None if v is None else (v >= program["minimum"]) == program["positive"]
        require(row["value"] is expected, "Source and consumer disagree about a cut")
    return set(requires)


def check_origins(origins, atoms, consumer, reads, labels):
    programs = {}
    for term in atoms:
        base = term["predicate"] if term["kind"] == "effect_port" else term
        if base["kind"] == "contrast_dimension":
            from tests.bench.v21_contrast_dimensions import contrast_program
            contrast_program(base)
            programs[digest(term)] = base["definition"]
    require(len(origins) == len(programs) and {o["atom"] for o in origins} == set(programs),
            "Missing or repeated contrast proof")
    for o in origins:
        definition = programs[o["atom"]]
        require(o["version"] == digest({k: v for k, v in o.items() if k != "version"})
                and o["schema"] == 1 and o["consumer"] == consumer and o["sources"]
                and o["definition"] == definition["name"] == "contrast_" + canonical(definition["program"])
                and definition["phase"] == "before", "Changed contrast definition or consumer")
        checks = o["trials"]
        trials = {r["id"]: r for r in checks}
        require(len(trials) == len(checks) and labels.keys() == trials.keys()
                and all((r["value"] is None or type(r["value"]) is bool) and labels[i] is r["label"]
                        and ("command" not in consumer or consumer["command"] == r["command"])
                        for i, r in trials.items()), "Changed guard population")
        expected = {v for t in checks for v in (t["id"], t["before"])}
        for source in o["sources"]:
            expected.update(check_source(source, definition, consumer, trials))
        missing = [t["id"] for t in checks if None in (t["value"], t["label"])]
        exceptions = [t["id"] for t in checks if None not in (t["value"], t["label"])
                      and t["value"] is not t["label"]]
        require(o["missing"] == missing and o["exceptions"] == exceptions and o["reads"] == sorted(expected)
                and expected <= set(reads), "Lost contrast counterexample or pre-action dependency")
