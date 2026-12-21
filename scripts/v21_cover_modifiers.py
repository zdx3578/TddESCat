"""Replay bounded cover edits from the actual menu call, not a proposed answer."""
from collections import defaultdict

from scripts.v20_target_audit import require
from tests.bench.v14_computation_process import canonical, digest


def program(steps=(), *, version=2):
    body = dict(version=version, steps=list(steps))
    return dict(body=body, definition=digest(body))


def checked_steps(code):
    steps = tuple(code["body"]["steps"])
    version = code["body"]["version"]
    projection = tuple(s for s in steps if s != "unresolved")
    require(type(version) is int and version in (1, 2) and steps.count("unresolved") < version
            and projection in ((), ("first",), ("only",), ("first", "only"))
            and canonical(code) == canonical(program(steps, version=version)), "Unverified modifier body")
    return steps


def specialize(code, rows):
    steps = checked_steps(code)
    if not steps or len(rows) != 1:
        return None
    if not rows[0]:
        return (dict(modifier=code["definition"], original=0, retained=None, emit=True)
                if "unresolved" in steps else None)
    steps = tuple(s for s in steps if s != "unresolved")
    if not steps:
        return None
    columns = list(rows[0])
    if columns[0] <= 0 or sorted(set(columns)) != columns or (len(columns) == 1) != (steps[0] == "only"):
        return None
    return dict(modifier=code["definition"], original=len(columns), retained=min(columns), emit="only" in steps)


def inputs(menu, parent, *, version=2, training=False):
    from scripts.v14_public_validation import minimal_distinction_cover

    winners, rows = [], []
    for problem, method in zip(menu["problems"], menu["methods"], strict=True):
        require(problem["cohort"] == method["cohort"], "Modifier input lost its cohort")
        execution = method["audit"].get("execution")
        if not execution:
            continue
        require(execution["generator"]["definition"] == parent, "Wrong lower solver for the edit")
        if len(problem["strategies"]) != 1:
            continue
        strategy, = problem["strategies"]
        groups = {strategy["prior_group"], strategy["group"]}
        if None in groups:
            continue
        for i, call in enumerate(execution["calls"], 1):
            result = call["answer"]
            allowed = {"covered", "unseparated"} if version >= 2 else {"covered"}
            if result["status"] not in allowed or len(result["requirements"]) != 1:
                continue
            columns = result["requirements"][0]["columns"]
            source = strategy["event"]
            raw = minimal_distinction_cover([columns], [source])
            require(all(type(c) is int and c > 0 for c in columns)
                    and canonical(raw) == canonical(result), "Invalid raw modifier answer")
            task = dict(cohort=method["cohort"], call=i, before=strategy["before"], source=source,
                        groups=sorted(groups), columns=columns)
            selected = training and version >= 2 and canonical(raw) == canonical(problem["cover"])
            (winners if selected else rows).append(dict(task, id=digest(task), answer=digest(raw)))
    return winners + rows


def residual(code, row):
    if not set(checked_steps(code)) - {"unresolved"}:
        return row["columns"]
    edit = specialize(code, [row["columns"]])
    return [edit["retained"]] if edit and not edit["emit"] else []


def experiments(code, row):
    from scripts.v14_public_validation import minimal_distinction_cover

    if not row["columns"] and code["body"]["version"] >= 2 and "unresolved" not in checked_steps(code):
        trials = []
        for op, args, names in (("drop_requirement", [], []), ("unresolved", [[]], [row["source"]])):
            answer = digest(minimal_distinction_cover(args, names))
            trials.append(dict(operation=op, retained=[], answer=answer, accepted=answer == row["answer"]))
        return trials
    arguments = residual(code, row)
    if not arguments:
        return []
    choices = [("erase", [])]
    if len(arguments) == 1:
        choices.append(("only", arguments))
    else:
        choices.extend([("first", [min(arguments)]), ("last", [max(arguments)])])
    trials = []
    for operation, kept in choices:
        proof = minimal_distinction_cover([kept], [row["source"]])
        if kept:
            proof["requirements"][0]["columns"] = row["columns"]
        answer = digest(proof)
        trials.append(dict(operation=operation, retained=kept, answer=answer, accepted=answer == row["answer"]))
    return trials


def fit(code, examples, blocked):
    checked_steps(code)
    options = defaultdict(list)
    work = 0
    for row in examples:
        if not set(row["groups"]).isdisjoint(blocked):
            continue
        trials = experiments(code, row)
        work += len(trials)
        successes = [t["operation"] for t in trials if t["accepted"]]
        if len(successes) != 1 or len(trials) < 2:
            continue
        op, = successes
        sample = dict(row=row, trials=trials)
        other = next((p for p in options[op] if set(p["row"]["groups"]).isdisjoint(row["groups"])), None)
        if other is None:
            options[op].append(sample)
        else:
            child = program([*checked_steps(code), op], version=code["body"]["version"])
            checked_steps(child)
            return dict(status="generated", roots=[other, sample], next=child, work=work)
    return dict(status="insufficient_roots" if options else "no_extension", work=work)


def verify_cost(record):
    require(all(type(record[k]) is int and record[k] >= 0 for k in ("elapsed_ns", "allocated")),
            "Invalid or missing revision cost")
    return {k: v for k, v in record.items() if k not in {"elapsed_ns", "allocated"}}


def verify_arms(code, challenger, target, report):
    from scripts.v14_public_validation import minimal_distinction_cover

    counts = []
    raw = digest(minimal_distinction_cover([target["columns"]], [target["source"]]))
    require(raw == target["answer"], "Changed cover target")
    for body, arm in zip((code, challenger, code), report["arms"], strict=True):
        edit = specialize(body, [target["columns"]])
        n = len(target["columns"]) if not edit else int(not edit["emit"])
        solves = int(not edit or not edit["emit"])
        expected = dict(modifier=body["definition"], edit=edit, supplied=n, solves=solves, answer=raw)
        require(canonical(verify_cost(arm)) == canonical(expected), "Modifier selection, input or restoration changed")
        counts.append((n, solves))
    dominated = all(a <= b for a, b in zip(counts[1], counts[0], strict=True))
    status = "reduced" if dominated and counts[1] != counts[0] else "no_reduction"
    require(set(report) == {"status", "target", "arms"} and report["status"] == status
            and canonical(report["target"]) == canonical(target), "Unverified edit transfer")
