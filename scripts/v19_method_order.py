"""Reconstruct method-order learning from two independently recorded windows."""
from itertools import product

from tests.bench.v14_computation_process import canonical, digest


def ports(row, collection=False, path=()):
    if isinstance(row, dict):
        for k, v in row.items():
            yield from ports(v, collection, path + (k,))
    elif collection:
        if isinstance(row, list) and all(type(x) is int for x in row):
            yield path
    elif type(row) is int:
        yield path


def read(row, path):
    for k in path:
        row = row[k]
    return row


def replay_order(problem, preferences, *, cold=False, lower=(), version=2, body=None,
                 budget=10000, interrupted=None, support=False):
    """Rebuild every attempted port pair and count equivalent lower problems once."""
    needs, strategies = problem["needs"], problem["strategies"]
    expected = tuple(tuple(i for i, r in enumerate(needs, 1)
                           if (r["support"] not in s["retained"] if support else r["action"]["id"] not in s["menu"]))
                     for s in strategies)
    left = sorted(set.intersection(*(set(ports(r)) for r in needs)))
    right = sorted(set.intersection(*(set(ports(r, True)) for r in strategies)))
    folds, recoveries = ["any", "all"], ["strategy", "requirement"]
    if body is not None:
        if body["columns"] == "descending":
            left.reverse()
        if body["rows"] == "descending":
            right.reverse()
        folds, recoveries = list(body["quantifiers"]), list(body["recoveries"])
    for field, order in (("quantifier", folds), ("recovery", recoveries)):
        if field in preferences and preferences[field] not in order:
            raise ValueError("Incompatible search order")
        if field in preferences and preferences[field] != order[0]:
            order.reverse()
    templates = [(digest(t), sorted(tuple(r["columns"]) for r in t["proof"]["requirements"]),
                  t["proof"]["selected"]) for t in lower]
    work, seen, paths = 0, {}, []
    operations = ("equal", "different") if cold else ("different",)
    if body is not None:
        operations = tuple(op for op in body["comparisons"] if op in operations)
    for op, a, b, fold in product(operations, left, right, folds):
        work += len(needs)*len(strategies)
        if work > budget:
            if interrupted is not None:
                row, column = divmod(budget - work + len(needs)*len(strategies), len(needs))
                interrupted.update(op=op, left=list(a), right=list(b), quantifier=fold,
                                   row=row+1, column=column+1)
            return "work_limit", paths, sum(not v for v in seen.values()), budget
        reducer = all if fold == "all" else any
        clauses = tuple(tuple(i for i, r in enumerate(needs, 1)
                              if reducer((read(r, a) == y) == (op == "equal") for y in read(s, b)))
                        for s in strategies)
        matches = [(source, result) for source, rows, result in templates if rows == sorted(clauses)]
        routes = [s for s, _ in matches] if matches and all(r == matches[0][1] for _, r in matches) else []
        for recovery in recoveries:
            program = dict(op=op, outer="all", inner="any", left=list(a), right=list(b),
                           quantifier=fold, recovery=recovery)
            accepted = (op == "different" and a == ("action", "id") and b == ("menu",)
                        and fold == "all" and recovery == "requirement")
            if version in (3, 4, 5):
                accepted = recovery == "requirement" and clauses == expected
            path = dict(program=program, reused=clauses in seen, source=routes[0] if routes else None, accepted=accepted)
            if routes:
                path["sources"] = routes
            paths.append(path)
            seen[clauses] = routes
            if accepted:
                return "verified", paths, sum(not v for v in seen.values()), work
    return "unresolved" if paths else "missing_ports", paths, sum(not v for v in seen.values()), work


def generator_body(solver="original"):
    return dict(version=1, columns="ascending", rows="ascending", solver=solver,
                comparisons=["equal", "different"], quantifiers=["any", "all"],
                recoveries=["strategy", "requirement"])


def checked_call(expected, call):
    timing = ("elapsed_ns",) if expected["mode"] == "original" else (
        "reduction_ns", "solve_ns", "restore_check_ns")
    material = {k: v for k, v in call.items() if k not in timing}
    if expected["mode"] == "modified":
        if type(call.get("inner")) is not list:
            raise ValueError("Missing modified solver call")
        for inner, actual in zip(expected["inner"], call["inner"], strict=True):
            checked_call(inner, actual)
        material["inner"] = expected["inner"]
    if (any(type(call.get(k)) is not int or call[k] < 0 for k in timing)
            or canonical(material) != canonical(expected)):
        raise ValueError("Lost original rows, recovery, or first private witness")


def checked_generator(problem, audit, expected, budget=10000, *, support=False, modifier=None):
    """Interpret the sealed definition, then independently restore all raw requirements."""
    from scripts.v14_public_validation import minimal_distinction_cover

    trace = audit["execution"]
    body = trace["generator"]["body"]
    if (canonical(trace["generator"]) != canonical(dict(body=expected, definition=digest(expected)))
            or type(trace["version"]) is not int or trace["version"] != 1
            or set(body) != set(generator_body()) | ({"rule"} if body["solver"] == "learned" else set())
            or type(body["version"]) is not int or body["version"] != 1
            or body["solver"] not in ("original", "shared_minima", "learned")
            or any(body[k] not in ("ascending", "descending") for k in ("columns", "rows"))):
        raise ValueError("Unpublished generator definition")
    if body["solver"] == "learned":
        rule = body["rule"]
        required = [i for i, (a, b) in enumerate(product((False, True), repeat=2), 1) if all((a, b)) != a]
        expected_rule = dict(version=1, condition=required, reader=dict(kind="all", threshold=1),
                             method=rule["method"])
        if rule["version"] == 2:
            expected_rule.update(version=2, scope="equal_rows")
        if (not isinstance(rule["method"], str) or len(rule["method"]) != 64
                or canonical(rule) != canonical(expected_rule)):
            raise ValueError("Incompatible learned deletion rule")
    for field in ("comparisons", "quantifiers", "recoveries"):
        ops = body[field]
        if (type(ops) is not list or not ops or len(set(ops)) != len(ops)
                or set(ops) - set(generator_body()[field])):
            raise ValueError("Illegal production")
    preferences = {w["field"]: w["preferred"] for w in
                   audit.get("rewrite", {}).get("order", {}).get("material", {}).get("witnesses", ())}
    stop = {}
    replay = replay_order(problem, preferences, cold=audit["primary"] == "base_search",
                          version=5, body=body, budget=budget, interrupted=stop, support=support)
    if canonical(replay) != canonical([audit[k] for k in ("status", "paths", "executions", "work")]) or (
            canonical(stop or None) != canonical(trace["interrupted"])):
        raise ValueError("Search or interruption differs from the generator")
    from scripts.v21_cover_modifiers import specialize

    seen, hits, direct, calls = set(), 0, 0, []
    sources = [r["event"] for r in problem["strategies"]]
    for path in replay[1]:
        if path["reused"] or path["source"] is not None:
            continue
        p = path["program"]
        fold = all if p["quantifier"] == "all" else any
        rows = [tuple(i for i, n in enumerate(problem["needs"], 1)
                      if fold((read(n, p["left"]) == y) == (p["op"] == "equal") for y in read(s, p["right"])))
                for s in problem["strategies"]]
        raw = minimal_distinction_cover(rows, sources)
        if modifier is not None and (edit := specialize(modifier, rows)) is not None:
            inner = []
            if edit["emit"]:
                direct += 1
            else:
                reduced = [[edit["retained"]]]
                answer = minimal_distinction_cover(reduced, sources)
                inner.append(dict(mode="original", rows=1, answer=answer) if body["solver"] == "original" else
                             dict(mode=body["solver"], hit=False, minima=reduced, recovery=[1], answer=answer))
            calls.append(dict(mode="modified", edit=edit, answer=raw, inner=inner))
        elif body["solver"] == "original" or not all(rows):
            calls.append(dict(mode="original", rows=len(rows), answer=raw))
        else:
            copies = body.get("rule", {}).get("scope") == "equal_rows"
            key = tuple(sorted((r for r in set(rows) if copies or not any(set(s) < set(r) for s in rows)),
                               key=lambda r: (len(r), r)))
            recovery = [key.index(r)+1 if copies else next(i for i, s in enumerate(key, 1)
                                                          if set(s) <= set(r)) for r in rows]
            calls.append(dict(mode=body["solver"], hit=key in seen, minima=key, recovery=recovery, answer=raw))
            hits += int(key in seen)
            seen.add(key)
    if (type(trace["hits"]) is not int or type(trace["solves"]) is not int
            or (trace["hits"], trace["solves"]) != (hits, len(calls)-hits-direct)):
        raise ValueError("Changed solve count")
    for expected_call, call in zip(calls, trace["calls"], strict=True):
        checked_call(expected_call, call)


def checked_ablation(problem, audit, sources, version=2):
    """Recompute every arm including cold polarity, transported answers and the order-only arm."""
    for arm in audit["comparison"]:
        order = {"quantifier": "all"} if arm["reverse_order"] else {}
        status, paths, executions, work = replay_order(problem, order, cold=not arm["method"],
                                                      lower=sources if arm["lower"] else (), version=version,
                                                      body=audit.get("execution", {}).get("generator", {}).get("body"))
        transferred = list(dict.fromkeys(s for p in paths for s in p.get("sources", ())))
        chosen = paths[-1]["program"] if status == "verified" else None
        if (arm["status"], arm["executions"], arm["work"], arm["attempts"], arm["transfer"], arm["chosen"]) != (
                status, executions, work, len(paths), transferred, chosen):
            raise ValueError("Method ablation no longer reconstructs the frozen tasks")
        if arm["method"] and not arm["lower"] and not arm["reverse_order"]:
            comparison = audit["rewrite"]["reference_paths"] if audit.get("primary") == "learned_order" else audit["paths"]
            if paths != comparison:
                raise ValueError("The default converter omitted a generation path")


def checked_method_order(previous, body):
    def menu_view(record):
        if not record or "menu" not in record.get("discovery", {}):
            return None
        menu = record["discovery"]["menu"]
        return dict(record, preservation_problems=menu["problems"],
                    discovery=dict(record["discovery"], methods=menu["methods"]))

    checked_lane(previous, body)
    if (current := menu_view(body)) is not None:
        checked_lane(menu_view(previous), current)


def checked_lane(previous, body):
    current = body["discovery"]
    version = current.get("version", 1)
    adopted = version in (2, 3, 4, 5)
    fields = ("event", "group", "before", "prior_group")
    for task, method in zip(body["preservation_problems"], current["methods"], strict=True):
        audit = method["audit"]
        # Non-producing records never enter the order-learning domain.
        if version in (4, 5) and audit["status"] in ("not_triggered", "withdrawn"):
            from scripts.v19_discovery import checked_primary_problem
            from tests.bench.v14_computation_process import digest

            sources = sorted(digest(s) for s in current.get("sources", ()))
            if not checked_primary_problem(task, audit, sources):
                raise ValueError("Unverified non-producing method")
            continue
        if version in (4, 5) and audit.get("primary") == "base_search":
            if "rewrite" in audit or current.get("learning") == "generated":
                raise ValueError("Base search cannot claim a transferred method")
            continue
        if adopted and any(s.get(k) is None for s in task["strategies"] for k in fields):
            raise ValueError("Missing ancestors for order learning")
        if "rewrite" not in audit:
            if (adopted and previous is not None and not body.get("revision")
                    and audit["status"] != "not_triggered"):
                raise ValueError("Missing decision on prior search order")
            continue
        if (previous is None or previous["id"] == body["id"] or previous["end_step"] >= body["start_step"]
                or audit["status"] == "not_triggered"):
            raise ValueError("A method rewrite has no earlier independent window")
        rewrite = audit["rewrite"]
        blocked = {s[k] for s in task["strategies"] for k in fields if k in s}
        preferences, witnesses = {}, []
        incompatible = False
        old = previous.get("discovery") or {}
        if old.get("learning") == "generated" and previous["phase"] == "settled":
            for prior, item in zip(previous["preservation_problems"], old["methods"], strict=True):
                last, strategies = item["audit"], prior["strategies"]
                if (prior["cohort"] == task["cohort"] or not strategies or last["status"] != "verified"
                        or last["definition"] != audit["definition"]
                        or adopted and any(s.get(k) is None for s in strategies for k in fields)
                        or any(s[k] in blocked for s in strategies for k in fields if k in s)):
                    continue
                paired = last.get("pairs")
                if paired:
                    from scripts.v21_method_pairs import checked_pairs

                    checked_pairs(prior, last)
                    former = {w["field"]: w["preferred"] for w in last.get(
                        "rewrite", {}).get("order", {}).get("material", {}).get("witnesses", ())}
                    _, paths, _, _ = replay_order(prior, former, version=old.get("version", 1),
                                                  body=last["execution"]["generator"]["body"])
                    reference = last["paths"]
                else:
                    _, paths, _, _ = replay_order(prior, {}, version=old.get("version", 1))
                    reference = (last["rewrite"]["reference_paths"] if last.get("primary") == "learned_order"
                                 else last["paths"])
                if paths != reference or not paths or not paths[-1]["accepted"]:
                    raise ValueError("Unverified attempt used to learn a search order")
                winner = paths[-1]["program"]
                for field in ("quantifier", "recovery"):
                    rejected = next((i for i, p in enumerate(paths, 1) if not p["accepted"]
                                     and dict(p["program"], **{field: winner[field]}) == winner), None)
                    witness = dict(cohort=prior["cohort"], events=[s["event"] for s in strategies],
                                   field=field, accepted=len(paths), rejected=rejected, preferred=winner[field])
                    if paired:
                        peer = next(p for p in paired["alternatives"] if p["field"] == field)
                        if peer["accepted"] is not False:
                            continue
                        witness["probe"] = dict(seal=paired["seal"], mode=peer["mode"], alternative=peer["alternative"])
                    elif rejected is None:
                        continue
                    incompatible |= preferences.setdefault(field, winner[field]) != winner[field]
                    witnesses.append(witness)
        if incompatible:
            if rewrite != dict(status="incompatible") or audit.get("primary") == "learned_order":
                raise ValueError("Incompatible order witnesses cannot select a primary method")
            continue
        if not witnesses:
            if rewrite != dict(status="insufficient_history"):
                raise ValueError("No paired successes and rejections for method rewriting")
            continue
        material = dict(version=1, method=audit["definition"], window=previous["id"], witnesses=witnesses)
        order = dict(status="generated", material=material, definition=canonical(material))
        if (rewrite["order"] != order or type(rewrite["elapsed_ns"]) is not int or rewrite["elapsed_ns"] < 0):
            raise ValueError("Changed method rewrite or invalid measurement")
        active = audit.get("execution", {}).get("generator", {}).get("body")
        if adopted:
            if (audit.get("primary") != "learned_order"
                    or rewrite.get("reference_paths") != replay_order(task, {}, version=version, body=active)[1]
                    or rewrite["elapsed_ns"] != audit.get("elapsed_ns")):
                raise ValueError("A learned order was recorded but did not run as primary")
        for run, pref in ((audit, preferences if adopted else {}), (rewrite, preferences)):
            if (run["status"], run["paths"], run["executions"], run["work"]) != replay_order(
                    task, pref, version=version, body=active):
                raise ValueError("Method comparison no longer starts with the same raw inputs")
        standard = replay_order(task, {}, version=version, body=active)[0] if adopted else audit["status"]
        same = True if rewrite["status"] == standard == "verified" else None
        if rewrite["same_result"] is not same:
            raise ValueError("Different recovery in the method rewrite")
