"""Independent reconstruction of complete shortest layers for worker receipts."""


def check(ok, message):
    if not ok:
        raise ValueError(message)


def canonical(values, sizes):
    raw = tuple(values)
    parts = []
    for size in sizes:
        start = len(parts)
        parts.extend(sorted(raw[start:start + size]))
    return tuple(parts)


def reverse_layers(proof):
    sizes = proof.get("sizes") or [len(proof["targets"])]
    start, goal = tuple(proof["initial"]), tuple(proof["targets"])
    check(goal == canonical(goal, sizes) and start == canonical(start, sizes), "unsorted role occupancy")
    inverse = []
    for move in proof["moves"]:
        inv = [0]*len(move)
        for i, site in enumerate(move, 1):
            inv[site-1] = i
        inverse.append(inv)
    queue = [goal]
    layers = {goal: 0}
    edges = {goal: []}
    counts = {goal: 1}
    # Every row before the origin distance has to be expanded, even
    # when the first predecessor for the origin is already known.
    for state in queue:
        if start in layers and layers[state] >= layers[start]:
            break
        for key, inv in enumerate(inverse, 1):
            parent = canonical((inv[x-1] for x in state), sizes)
            distance = layers[state]+1
            if parent not in layers:
                check(len(queue) < 65536, "origin beyond production state limit")
                queue.append(parent)
                layers[parent], edges[parent], counts[parent] = distance, [], 0
            if layers[parent] == distance:
                edges[parent].append((key, state))
                counts[parent] += counts[state]
    check(start in layers, "no joint solution")
    return layers, edges, counts


def verify_inverse(proof, traces):
    domain = proof.get("inverse")
    if not domain:
        return None
    layers, edges, counts = reverse_layers(proof)
    sizes = proof.get("sizes") or [len(proof["targets"])]
    origin = tuple(proof["initial"])
    rows = {r["id"]: r for r in domain["rows"]}
    check(len(rows) == len(domain["rows"]) and tuple(rows[domain["root"]]["state"]) == origin,
          "detached inverse proof")
    active = {origin}
    order = [origin]
    used = set()
    for s in order:
        for key, after in edges[s]:
            used.add(key)
            if after not in active:
                active.add(after)
                order.append(after)
    check(len(active) == len(rows) and active == {tuple(r["state"]) for r in rows.values()}
          and sorted(used) == domain["used"], "missing or repeated inverse dependency")
    for row in rows.values():
        state = tuple(row["state"])
        got = [(key, tuple(rows[i]["state"])) for key, i in row["edges"]]
        check(sorted(edges[state]) == got and layers[state] == row["distance"]
              and str(counts[state]) == row["count"], "withdrawn or missing optimal action")
    check([p[0] for p in proof["paths"]] == sorted(k for k, _ in edges[origin]),
          "missing binding with equal cost")
    for path, trace in zip(proof["paths"], traces, strict=True):
        state = origin
        for key, following in zip(path, trace, strict=True):
            check((key, tuple(following)) in edges[state], "path left the tight subgraph")
            state = tuple(following)
    first = 0
    best = None
    for role, size in enumerate(sizes, 1):
        for site in proof["targets"][first:first+size]:
            times = {}
            for s in reversed(order):
                present = site in s[first:first+size]
                choices = [(0 if present and times[after][0] == 0 else times[after][0]+1, times[after][1])
                           for _, after in edges[s]]
                earliest = min((t for t, _ in choices), default=0)
                ways = sum(n for t, n in choices if t == earliest) if choices else 1
                times[s] = (earliest, ways)
            key = (times[origin][0], role, site)
            if best is None or key < best[0]:
                at = [0 if site in origin[first:first+size] and times[s][0] == 0 else 1+times[s][0]
                      for _, s in sorted(edges[origin])]
                best = key, first, first+size, at, str(times[origin][1])
        first += size
    (earliest, role, site), begin, end, at, count = best
    for trace, expected in zip(traces, at, strict=True):
        actual = max((i+1 for i, s in enumerate([origin, *trace]) if site not in s[begin:end]), default=0)
        check(actual == expected, "stable time does not belong to the selected representative")
    return dict(role=role, site=site, best=earliest, count=count, at=at)


def verify_purpose(control):
    """Recompute the no-holding dispatch on the same question and costs."""
    plan = control["plan"]
    purpose = plan["purpose"]
    worker = control["backend"]
    data, answer = worker["input"], worker["result"]
    proof, timing = data["proof"], answer.get("timing")
    i = answer["selected"] - 1
    other = min(range(len(data["actions"])), key=lambda k:
                (data["costs"][k] if data["supported"] else 0, -answer["separated"][k],
                 data["costs"][k], data["changes"][k], k))
    check(purpose["without"] == data["actions"][other]
          and purpose["changed_first"] is (other != i)
          and purpose["changed_order"] is (proof["paths"][i] != purpose["baseline"])
          and purpose["distance"] == data["costs"][i] and purpose["unit"] == "public_command",
          "inconsistent action cost or counterfactual")
    stable = purpose["stable"]
    check((stable is None) == (timing is None), "missing timing dependency")
    if timing:
        frontier = proof["inverse"]
        rows = {r["id"]: r for r in frontier["rows"]}
        node = rows[frontier["root"]]
        check(node["count"] == purpose["count"], "wrong tie count")
        baseline = []
        while node["distance"]:
            key, index = min(node["edges"])
            baseline.append(key)
            node = rows[index]
        at = timing["at"][i]
        check(baseline == purpose["baseline"]
              and (stable["role"], stable["site"], stable["best"], stable["earliest_count"])
              == (timing["role"], timing["site"], timing["best"], timing["count"])
              and stable["at"] == at and stable["remaining"] + at == purpose["distance"]
              and stable["state"] == (proof["initial"] if not at else answer["traces"][i][at-1]),
              "lost a tied continuation or premature coverage")
    if purpose.get("guarantee", {}).get("status") == "unanimous":
        check(plan["answer"]["status"] == "yes" and not plan["projection"]["fields"],
              "claim of unanimity under unmet conditions")
    return purpose


def verify_relation_windows(plan, step, control, verdict, frames, totals):
    q = plan["question"]
    roles = q.get("components", [q])
    stable = plan["purpose"]["stable"]
    before = q["start"] if step == 1 else plan["trace"][step-2]
    after = plan["trace"][step-1]
    move = plan["moves"][plan["path"][step-1]-1]
    relations, offset = [], 0
    for role, c in enumerate(roles, 1):
        size = len(c["start"])
        for site in c["targets"]:
            old = site in before[offset:offset+size]
            new = site in after[offset:offset+size]
            scheduled = bool(stable and stable["role"] == role and stable["site"] == site and step >= stable["at"])
            relations.append(dict(role=role, site=site, before=old, after=new, scheduled=scheduled,
                                  exchange_model=old and new and move[site-1] != site))
        offset += size
    check(control["current"]["relations"] == relations, "wrong pre-dispatch obligations")
    official = verdict["index"]-1
    for k, (frame, row) in enumerate(zip(frames, verdict["windows"], strict=True)):
        if row["status"] != "compared":
            continue
        assigned = all(sum(int(frame[y, x]) == c["color"] for x, y in plan["sites"]) == len(c["start"])
                       for c in roles)
        check(row["assigned"] is assigned, "incorrect role multiplicities")
        checked = row["complete"] and row["references"]
        for r, item in zip(relations, row["relations"], strict=True):
            x, y = plan["sites"][r["site"]-1]
            covered = int(frame[y, x]) == roles[r["role"]-1]["color"]
            check(item == dict(role=r["role"], site=r["site"], observed=covered if checked else None,
                               contact=covered and not r["before"], lost=r["before"] and not covered,
                               retained=r["before"] and covered, scheduled=r["scheduled"]),
                  "lost or misclassified partial coverage")
            if k == official:
                totals["target_reads"] += 1
                totals["target_missing"] += not checked
                totals["target_correct"] += checked and covered == r["after"]
                totals["target_scheduled"] += r["scheduled"]
                totals["target_held"] += r["scheduled"] and checked and covered
                totals["exchange_predictions"] += r["exchange_model"]
    debate = control.get("debate")
    result = verdict["windows"][official]
    if not debate:
        check(verdict["debate"] is None, "unasked rival adjudication")
        return
    trial = control["backend"]["result"]["selected"]-1
    judgments = dict(retained=[], rejected=[], pending=[], scope=debate["scope"])
    for j, options in enumerate(debate["classes"], 1):
        pair = options[trial]
        if not pair or not result.get("complete") or not result.get("references"):
            key = "pending"
        elif debate["reads"][pair[0]-1]["positions"] == result["observed"]:
            key = "retained"
        else:
            key = "rejected"
        judgments[key].append(j)
        totals["candidates_"+key] += 1
    check(judgments == verdict["debate"], "wrong competitor withdrawal")
