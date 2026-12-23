"""An independent finite checker for typed edits of read-set search."""
from collections import defaultdict
import heapq

from scripts.v21_effect_invention import digest, require


def strict(value):
    return type(value) is int and 0 <= value < 1 << 63


def check_question(q):
    require(set(q) == {"rows", "costs", "resources", "prices"} and len(q["resources"]) == len(q["costs"])
            and all(map(strict, q["costs"] + q["prices"])) and strict(sum(q["costs"] + q["prices"])),
            "Out-of-domain generator costs")
    for name, bound in (("rows", "costs"), ("resources", "prices")):
        for row in q[name]:
            require((name != "rows" or row) and row == sorted(set(row))
                    and all(strict(i) and 1 <= i <= len(q[bound]) for i in row), "Invalid generator edge")


def paid(q, chosen):
    return {j for i in chosen for j in q["resources"][i-1]}


def priority(q, chosen):
    total = sum(q["costs"][i-1] for i in chosen) + sum(q["prices"][i-1] for i in paid(q, chosen))
    return total, len(chosen), tuple(sorted(chosen))


def oracle(q):
    """Uniform-cost search from the first unmet obligation, with no rewrites."""
    check_question(q)
    queue = [(0, 0, ())]
    seen = {()}
    while queue:
        _, _, point = heapq.heappop(queue)
        row = next((r for r in q["rows"] if set(point).isdisjoint(r)), None)
        if row is None:
            return list(point)
        for i in row:
            child = priority(q, (*point, i))
            if child[2] not in seen:
                heapq.heappush(queue, child)
                seen.add(child[2])
    raise ValueError("Contradictory read task")


def unpack(generator):
    nodes = generator["nodes"]
    require(generator["version"] == 1 and generator["definition"] == digest(dict(version=1, nodes=nodes)),
            "Unsealed generator")
    cursor = 0

    def expect(op, sort, args):
        nonlocal cursor
        require(cursor < len(nodes), "Missing generator exit")
        row = nodes[cursor]
        value = row["value"]
        require(row == dict(op=op, sort=sort, args=args, value=value) and type(value) is int
                and all(type(i) is int for i in row["args"]), "Wrong typed generator connector")
        cursor += 1
        return value

    require(expect("input", "residual", []) == 0 and expect("pivot", "ports", [1]) == 0, "Changed generator input")
    rules = []
    while cursor < len(nodes) and nodes[cursor]["op"] == "bind":
        start = cursor
        selector = expect("bind", "pair", [1, start])
        require(1 <= selector <= 7, "Unknown read binder")
        tests = []
        while cursor < len(nodes) and nodes[cursor]["op"] == "test":
            k = expect("test", "bits", [start + 1])
            require(0 < abs(k) <= 14 and (not tests or abs(tests[-1]) < abs(k)), "Wrong test carrier")
            tests.append(k)
        require(expect("rewrite", "ports", list(range(start, cursor + 1))) == 0, "Detached rewrite")
        rules.append((selector, tuple(tests)))
    require(expect("expand", "children", [cursor]) == 0 and cursor == len(nodes) and len(set(rules)) == len(rules),
            "Lost exit, unused node or repeated edit")
    return rules


def patch(parent, item, child):
    old, new = unpack(parent), unpack(child)
    require(item["parent"] == parent["definition"] and item["child"] == child["definition"]
            and (item["entry"], item["boundary"]) == (1, len(parent["nodes"]) - 1)
            and item["removed"] == parent["nodes"][-1]
            and parent["nodes"][:-1] + item["inserted"] + [item["exit"]] == child["nodes"]
            and old == new[:-1], "The graph did not replace exactly one open boundary")
    return new[-1]


def evaluation(q, selected, residual):
    used = paid(q, selected)
    columns = defaultdict(set)
    for k, row in enumerate(residual):
        for i in row:
            columns[i].add(k)
    resources = {i: set(q["resources"][i-1]) for i in columns}
    prices = q["prices"]

    def bill(keys):
        return sum(prices[j-1] for j in keys)

    costs = q["costs"]
    quotes = {i: costs[i-1] + bill(resources[i] - used) for i in columns}

    def order(i):
        return (i, -i, costs[i-1], quotes[i], -bill(resources[i] & used), -len(columns[i]), len(columns[i]))

    def comparison(x, y):
        upper = costs[y-1] + bill(resources[y] - used - resources[x])
        flags = (y < x, quotes[y] < quotes[x], costs[y-1] < costs[x-1],
                 len(columns[y]) > len(columns[x]), len(columns[y]) == len(columns[x]),
                 bool(resources[x] & resources[y]), bill(resources[y] & used) > 0,
                 resources[x] == resources[y], len(columns[y]) == len(residual),
                 columns[x] <= columns[y], not (resources[y] - used - resources[x]),
                 quotes[y] == quotes[x], upper < costs[x-1], upper == costs[x-1])
        if columns[x] <= columns[y] and (upper, y) < (costs[x-1], x):
            return flags, {"from": x, "to": y, "cover": len(columns[x]), "bound": upper, "private": costs[x-1]}
        return flags, None

    return order, comparison


def reconstruct(q, rules, limit=100000):
    """Reconstruct actual expansions, including unsuccessful binding probes."""
    check_question(q)
    require(strict(limit) and limit, "Invalid work bound")
    seen = set()
    stack = [frozenset()]
    best = None
    forks = []
    created = removed = reads = probes = refused = 0
    status = "solved"
    while stack:
        chosen = stack.pop()
        if chosen in seen:
            continue
        if len(seen) == limit:
            status = "work_limit"
            break
        seen.add(chosen)
        key = priority(q, chosen)
        if best is not None and key >= best:
            continue
        residual = [r for r in q["rows"] if chosen.isdisjoint(r)]
        if not residual:
            best = key
            continue
        pivot = min(residual, key=len)
        created += len(pivot)
        active = list(pivot)
        testimony = []
        if len(active) > 1 and rules:
            order, compare = evaluation(q, chosen, residual)
            for number, (selector, tests) in enumerate(rules, 1):
                if len(active) <= 1:
                    break
                y = min(active, key=lambda i: order(i)[selector-1])
                for x in active[:]:
                    if x == y:
                        continue
                    flags, proof = compare(x, y)
                    for t in tests:
                        reads += 1
                        if flags[abs(t)-1] != (t > 0):
                            break
                    else:
                        probes += 1
                        if proof is None:
                            refused += 1
                        else:
                            testimony.append(dict(rule=number, **proof))
                            active.remove(x)
                            removed += 1
        require(active, "All branches were erased")
        forks.append(dict(selected=sorted(chosen), pivot=pivot, remaining=active, proof=testimony))
        stack.extend(chosen | {i} for i in reversed(active))
    selected = list(best[-1]) if status == "solved" else None
    return dict(status=status, selected=selected, states=len(seen), calls=len(forks), created=created,
                removed=removed, probes=probes, refused=refused, reads=reads, forks=forks)


def verify_example(program, record):
    data = record.copy()
    uid = data.pop("id")
    require(uid == digest(data) and record["parent"] == program["definition"], "Unbound generator example")
    out = reconstruct(record["q"], unpack(program), record["limit"])
    require(out == record["trace"] and (out["status"] != "solved" or out["selected"] == oracle(record["q"])),
            "Unrecoverable generator execution")


def compare(before, after):
    count = min(len(before["forks"]), len(after["forks"]))
    first = next((i+1 for i in range(count) if before["forks"][i] != after["forks"][i]),
                 count+1 if len(before["forks"]) != len(after["forks"]) else None)
    complete = before["status"] == after["status"] == "solved"
    require(not complete or before["selected"] == after["selected"], "Changed exact answer")
    return dict(complete=complete, first=first, states=before["states"] - after["states"],
                extensions=before["created"] - before["removed"] - after["created"] + after["removed"])


def feature_equations(point, cases):
    rows = [[i for i, (x, y) in enumerate(zip(point, other, strict=True), 1) if x != y] for other in cases]
    prices = [1, 1, 1, 1, 1, 2, 1, 2, 1, 4, 2, 1, 3, 3]
    return dict(rows=rows, costs=prices, resources=[[] for _ in prices], prices=[])


def evidence(examples):
    tables = {i: defaultdict(list) for i in range(1, 8)}
    probes = avoided = 0
    for e in examples:
        if e["trace"]["status"] != "solved":
            continue
        for j, fork in enumerate(e["trace"]["forks"], 1):
            available = fork["remaining"]
            if len(available) < 2:
                continue
            chosen = set(fork["selected"])
            residual = [r for r in e["q"]["rows"] if chosen.isdisjoint(r)]
            order, compare_pair = evaluation(e["q"], chosen, residual)
            bound = defaultdict(list)
            for selector in tables:
                bound[min(available, key=lambda i: order(i)[selector-1])].append(selector)
            avoided += (len(tables) - len(bound)) * (len(available)-1)
            for y, selectors in sorted(bound.items()):
                for x in available:
                    if y == x:
                        continue
                    probes += 1
                    flags, proof = compare_pair(x, y)
                    for selector in selectors:
                        tables[selector][flags].append((e["root"], dict(id=e["id"], fork=j, proof=proof)))
    return tables, probes, avoided


def rankings(examples, prior):
    tables, probes, avoided = evidence(examples)
    result = {}
    work = 0
    for selector, table in tables.items():
        require(all(len({item["proof"] is None for _, item in items}) == 1 for items in table.values()),
                "Ambiguous repair pattern")
        failures = sorted(x for x, v in table.items() if v[0][1]["proof"] is None)
        positives = sorted(set(table) - set(failures))
        for point in positives:
            columns = oracle(feature_equations(point, failures))
            active, prefix = [], []
            while True:
                missing = next((x for x in failures if all(point[i-1] == x[i-1] for i in active)), None)
                if missing is None:
                    break
                prefix.append(missing)
                attempt = reconstruct(feature_equations(point, prefix), prior)
                work += attempt["states"]
                active = attempt["selected"]
            require(active == columns, "Editing lost a cheaper separating observation")
            tests = tuple(i if point[i-1] else -i for i in columns)
            if (selector, tests) in prior or (selector, tests) in result:
                continue
            origins = {}
            hits = 0
            for key in positives:
                if all(key[i-1] == point[i-1] for i in columns):
                    for owner, witness in table[key]:
                        origins.setdefault(owner, witness)
                        hits += 1
            result[selector, tests] = (point, failures, list(origins.values()), hits)

    def rank(key):
        selector, tests = key
        _, _, origins, hits = result[key]
        return -len(origins), -hits, len(tests), selector, tests

    return [(rule, result[rule]) for rule in sorted(result, key=rank)], probes, avoided, work


def verify_fit(base, edit, rule, point, failures):
    require(edit["point"] == list(point) and rule == (edit["rule"]["selector"], tuple(edit["rule"]["tests"])),
            "Changed condition or initial binding")
    selected = []
    prior = unpack(base)
    history = []
    for step in edit["history"]:
        miss = next(x for x in failures if all(point[j-1] == x[j-1] for j in selected))
        require(step["plan"] == base["definition"] and step["other"] == list(miss), "Wrong editing parent")
        history.append(miss)
        q = feature_equations(point, history)
        result = reconstruct(q, prior)
        selected = oracle(q)
        require(step["attempt"] == result and result["selected"] == selected, "Lost generator self-application")
    require(selected == sorted(map(abs, rule[1])) and edit["work"] == sum(
        entry["attempt"]["states"] for entry in edit["history"]), "Incorrect condition search")
    expected = [dict(k=i, other=list(next(x for x in failures if all(
        j == i or point[j-1] == x[j-1] for j in selected)))) for i in selected]
    require(edit["deletions"] == expected, "No justification for a retained read")


def assessment(child, examples):
    result = []
    summary = defaultdict(lambda: dict(complete=True, extensions=0, states=0))
    for e in examples:
        attempt = reconstruct(e["q"], child, e["limit"])
        delta = compare(e["trace"], attempt)
        result.append(dict(id=e["id"], delta=delta, challenger=attempt))
        owner = summary[e["root"]]
        owner["complete"] &= delta["complete"]
        for field in ("states", "extensions"):
            owner[field] += delta[field]
    support = sorted(k for k, v in summary.items() if v["complete"] and min(v["states"], v["extensions"]) > 0)
    safe = all(v["complete"] and min(v["states"], v["extensions"]) >= 0 for v in summary.values())
    return dict(changes=result, summary=dict(summary), support=support, safe=safe)


def verify_derivation(base, observed, examples):
    require(len({e["id"] for e in examples}) == len(examples)
            and [e["order"] for e in examples] == sorted(e["order"] for e in examples), "Repeated or unordered root")
    for e in examples:
        verify_example(base, e)
    prior = unpack(base)
    if not examples:
        require(observed["status"] == "no_examples", "Invented generation opportunities")
        return
    options, probes, avoided, states = rankings(examples, prior)
    work = observed["work"]
    require((work["probes"], work["avoided"]) == (probes, avoided), "Wrong actual binding count")
    if observed["status"] == "work_limit":
        require("child" not in observed, "Unfinished edit published")
        return
    require(work["candidates"] == len(options) and work["states"] == states,
            "Omitted generator candidates or self-editing work")
    rejected = []
    for rule, (point, failures, witnesses, hits) in options:
        stats = assessment([*prior, rule], examples)
        if not stats["safe"] or not stats["support"]:
            rejected.append(dict(rule=dict(selector=rule[0], tests=list(rule[1])), summary=stats["summary"]))
            continue
        require(observed["status"] == "candidate" and observed["comparison"] == stats
                and observed["rejected"] == rejected, "Wrong first improving edit or difference")
        proposal = observed["proposal"].copy()
        uid = proposal.pop("definition")
        require(uid == digest(proposal) and proposal["sources"] == [e["id"] for e in examples]
                and proposal["through"] == max(e["order"] for e in examples)
                and proposal["roots"] == sorted({e["root"] for e in examples})
                and proposal["support"] == stats["support"] and proposal["hits"] == hits
                and proposal["witnesses"] == witnesses, "Lost edit witnesses")
        require(patch(base, proposal["patch"], observed["child"]) == rule, "Different generated operator")
        verify_fit(base, proposal["edit"], rule, point, failures)
        return
    require(observed["status"] == "no_improvement" and observed["rejected"] == rejected,
            "Unvalidated generator was issued")
