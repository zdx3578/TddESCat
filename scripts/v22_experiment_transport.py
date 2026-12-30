"""Reconstruct a proposed map between distinct, fully specified clicks."""
from scripts.v14_click_binding import click_partition
from scripts.v22_experiment_definitions import fibre, collision
from scripts.v22_operational import digest, require


def projections(frame, width, command):
    x, y = command[1:]
    if command[0] != 6 or not (0 <= x < min(64, width) and 0 <= y < min(64, len(frame)//width)):
        return None
    parts, owner, _, parents = click_partition(frame.reshape(-1, width).tolist())
    source = owner[x, y]
    component = {source}
    while True:
        added = {target for target, roots in parents.items() if not component.isdisjoint(roots)}
        added.update(parent for child in component for parent in parents[child])
        if added <= component:
            break
        component.update(added)

    def signal(block):
        return digest(sorted((1 + a + width*b, int(parts[r][0])) for r in block for a, b in parts[r][1]))

    return signal([source]), signal(component)


def reconstruct(state, pool, request, row):
    prefix = pool.domain[0]
    numbers = request["indices"] + [0]
    origins = list(dict.fromkeys(row["origins"]))
    cache = state["cache"]
    charge = sum(i not in cache for i in numbers)*len(prefix.current) + 2*len(numbers)*(1+len(origins))
    if charge > state["left"]:
        return dict(path="incomplete", spent=0)
    state["left"] -= charge
    for i in numbers:
        if i not in cache:
            s = pool.samples[i-1] if i else None
            cache[i] = projections(s.prior if i else prefix.current, prefix.width, s.command if i else pool.command)
    if any(cache[i] is None for i in numbers):
        return dict(path="unread", spent=charge)
    answers = request["answers"]
    alternatives, keys = [], []
    for j, role in enumerate(("owner", "closure")):
        signals = [cache[i][j] for i in numbers]
        names = {x: k for k, x in enumerate(dict.fromkeys(signals), 1)}
        column = [(names[x],) for x in signals]
        keys.append(column)
        alternatives.append(dict(role=role, signal=signals[-1], proof=fibre(column[:-1], answers, column[-1], [])))
    deletions = []
    for origin in origins:
        remaining = [k for k, z in enumerate(row["origins"]) if z != origin]
        labels = [answers[k] for k in remaining]
        values = set()
        for column in keys:
            data = [column[i] for i in remaining]
            if column[-1] in data and collision(data, labels) is None:
                values.add(labels[data.index(column[-1])])
        deletions.append(dict(origin=origin, values=sorted(values)))
    return dict(path="checked", spent=charge, alternatives=alternatives, deletions=deletions)


def lookup(row, route):
    return "role", row["problem"], route["role"], route["signal"]


def forecast(state, pool, history, request, row, spec, diagram):
    if (pool.command[0] != 6 or pool.mode == "no_opportunity" or spec["exact"]
            or row["application"]["use"]):
        return None
    if None in row["origins"] or (diagram and diagram["status"] != "reconstructed"):
        return dict(path="unassigned", spent=0)
    commands = [list(pool.samples[i-1].command) for i in request["indices"]]
    require(all(c[0] == 6 and c != list(pool.command) for c in commands), "changed role domain")
    k = row["index"]
    shared = k in state["proofs"]
    if not shared:
        state["proofs"][k] = reconstruct(state, pool, request, row)
    model = state["proofs"][k]
    spent = 0 if shared else model["spent"]
    if model["path"] != "checked":
        return dict(path=model["path"], spent=spent)
    options = model["alternatives"]
    values = sorted({u["proof"]["value"] for u in options if u["proof"]["status"] == "defined"})
    value = values[0] if len(values) == 1 else None
    routes = []
    for j, t in enumerate(options):
        old = None if pool.mode == "no_retention" else history.get(lookup(row, t))
        usable = False
        ancestor = None
        if old and old["authorized"]:
            ancestor = old["binding"]
            i = row["sources"].index(old["event"])
            n = old["checked"]
            require(i >= n and commands[i] == old["command"] and i+1 in t["proof"]["support"] and
                    old["group"] == row["origins"][i] and request["answers"][i] == old["value"] and
                    old["support"] == digest([row["sources"][:n], request["answers"][:n]]) and
                    lookup(row, t) == lookup(row, old), "detached role confirmation")
            usable = t["proof"]["status"] == "defined" and t["proof"]["value"] == old["value"]
        other = options[1-j]["proof"]
        routes.append(dict(**t, previous=digest(old) if old else None, ancestor=ancestor, usable=usable,
                           without=other["value"] if other["status"] == "defined" else None))
    path = ("unsupported" if not values else "split" if value is None else
            "reuse" if any(t["usable"] for t in routes) else "trial")
    return dict(path=path, spent=spent, commands=commands, routes=routes, values=values, value=value,
                deletions=model["deletions"], control=False)


def measure(t, actual, separation, mode):
    if not t or "routes" not in t:
        return None
    errors = None if not actual or t["value"] is None else sum(y != t["value"] for y in actual)
    status = ("withdrawn" if t["path"] == "withdrawn" else "unanswered" if t["value"] is None else
              "unknown" if errors is None or separation != "separate" or mode == "shadow" else
              "refuted" if errors else "supported")
    return dict(status=status, separation=separation, misses=errors)


def retain(history, p, r, answers, event, command):
    m = r.get("transport")
    if not m or m["status"] == "withdrawn":
        return
    routes = p["transport"]["routes"]
    for t in routes:
        key = lookup(p, t)
        old = history.get(key)
        require(t["previous"] == (digest(old) if old else None), "expired role receipt")
        if old and old["authorized"]:
            if not t["usable"] or any(y != old["value"] for y in r["actual"]):
                history[key] = dict(event=event, binding=p["binding"], authorized=False, retired=old["binding"])
        elif m["status"] == "supported" and t["proof"]["status"] == "defined":
            if (t["role"] == "closure" and t["without"] is not None and
                    t["proof"]["support"] == routes[0]["proof"]["support"]):
                continue
            history[key] = dict(event=event, binding=p["binding"], authorized=True, command=list(command),
                                group=r["group"], role=t["role"], signal=t["signal"], value=t["proof"]["value"],
                                checked=len(p["sources"]), support=digest([p["sources"], answers]))
