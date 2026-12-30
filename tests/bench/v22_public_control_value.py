"""Measure consumer values against the start of the actual preparation.

The opening obligation and the later state of that same target are distinct.
A touched and restored position is not a newly acquired one. A removed vote
can change the command at most once per physical address and kind of cut.
"""
from collections import Counter, defaultdict

import numpy as np

from scripts.v22_operational import require
from tests.bench.v22_handoff_arms import exterior


def membership(goal, start, frames):
    require(goal and len({(x, y) for x, y, _ in goal}) == len(goal), "missing or repeated consumer cells")
    shape = np.shape(start)
    require(frames and len(shape) == 2 and all(np.shape(f) == shape for f in frames)
            and all(0 <= x < shape[1] and 0 <= y < shape[0] for x, y, _ in goal), "wrong consumer scope")
    initial = hits = maintained = restored = new = lost = missing = 0
    for x, y, desired in goal:
        a, b = start[y][x] == desired, frames[-1][y][x] == desired
        initial += int(a)
        hits += int(b)
        if a and b:
            if any(f[y][x] != desired for f in frames):
                restored += 1
            else:
                maintained += 1
        elif b:
            new += 1
        elif a:
            lost += 1
        else:
            missing += 1
    require(maintained+restored+new == hits and initial == maintained+restored+lost
            and hits+lost+missing == len(goal), "incomplete consumer assessment")
    return dict(initial=initial, hits=hits, total=len(goal), maintained=maintained, restored=restored,
                new=new, lost=lost, still_missing=missing, net=new-lost, complete=hits == len(goal),
                newly_complete=hits == len(goal) > initial, **exterior(start, frames, goal))


def baseline(case, stream, rows):
    """Only an executed handoff has an earlier outstanding consumer obligation."""
    offer, n = case["offer"], case["index"]
    require(0 < n < len(stream), "missing pre-action state")
    if offer["kind"] != "continue":
        return n-1
    i = stream[n]["step"]-1
    require(n >= 2 and 0 < i < len(rows), "missing parent preparation")
    earlier, current = rows[i-1], rows[i]
    root = earlier["request"]
    call = root.get("next")
    require(offer["opened"] == stream[n-1]["event"] == earlier["event"] == current["before"]
            and earlier["before"] == stream[n-2]["event"] and earlier["segment"] == current["segment"]
            and root["kind"] == "prepare" and root["served"] and root["handoff"] == "ready"
            and call and call["status"] == "executed" and call["step"] == current["step"] == earlier["step"]+1
            and call["event"] == current["event"] == stream[n]["event"]
            and call["action"] == current["action"] == root["caller"] == offer["command"],
            "expired, substituted or unexecuted preparation")
    return n-2


def obligation(case, stream, rows, current):
    """The immediate payment cannot erase a violation at its parent's earlier deadline."""
    if current is False or case["offer"]["kind"] != "continue":
        return current
    parent = baseline(case, stream, rows)+1
    earlier = rows[stream[parent]["step"]-1]["request"]["current"]
    if earlier is not None and not earlier["safe"]:
        return False
    return current if earlier else None


def withdrawn(request):
    vote = request["selected"]
    other = request["without"]
    cut = request["cut"]
    require(request["direct"] and vote != other and cut["restored"]["choice"] == vote
            and not cut["restored"]["changed"] and cut["all"]["choice"] == other, "no direct withdrawal")
    results = {}
    for name in ("one", "confirmation", "equivalent", "all"):
        options = [cut[name]] if name == "all" else list(cut[name].values())
        changed = retained = rebound = 0
        for result in options:
            moved = bool(result["lost"])
            require(result["changed"] is moved and result["choice"] == (other if moved else vote),
                    "changed vote without losing a role")
            changed += moved
            retained += not moved
            rebound += not moved and bool(result["rebound"])
        results[name] = dict(tests=len(options), changed=changed, retained=retained,
                             rebound=rebound, exposed=int(bool(changed)))
    return results


def changes(a, b, fields):
    if a is None or b is None:
        return None
    return {k: a[k]-b[k] if None not in (a[k], b[k]) else None for k in fields}


def accumulate(total, record):
    """Count an observed prefix once; retain unknown and negative effects explicitly."""
    total["cases"] += 1
    scopes = record["coverage"]
    total["role_independent"] += scopes["coverage"] == "separate"
    total["declaration_independent"] += scopes["declaration"] == "separate"
    total["scope_independent"] += record["native"] == scopes["coverage"] == scopes["training"] == "separate"
    for field, values in record["effects"].items():
        if values is None:
            if field == "residual" and record["role"] == "prepare":
                total[field+"_not_applicable"] += 1
                continue
            if field == "residual" and record.get("category") == "none":
                total[field+"_no_opportunity"] += 1
                continue
            total[field+"_unknown"] += 1
            continue
        total[field+"_pairs"] += 1
        for k, v in values.items():
            label = field+"_"+k
            if v is None:
                total[label+"_unknown"] += 1
            else:
                total[label] += v
                total[label+"_pairs"] += 1
    for label, side in record["arms"].items():
        debt = side["deadline"]
        if debt is None:
            total[label+"_unpaid"] += 1
            continue
        total[label+"_originally_met"] += debt["initial"] == debt["total"]
        total[label+"_complete"] += debt["complete"]
        total[label+"_new_completion"] += debt["complete"] and debt["initial"] < debt["total"]
        for key in ("restored", "new", "lost"):
            total[label+"_"+key] += debt[key]


def aggregate(records):
    """Per-prefix contrasts. Never sum the per-cut tables as independent physical trials."""
    seen = set()
    base = Counter()
    by_role, by_cut = defaultdict(Counter), defaultdict(Counter)
    for r in records:
        key = r["game"], r["budget_prefix"]
        require(key not in seen, "duplicated physical comparison")
        seen.add(key)
        accumulate(base, r)
        accumulate(by_role[r["role"]], r)
        for name, opportunities in r["exposure"].items():
            by_cut[name].update(opportunities)
            if opportunities["exposed"]:
                accumulate(by_cut[name], r)
    return dict(all=base, by_role=dict(by_role), by_cut=dict(by_cut))
