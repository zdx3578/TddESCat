"""Recompute a pre-command frontier from public projections and prior receipts."""

from bisect import bisect_right
from collections import defaultdict

from scripts.v22_operational import digest, require
from scripts.v22_search_reach import code


def interpretations(values, observed, confirmed):
    """No two different uniform answers survive any one complete frame."""
    outcomes = set(values)
    direct = outcomes.intersection(observed) if confirmed else set()
    # Count newly enumerable pairs when adding each distinct answer.
    return dict(guaranteed=sum(range(len(direct))), possible=sum(range(len(outcomes))))


def protection(samples, frame, command, offer, forecasts):
    if not offer or offer["kind"] not in ("prepare", "continue"):
        return "clear"
    plan = offer.get("plan")
    if plan is None:
        return "unknown"
    same = command == tuple(offer["command"])
    if offer["kind"] == "continue":
        if not same:
            return "reserved"
        if "protected" not in plan:
            return "unknown"
        retained = plan["protected"]
    else:
        retained = plan["holds"]
        if (retained or not same) and list(command) not in plan["universal"]:
            return "unproven"
    if not retained:
        return "clear"
    width = frame.shape[1]
    holds = {(x, y): v for x, y, v in retained}
    if any(frame[y, x] != v for (x, y), v in holds.items()):
        return "stale"
    for e in forecasts:
        for x, y in e["members"]:
            if (x, y) in holds and any(a["value"] != holds[x, y] for a in e["evidence"]):
                return "damage"
    cells = [y*width+x for x, y, _ in [*plan["holds"], *plan["wanted"]]]
    guarded = {1+y*width+x for x, y in holds}
    current = frame.ravel()
    covered = False
    for s in samples:
        if tuple(s.command) != command or any(s.prior[k] != current[k] for k in cells):
            continue
        if not guarded.isdisjoint(s.words):
            return "damage"
        covered = True
    return "clear" if covered else "unknown"


def dominated_by(scores):
    """Independent prefix minima, queried by binary search in each colour count."""
    groups = defaultdict(list)
    for j, s in enumerate(scores, 1):
        if s["work"] is not None:
            groups[s["work"]["clicks"], s["guaranteed"]].append(
                (-s["affected"], s["work"]["reads"], j))
    bounds = defaultdict(dict)
    for (clicks, g), parts in groups.items():
        by_impact, best = [], []
        lowest = None
        for neg, cost, j in sorted(parts):
            if lowest is None or cost < lowest[0]:
                lowest = cost, j
            by_impact.append(neg)
            best.append(lowest)
        bounds[clicks][g] = by_impact, best
    defeated = [0] * len(scores)
    for i, s in enumerate(scores):
        work = s["work"]
        if work is None:
            continue
        lookup = bounds[work["clicks"]]
        for g in sorted(lookup, reverse=True):
            if g < s["guaranteed"]:
                break
            impact, best = lookup[g]
            last = bisect_right(impact, -s["affected"])
            if last:
                cost, j = best[last-1]
                if cost <= work["reads"] and scores[j-1] != s:
                    defeated[i] = j
                    break
    return defeated


def components(roots, ancestry):
    """Consume each incidence once, even if overlapping roots form a chain."""
    owner, edges = {}, defaultdict(set)
    for root in roots:
        for group in ancestry[root]:
            other = owner.setdefault(group, root)
            edges[other].add(root)
            edges[root].add(other)
    remaining = set(roots)
    count = 0
    while remaining:
        count += 1
        todo = [remaining.pop()]
        while todo:
            new = edges[todo.pop()] & remaining
            remaining.difference_update(new)
            todo.extend(new)
    return count, owner.keys()


def discriminate(active, candidates, extensions, groups, permissions):
    """Simulate the existing retention and passive verdicts, one root per origin set."""
    roots, ancestry = {}, {}

    def origin(issue):
        key = issue["problem"]
        if key not in roots:
            ancestors = {groups.get(s) for s in issue["sources"]}
            roots[key] = digest(sorted(ancestors)) if ancestors and None not in ancestors else None
            if roots[key] is not None:
                ancestry[roots[key]] = ancestors
        return roots[key]

    passive = defaultdict(set)
    for test in extensions:
        if test["masked"] or origin(test) is None:
            continue
        outcomes = set(test["outside"]) | {test["constant"]}
        verdicts = {"constant" if value == test["constant"] else "copy" for value in outcomes}
        if len(verdicts) > 1:
            passive[tuple(test["command"])].add(origin(test))

    attached = {c: components(roots, ancestry) for c, roots in passive.items()}
    queries, ids = {}, {}
    basis, rows, scores = [], [], []
    for vote, inputs, work in candidates:
        problem, command, root = vote["problem"], tuple(vote["command"]), origin(vote)
        if problem not in queries:
            basis.append(dict(problem=problem, origin=root, inputs=sorted(inputs), support=digest(vote["sources"])))
            queries[problem] = len(basis)
        answers = set(vote["values"]) | {vote["reference"]}
        if vote["test"] and not vote["test"]["masked"]:
            answers.add(vote["test"]["constant"])
        out = interpretations(answers, vote["guard"]["observed"], root is not None)
        require(out["possible"] > 0, "experiment has no alternative")
        # A supported first hit can retain its address. A complete mismatch
        # restricts it. Missing origins cannot change this decision.
        commitments = dict(zip(vote["values"], vote["ports"], strict=True))
        if root is None or len({commitments.get(v) for v in answers} | {None}) < 2:
            root = None
        count, seen = attached.get(command, (0, ()))
        affected = count + int(root is not None and ancestry[root].isdisjoint(seen))
        key = out["guaranteed"], affected, None if work is None else (work["reads"], work["clicks"])
        if key not in ids:
            scores.append(dict(guaranteed=out["guaranteed"], affected=affected, work=work))
            ids[key] = len(scores)
        rows.append(dict(basis=queries[problem], command=code(command), score=ids[key],
                         possible=out["possible"], reference=vote["reference"], exploratory=out["guaranteed"] == 0))
    defeated = dominated_by(scores)
    slots = {code(c): i for i, c in enumerate(active)}
    tied = [(slots[r["command"]], i) for i, r in enumerate(rows, 1) if not defeated[r["score"]-1]]
    companions = [dict(command=code(c), origins=sorted(passive[c]), affected=attached[c][0])
                  for c in active if c in passive]
    blocked = [dict(command=code(c), reason=permissions[c]) for c in active if permissions.get(c, "clear") != "clear"]
    return dict(version=1, conditional="separate_complete", missing=0, companions=companions,
                basis=basis, scores=scores, defeated=defeated, rows=rows,
                winner=min(tied)[1] if tied else None, blocked=blocked)


def preparation_failure(order, route, paid, groups, frame, result, event):
    """Keep an actual, separately refuted caller input. Never give the observer a vote."""
    if (order["mode"] in ("no_failure", "no_retention", "shadow", "no_discovery")
            or not route or not paid or not route["served"] or not paid["served"]
            or paid["handoff"]["status"] != "refuted" or paid["event"] != event
            or route["before"] != order["before"] or paid["before"] != order["before"]
            or route["selected"] != order["selected"] or route["selected"] != paid["selected"]
            or route["question"] != paid["question"]):
        return None
    proposal = route["offer"]
    if (not proposal or proposal["kind"] != "prepare" or proposal["proof"] != paid["withdrawn"]
            or proposal["command"] != order["selected"]):
        return None
    task, effect = proposal["plan"], proposal["effect"]
    goal = effect["prior"]
    requested = sorted([x, y, goal] for x, y in effect["members"])
    if (task["holds"] or not requested or requested != sorted(task["wanted"]) or effect["phase"] != 0
            or not task["sources"] or not set(task["sources"]) <= set(order["reads"])):
        return None
    # A prior consumer is allowed to share evidence with this new test.
    # Its failure itself must have an independent public receipt.
    root = groups.get(event)
    if (not root or root in {groups.get(e) for e in order["reads"]}
            or not all(groups.get(e) for e in task["sources"])):
        return None
    sites = sorted(1+x+y*frame.shape[1] for x, y, _ in requested)
    inputs = {int(frame[y, x]) for x, y, _ in requested}
    outputs = {int(result[y][x]) for x, y, _ in requested}
    if (len(set(sites)) != len(sites) or len(inputs) != 1 or len(outputs) != 1
            or goal in inputs or goal in outputs):
        return None
    c = proposal["command"]
    problem = digest([order["anchor"], c[0], sites, min(inputs), 0])
    stamp = order["frontier"]["discrimination"]
    if not any(r["command"] == code(c) and stamp["basis"][r["basis"]-1]["problem"] == problem
               and stamp["scores"][r["score"]-1]["guaranteed"] > 0 for r in stamp["rows"]):
        return None
    return dict(problem=problem, scope=proposal["scope"], proof=proposal["proof"], caller=task["caller"],
                goal=goal, observed=min(outputs), group=root)


def revisit_preparation(stamp, candidates, scope, samples, active, offer, width, retained):
    """Recover the consumer of one *identical* computation from an earlier paid preparation."""
    original = stamp["winner"]
    if original is None:
        return stamp
    old, inputs, work = candidates[original-1]
    cmd = tuple(old["command"])
    if (old["trigger"] != "failure" or old["path"] != "new" or work is None
            or old["test"] or len(old["values"]) < 2):
        return stamp
    last = next((i for i in reversed(range(len(samples))) if tuple(samples[i].command) == cmd), None)
    if last is None:
        return stamp
    cursor = next((p for p in reversed(scope.cursors) if p["slot"] == last+1), None)
    witness = cursor and cursor.get("preparation")
    if (not witness or code(cmd) not in cursor["eligible"] or cursor["event"] != samples[last].event
            or scope.groups.get(cursor["event"]) != witness["group"] or tuple(witness["caller"]) not in active
            or witness["goal"] not in old["values"] or witness["goal"] not in old["guard"]["observed"]
            or witness["observed"] != old["reference"] or old["reference"] not in old["guard"]["observed"]):
        return stamp
    reserved = {p["reserved"] for p in scope.cursors if "reserved" in p}
    occupied = {1+y*width+x for x, y in ((offer or {}).get("effect") or {}).get("members", ())}
    def available(row):
        q = digest(["effect_discrimination", ["search_experiment", row["problem"], row["command"]]])
        return q not in reserved and occupied.isdisjoint(row["sites"])

    reader = retained.get((old["problem"], cmd))
    if (not reader or not available(old) or reader["event"] != cursor["event"]
            or reader["status"] != "supported" or reader["retired"] is not None or reader["program"] is None
            or reader["port"] != old["ports"][0] or cursor["event"] not in old["sources"]):
        return stamp
    n = old["sources"].index(cursor["event"])
    if (reader["checked"] != n or reader["support"] != digest([old["sources"][:n], old["answers"][:n]])
            or (witness["problem"], cmd) in retained):
        return stamp
    base = stamp["rows"][original-1]
    if not stamp["scores"][base["score"]-1]["guaranteed"]:
        return stamp
    for idx, (new, ports, cost) in enumerate(candidates, 1):
        if idx == original or new["problem"] != witness["problem"] or tuple(new["command"]) != cmd:
            continue
        fields = ("prior", "sources", "answers", "phase", "ports", "values", "reference",
                  "path", "trigger", "guard", "test")
        if (any(new[k] != old[k] for k in fields) or list(inputs) != list(ports) or work != cost
                or stamp["rows"][idx-1]["score"] != base["score"] or not available(new)
                or cursor["event"] not in new["sources"]
                or new["answers"][new["sources"].index(cursor["event"])] != witness["observed"]
                or new["problem"] != digest([samples[0].before, cmd[0], new["sites"], new["prior"], 0])):
            return stamp
        link = dict(original=original, before=cursor["before"], event=cursor["event"],
                    seal=cursor["seal"], reader=reader["binding"], **witness)
        return dict(stamp, winner=idx, revisit=link)
    return stamp
