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


def replay_order(problem, preferences, *, cold=False, lower=(), version=2):
    """Rebuild every attempted port pair and count equivalent lower problems once."""
    needs, strategies = problem["needs"], problem["strategies"]
    expected = tuple(tuple(i for i, r in enumerate(needs, 1) if r["action"]["id"] not in s["menu"])
                     for s in strategies)
    left = sorted(set.intersection(*(set(ports(r)) for r in needs)))
    right = sorted(set.intersection(*(set(ports(r, True)) for r in strategies)))
    folds, recoveries = ["any", "all"], ["strategy", "requirement"]
    for field, order in (("quantifier", folds), ("recovery", recoveries)):
        if field in preferences and preferences[field] != order[0]:
            order.reverse()
    templates = [(digest(t), sorted(tuple(r["columns"]) for r in t["proof"]["requirements"]),
                  t["proof"]["selected"]) for t in lower]
    work, seen, paths = 0, {}, []
    operations = ("equal", "different") if cold else ("different",)
    for op, a, b, fold in product(operations, left, right, folds):
        work += len(needs)*len(strategies)
        if work > 10000:
            return "work_limit", paths, sum(not v for v in seen.values()), 10000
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
            if version in (3, 4):
                accepted = recovery == "requirement" and clauses == expected
            path = dict(program=program, reused=clauses in seen, source=routes[0] if routes else None, accepted=accepted)
            if routes:
                path["sources"] = routes
            paths.append(path)
            seen[clauses] = routes
            if accepted:
                return "verified", paths, sum(not v for v in seen.values()), work
    return "unresolved" if paths else "missing_ports", paths, sum(not v for v in seen.values()), work


def checked_ablation(problem, audit, sources, version=2):
    """Recompute every arm including cold polarity, transported answers and the order-only arm."""
    for arm in audit["comparison"]:
        order = {"quantifier": "all"} if arm["reverse_order"] else {}
        status, paths, executions, work = replay_order(problem, order, cold=not arm["method"],
                                                      lower=sources if arm["lower"] else (), version=version)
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
    adopted = version in (2, 3, 4)
    fields = ("event", "group", "before", "prior_group")
    for task, method in zip(body["preservation_problems"], current["methods"], strict=True):
        audit = method["audit"]
        # Non-producing records never enter the order-learning domain.
        if version == 4 and audit["status"] in ("not_triggered", "withdrawn"):
            from scripts.v19_discovery import checked_primary_problem
            from tests.bench.v14_computation_process import digest

            sources = sorted(digest(s) for s in current.get("sources", ()))
            if not checked_primary_problem(task, audit, sources):
                raise ValueError("Unverified non-producing method")
            continue
        if version == 4 and audit.get("primary") == "base_search":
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
        old = previous.get("discovery") or {}
        if old.get("learning") == "generated" and previous["phase"] == "settled":
            for prior, item in zip(previous["preservation_problems"], old["methods"], strict=True):
                last, strategies = item["audit"], prior["strategies"]
                if (prior["cohort"] == task["cohort"] or not strategies or last["status"] != "verified"
                        or last["definition"] != audit["definition"]
                        or adopted and any(s.get(k) is None for s in strategies for k in fields)
                        or any(s[k] in blocked for s in strategies for k in fields if k in s)):
                    continue
                _, paths, _, _ = replay_order(prior, {}, version=old.get("version", 1))
                reference = last["rewrite"]["reference_paths"] if last.get("primary") == "learned_order" else last["paths"]
                if paths != reference or not paths or not paths[-1]["accepted"]:
                    raise ValueError("Unverified attempt used to learn a search order")
                winner = paths[-1]["program"]
                for field in ("quantifier", "recovery"):
                    rejected = next((i for i, p in enumerate(paths, 1) if not p["accepted"]
                                     and dict(p["program"], **{field: winner[field]}) == winner), None)
                    if rejected is None:
                        continue
                    preferences[field] = winner[field]
                    witnesses.append(dict(cohort=prior["cohort"], events=[s["event"] for s in strategies],
                                          field=field, accepted=len(paths), rejected=rejected, preferred=winner[field]))
        if not witnesses:
            if rewrite != dict(status="insufficient_history"):
                raise ValueError("No paired successes and rejections for method rewriting")
            continue
        material = dict(version=1, method=audit["definition"], window=previous["id"], witnesses=witnesses)
        order = dict(status="generated", material=material, definition=canonical(material))
        if (rewrite["order"] != order or type(rewrite["elapsed_ns"]) is not int or rewrite["elapsed_ns"] < 0):
            raise ValueError("Changed method rewrite or invalid measurement")
        if adopted:
            if (audit.get("primary") != "learned_order"
                    or rewrite.get("reference_paths") != replay_order(task, {}, version=version)[1]
                    or rewrite["elapsed_ns"] != audit.get("elapsed_ns")):
                raise ValueError("A learned order was recorded but did not run as primary")
        for run, pref in ((audit, preferences if adopted else {}), (rewrite, preferences)):
            if (run["status"], run["paths"], run["executions"], run["work"]) != replay_order(task, pref, version=version):
                raise ValueError("Method comparison no longer starts with the same raw inputs")
        standard = replay_order(task, {}, version=version)[0] if adopted else audit["status"]
        same = True if rewrite["status"] == standard == "verified" else None
        if rewrite["same_result"] is not same:
            raise ValueError("Different recovery in the method rewrite")
