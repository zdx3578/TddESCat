"""Check joint public distinctions against original receipts, independently of the planner."""

from collections import defaultdict

from scripts.v21_click_domains import separation_proof


def continuous(event, prior, after):
    from scripts.v14_public_validation import transition_condition_continuous

    shape = [len(prior["frame"][-1]), len(prior["frame"][-1][0])]
    return (1 <= event["action"]["id"] <= 6 and after["state"] == "NOT_FINISHED"
            and transition_condition_continuous(event, prior, after)
            and all([len(f), len(f[0])] == shape for f in after["frame"]))


def support_histories(comparisons, command, receipt, before, prior):
    from tests.bench.v14_policy_evidence import (
        comparison_input_matches, comparison_outcomes, observable_successor, successor_key,
    )

    refs = set()
    limit = receipt(before)[0]["sequence"]

    def history(ref):
        result = []
        seen = set()
        while ref:
            if ref in seen:
                raise ValueError("Cyclic joint history")
            seen.add(ref)
            refs.add(ref)
            row, raw = receipt(ref)
            ref = row["before_ref"]
            if not ref or row["action"]["id"] not in range(1, 7):
                break
            last, start = receipt(ref)
            if last["sequence"] >= row["sequence"]:
                raise ValueError("Reversed joint history")
            refs.add(ref)
            if not continuous(row, start, raw):
                break
            result.append(row["action"]["id"])
        return result[::-1]

    sources = []
    for c in comparisons:
        hits = []
        for ref in sorted(k for k, v in c["versions"].items() if k == v):
            row, raw = receipt(ref)
            if row["sequence"] > limit:
                raise ValueError("Future joint history")
            start = row["before_ref"]
            a = row["action"]
            if not start or command != [a["id"], a.get("x", -1), a.get("y", -1)]:
                continue
            _, origin = receipt(start)
            if (all(origin[k] == prior[k] for k in ("game_id", "levels_completed"))
                    and comparison_input_matches(c, start, origin, receipt) and continuous(row, origin, raw)
                    and successor_key(observable_successor(raw)) in comparison_outcomes(c)):
                refs.add(ref)
                hits.append(dict(event=ref, before=start, history=history(start)))
        sources.append(hits)
    actual = history(before)
    return dict(sources=sources, current_history=actual, reads=sorted(refs))


def domain(rows):
    for n in range(1, min(len(r["history"]) for r in rows)+1):
        yield dict(kind="lag", lag=n)
    yield dict(kind="menu")
    yield dict(kind="shape")
    keys = sorted(set().union(*(r["public_roles"] for r in rows)))
    shared = [k for k in keys if all(len(r["public_roles"].get(k, ())) == 1 for r in rows)]
    moved = {k for k in shared if len({tuple(r["public_roles"][k][0]) for r in rows}) > 1}
    for k in keys:
        yield dict(kind="anchors", role=k)
        yield dict(kind="count", role=k)
        if k in moved:
            for ref in shared:
                if k != ref and (ref not in moved or k < ref):
                    yield dict(kind="offset", role=k, reference=ref)


def evaluate(row, spec):
    kind = spec["kind"]
    if kind == "lag":
        n = spec["lag"]
        commands = row["history"][-n:]
        if len(commands) == n and all(1 <= a <= 6 for a in commands):
            return commands[0]
        return None
    if kind == "menu":
        return sorted(row["source_actions"])
    if kind == "shape":
        return row["source_shape"]
    a = sorted(row["public_roles"].get(spec["role"], []))
    if kind == "anchors":
        return a
    if kind == "count":
        return len(a)
    b = row["public_roles"].get(spec["reference"], [])
    if len(a) == len(b) == 1:
        return [x-y for x, y in zip(a[0], b[0], strict=True)]
    return None


def minimal_hitting_sets(rows, flags):
    """Disjoint answer classes must be hit on at least one distinguishing coordinate."""
    by_class = defaultdict(set)
    for obs, label in zip(rows, flags, strict=True):
        by_class[label].add(tuple(obs))
    if by_class[True] & by_class[False]:
        return []
    constraints = set()
    for left in by_class[True]:
        for right in by_class[False]:
            difference = frozenset(i for i, (a, b) in enumerate(zip(left, right, strict=True)) if a != b)
            if any(c <= difference for c in constraints):
                continue
            constraints -= {c for c in constraints if difference < c}
            constraints.add(difference)
    answers = {frozenset()}
    for group in sorted(constraints, key=len):
        extended = {a for a in answers if a & group}
        for a in answers:
            if not a & group:
                extended.update(a | {i} for i in group)
        answers = set()
        for item in sorted(extended, key=len):
            if not any(previous <= item for previous in answers):
                answers.add(item)
    return sorted(sorted(a) for a in answers)


def joint_partition(comparisons, verdicts, direct, support):
    reads = [] if support is None else support["reads"]
    status = ("unread" if "unknown" in verdicts or not any(direct) else
              "all_rejected" if "compatible" not in verdicts else
              "no_rejection" if "counterexample" not in verdicts else None)
    if status:
        return dict(status=status, reads=reads, feature=None)
    rows, bindings, flags = [], [], []

    def add(i, history, ref, positive):
        row = comparisons[i]
        rows.append(dict(row, history=history))
        flags.append(positive)
        bindings.append(dict(state=row["state"], source=ref))

    for i, verdict in enumerate(verdicts):
        receipts = support["sources"][i] if support else []
        if not receipts:
            add(i, comparisons[i]["history"], None, verdict == "compatible")
        for r in receipts:
            add(i, r["history"], r["event"], verdict == "compatible")
    if support:
        add(direct.index(True), support["current_history"], "current", True)
    features, columns = [], []
    for spec in domain(rows):
        observed = [evaluate(r, spec) for r in rows]
        if None in observed or all(v == observed[0] for v in observed):
            continue
        features.append(spec)
        columns.append([observed.index(v)+1 for v in observed])
        ranks = {v: i for i, v in enumerate(dict.fromkeys(columns[-1]), 1)}
        columns[-1] = [ranks[v] for v in columns[-1]]
    table = list(zip(*columns, strict=True)) if columns else [()] * len(rows)
    keys = minimal_hitting_sets(table, flags)
    proof = separation_proof(table, flags, keys)
    tests = []
    for key in keys:
        attributes = [features[j] for j in key]
        parts = {True: [], False: []}
        for row, label in zip(rows, flags, strict=True):
            obs = [evaluate(row, spec) for spec in attributes]
            if obs not in parts[label]:
                parts[label].append(obs)
        tests.append(dict(attributes=attributes, positive=parts[True], negative=parts[False]))
    return dict(status="separated" if tests else "missing_dimension", reads=reads, bindings=bindings,
                features=features, columns=columns, first=proof["conflict"], deletions=proof["deletions"],
                feature=dict(kind="joint_partition", tests=tests) if tests else None)


def project_roles(frame):
    from scripts.v14_public_validation import semantic_digest
    from tests.bench.v14_numeric_process import components, shape

    roles = defaultdict(list)
    for colour, cells in components(frame):
        roles[semantic_digest(shape(colour, cells))].append([min(z) for z in zip(*cells, strict=True)])
    return dict(roles)


def checked_lift_comparisons(decision, prediction, event, prior, receipt, effect_check_at):
    from scripts.v14_public_validation import semantic_digest
    from scripts.v19_family_audit import replay_tree
    from scripts.v21_contact_boundary import read_frame
    from scripts.v21_lift_conflicts import commands, measured_work, require
    from tests.bench.check_real_public import projection_guarantees

    for row in decision["lift_comparisons"]:
        proof, depth = row["proof"], row["depth"]
        inputs, pixels = proof["projected_inputs"], row["pixels"]
        successor, _, _, _ = projection_guarantees(proof)
        ids = [v["id"] for v in inputs["views"]]
        reads, columns = row["reads"], row["columns"]
        require(row["before"] == event["before_ref"] and row["goal"] and row["joint"]
                and len(reads) == len(columns) and set(reads) <= set(prediction["event_reads"])
                and depth == inputs.get("prefix", {}).get("depth")
                and ids == list(range(1, len(ids)+1)) and set(ids) == set(proof["states"])
                and set(pixels) == {v["frame"] for v in inputs["views"]}, "changed paired scope")
        cases = []
        for v in inputs["views"]:
            raw = read_frame(v, pixels)
            if v["id"] == 1:
                require(raw == prior["frame"][-1] and v["actions"] == sorted(prior["available_actions"]),
                        "changed paired root")
            cases.append(dict(history=v["history"], source_shape=v["shape"], source_actions=v["actions"],
                              public_roles=project_roles(raw)))
        removed = set()
        for link in row["joint"]:
            index, ref = link["index"], link["event"]
            require(index in range(1, len(reads)+1) and reads[index-1] == ref and index not in removed,
                    "unbound or repeated paired column")
            removed.add(index)
            reference, _ = receipt(ref)
            origin = effect_check_at(ref)["abstraction_feedback"]
            require(reference["sequence"] < event["sequence"] and ref == origin["event"]
                    and origin["game"] == prior["game_id"] and origin["level"] == prior["levels_completed"]
                    and semantic_digest(origin) == proof["versions"][ref]
                    and origin["separator"]["kind"] == "joint_partition", "unverified separation source")
            tests = [t for t in origin["separator"]["tests"] if semantic_digest(t) == link["key"]]
            require(len(tests) == 1, "unresolved joint definition")
            test = tests[0]
            answers = []
            for case in cases:
                values = [evaluate(case, f) for f in test["attributes"]]
                pos, neg = values in test["positive"], values in test["negative"]
                require(None not in values and pos != neg, "unread state used as a negative")
                answers.append(pos)
            require(len(set(answers)) == 2 and semantic_digest(answers) == semantic_digest(columns[index-1]),
                    "incorrect paired column")
        enabled = {e["state"]: set(map(tuple, e["actions"])) for e in proof["enabled"]}
        for variant in ("live", "with_read", "without_read"):
            result = row[variant]
            if variant != "live":
                expected = [i for i in range(1, len(columns)+1) if variant == "with_read" or i not in removed]
                require(measured_work(result) and result["indices"] == expected, "invalid paired treatment")
                lengths = []
                for failure in result["failures"]:
                    belief = frozenset(proof["belief"])
                    for step in failure["prefix"]:
                        branches, _ = successor(belief, tuple(step["action"]))
                        require(branches and step["label"] in branches, "unreachable failed prefix")
                        belief = branches[step["label"]]
                    lengths.append(len(failure["prefix"]))
                    c = failure["conflict"]
                    choices = commands(c["inputs"])
                    core = c["core"]
                    require(core == sorted(choices, key=str) and choices.keys() <= belief and
                            all(choices[s] <= enabled[s] for s in core) and not set.intersection(*choices.values()),
                            "different conflict in paired task")
                    restored = {s: set.intersection(*(v for t, v in choices.items() if s != t))
                                for s in core if len(core) > 1}
                    require(all(restored.values()) and commands(c["deletion"]) == restored,
                            "unverified paired obstruction")
                require(lengths == sorted(lengths), "shortest failed prefix was hidden")
            tree = result["tree"]
            rank, valid = replay_tree(tree, proof, successor)
            valid = valid and (depth is None or rank <= depth)
            require(result["rank"] == rank and result["valid"] is valid and
                    result["first"] == (tree[-1]["action"] if tree else None), "unsupported paired control")
