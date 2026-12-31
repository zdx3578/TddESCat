"""Independent check of binary movement experiments on the same evidence.

An unobserved fibre permits both outcomes. Its presence never counts as an
opposing answer or as independent support for another key.
"""
from itertools import combinations, product

from scripts.v22_operational import require


def raw_keys(guard):
    """Expand the limited language for the checker only, using original column indices."""
    groups = guard["aliases"]
    indices = [i for g in groups for i in g]
    require(all(groups) and len(set(indices)) == len(indices) and
            all(type(i) is int and 1 <= i <= len(guard["ops"]) for i in indices),
            "invalid alias partition")
    cells = {}
    for item in guard["alternatives"]:
        key, value = item["key"], item["answer"]
        require(key and len(key) == len(set(key)) and
                all(type(i) is int and 1 <= i <= len(groups) for i in key) and
                (value is None or type(value) is int and value in (1, 2)), "invalid binary key")
        for member in product(*(groups[i-1] for i in key)):
            mask = sum(1 << (i-1) for i in member)
            require(mask not in cells, "duplicate explanation")
            cells[mask] = value
    return cells


def conflicts(rows):
    """Count a pair only once even if it opposes in several columns."""
    pairs = sum(any(x is not None and y is not None and x != y for x, y in zip(a, b, strict=True))
                for a, b in combinations(rows, 2))
    outstanding = sum(1 in col and 2 in col for col in zip(*rows, strict=True))
    return pairs, outstanding


def choices(calls):
    usable = [c for c in calls if c["guard"] is not None and not c["outside"]]
    queries = [j for j, c in enumerate(usable) if c["purpose"] == "moves" and c["guaranteed"] == 1]
    if len(queries) < 2:
        return None
    menu = [tuple(c["command"]) for c in usable]
    require(len(set(menu)) == len(menu), "duplicate command")
    base = usable[0]["guard"]
    columns = []
    for c in usable:
        g = c["guard"]
        if (not 1 <= len(g["ops"]) <= 11 or g["omitted"] or
                g["status"] not in ("defined", "outside_image", "disagreement") or
                any(base[k] != g[k] for k in ("ops", "basis", "slots", "depth"))):
            return None
        column = raw_keys(g)
        if not column or (columns and column.keys() != columns[0].keys()):
            return None
        require(({1, 2} <= set(column.values())) == (g["status"] == "disagreement"),
                "unjustified binary conflict")
        columns.append(column)

    # Collapse equal rows *after* intersecting the alias partitions of all queries.
    members = {}
    for key in sorted(columns[0]):
        members.setdefault(tuple(col[key] for col in columns), []).append(key)
    rows = list(members)
    classes = [dict(masks=masks, answers=row) for row, masks in members.items()]
    ranking = []
    for j in queries:
        require(usable[j]["guard"]["status"] == "disagreement", "ineligible probe")
        outcomes = []
        for value in (1, 2):
            survivors = [i for i, row in enumerate(rows, 1) if row[j] is None or row[j] == value]
            cost = conflicts([rows[i-1] for i in survivors])
            outcomes.append(dict(value=value, survivors=survivors, cost=cost))
        ranking.append(dict(command=menu[j], outcomes=outcomes, worst=max(x["cost"] for x in outcomes)))
    best = min(row["worst"] for row in ranking)
    return dict(menu=menu, classes=classes, before=conflicts(rows), ranking=ranking,
                preferred=[r["command"] for r in ranking if r["worst"] == best])


def refine_trial(trial, models, anchor, before, invalid):
    from scripts.v22_operational import digest

    if (not trial or trial["kind"] != "moves" or trial["guaranteed"] != 1 or
            any(trial[k] in invalid for k in ("binding", "problem", "id"))):
        return trial
    row, = [r for r in models if r["id"] == trial["id"]]
    if sum(c["purpose"] == "moves" and c["guaranteed"] == 1 for c in row["predictions"]) < 2:
        return trial

    def link(call):
        raw = {k: v for k, v in call.items() if k != "composition"}
        problem = digest([anchor, trial["id"], call["command"]])
        return dict(problem=problem, binding=digest([before, problem, row["slots"], trial["sources"],
                                                     row["evidence"], raw]))

    candidates = [c for c in row["predictions"] if not invalid or not any(v in invalid for v in link(c).values())]
    table = choices(candidates)
    if not table:
        return trial
    old = table["ranking"][0]
    require(old["command"] == tuple(trial["command"]), "changed primary experiment order")
    if all(r["worst"] == old["worst"] for r in table["ranking"]):
        return trial
    chosen = table["preferred"][0]
    probe, = [c for c in candidates if tuple(c["command"]) == chosen]
    best, = [r for r in table["ranking"] if r["command"] == chosen]
    choice = dict(seal=digest(table), original=trial["command"], before=table["before"], initial=old["worst"],
                  worst=best["worst"], branches=[o["cost"] for o in best["outcomes"]],
                  classes=len(table["classes"]), probes=len(table["ranking"]))
    return dict(trial, command=chosen, choice=choice, **link(probe))
