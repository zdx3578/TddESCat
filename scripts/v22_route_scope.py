"""Separate current read ports, continuous preparation duties and final holds.

Input ports alone give no permission to reward or veto a command. Repeated
origins of one obligation do not increase its weight.
"""
from collections import Counter

import numpy as np

from scripts.v22_generated_comparisons import conjunction
from scripts.v22_operational import require


def bound(decision, plan, before):
    """Recover actual duties from pre-action records alone, before either result is read."""
    prior = np.asarray(before)
    issue = decision["generated_route"]
    offer = issue["offer"]
    require(issue["before"] == plan["before"] and issue["selected"] == plan["selected"]
            and offer["command"] == plan[plan["generated_arm"]] and offer["kind"] == plan["kind"],
            "different intervention or prefix")
    members = {(x, y) for x, y, *_ in plan["goals"]}
    require(members and len(members) == len(plan["goals"]), "incomplete member group")

    def cell(x, y):
        require(0 <= x < prior.shape[1] and 0 <= y < prior.shape[0], "out-of-scope position")
        return int(prior[y, x])

    require(all(old == cell(x, y) for x, y, old, *_ in plan["goals"]), "different member colours")
    reads, throughout = set(), set()
    if plan["kind"] == "prepare":
        # Only already satisfied prerequisites need protection during preparation.
        # Missing prerequisites are the preparation outputs.
        throughout.update(map(tuple, offer["plan"]["holds"]))
        index = 3 if plan["generated_arm"] == "selected" else 4
        expected = {(g[0], g[1], g[index]) for g in plan["goals"]}
        require(set(map(tuple, offer["plan"]["wanted"])) == expected
                and all(cell(x, y) != goal for x, y, goal in expected), "different subgoal")
    else:
        reads.update((x, y, v) for x, y, v in offer["effect"]["guards"] if (x, y) not in members)
    require(set(map(tuple, plan["holds"])) == reads | throughout
            and len(plan["holds"]) == len(reads | throughout)
            and all(cell(x, y) == v for x, y, v in reads | throughout), "changed guard classification")

    # Existing program and quotient identities constrain the terminal image.
    # Do not discard a conflicting identity simply because the new goal overlaps it.
    ticket = decision.get("adjacent_effect") or {}
    forecast = ticket.get("forecast") or {}
    groups = {"program": set(), "quotient": set(), "operational": set()}
    for x, y in (forecast.get("quotient") or {}).get("held", []):
        groups["quotient"].add((x, y, cell(x, y)))
    programs = (ticket.get("generation") or {}).get("programs") or {}
    for record in programs.get("bindings", []):
        if record["status"] != "issued":
            continue
        for phase, x, y, old, new in record.get("held", []):
            require(phase == 0 and cell(x, y) == old == new, "not an issued endpoint identity")
            groups["program"].add((x, y, old))
    for claim in (ticket.get("operational") or {}).get("claims", []):
        for x, y, old, new in claim["targets"]:
            if old == new:
                require(cell(x, y) == old, "stale operational identity")
                groups["operational"].add((x, y, old))
    endpoint = set().union(*groups.values())

    def ordered(rows):
        return list(map(list, sorted(rows)))

    return dict(reads=ordered(reads), throughout=ordered(throughout), endpoint=ordered(endpoint),
                origins={k: ordered(v) for k, v in groups.items()},
                active_preparation=bool(plan["kind"] == "prepare" and issue.get("served")))


def measure(scope, plan, before, frames, arm):
    require(len(frames) and arm in ("selected", "alternative"), "empty guarded branch")
    start = np.asarray(before)
    require(all(np.shape(frame) == start.shape for frame in frames), "unmatched observation")
    goal = {(x, y): values[0 if plan["generated_arm"] == "selected" else 1]
            for x, y, _, *values in plan["goals"]}
    target = set(goal)
    final = np.asarray(frames[-1])
    prediction = {(x, y): v for x, y, v in plan["predicted"][arm]}

    def changes(frame):
        return {(int(x), int(y)) for y, x in zip(*np.where(np.asarray(frame) != start), strict=True)}

    touched = set()
    for frame in frames:
        touched.update(changes(frame))
    changed = changes(final)

    def profile(sites):
        actual = changed & sites
        predicted = prediction.keys() & sites
        wrong = {(x, y) for x, y in actual & predicted if final[y, x] != prediction[x, y]}
        return dict(changed=len(actual), touched=len(touched & sites), restored=len((touched-changed) & sites),
                    predicted_write=len(predicted), exact_write=len((actual & predicted)-wrong),
                    wrong_colour=len(wrong), unpredicted_write=len(actual-predicted), absent_write=len(predicted-actual))

    def preserved(positions, observations):
        violated = [[t, x, y, old, int(frame[y][x])] for t, frame in observations
                    for x, y, old in positions if frame[y][x] != old]
        return dict(checked=len(positions)*len(observations), violations=violated,
                    preserved=not violated if positions else None)

    guard = {(x, y) for x, y, v in scope["reads"]}
    through = preserved(scope["throughout"], list(enumerate(frames, 1)))
    end = preserved(scope["endpoint"], [(len(frames), final)])
    matches = [int(final[y, x]) == v for (x, y), v in goal.items()]
    external = profile((touched | set(prediction))-target)
    require(external["changed"] == external["exact_write"] + external["wrong_colour"]
            + external["unpredicted_write"], "incomplete observed effects")
    return dict(goal=all(matches), member_results=matches, reads=profile(guard),
                read_effects=[dict(x=x, y=y, before=v, expected=prediction.get((x, y), v), after=int(final[y, x]),
                                   changed_at=[t for t, f in enumerate(frames, 1) if f[y][x] != v])
                              for x, y, v in scope["reads"]],
                throughout=through, endpoint=end, external=external)


def inverse(plan, scope, arms):
    """Evaluate the same frozen obligations on both branches, even on rejected proposals."""
    if plan["mode"] == "replicated" or not all(arms.values()):
        return None
    branches = [arms[label] for label in ("selected", "alternative")]
    required = [([r["member_results"][i] for r in branches], dict(role="goal", x=g[0], y=g[1]))
                for i, g in enumerate(plan["goals"])]
    result = dict(target=conjunction(required))
    both = required.copy()
    for role in ("throughout", "endpoint"):
        obligations = []
        damaged = [{(x, y, v) for t, x, y, v, actual in r[role]["violations"]} for r in branches]
        for x, y, v in scope[role]:
            obligations.append(([(x, y, v) not in failures for failures in damaged],
                                dict(role=role, x=x, y=y, value=v)))
        result[role] = conjunction(required+obligations) if obligations else None
        both.extend(obligations)
    result["combined"] = conjunction(both) if len(both) != len(required) else None
    return result


def totals(rows):
    counts = Counter(pairs=len(rows), assigned_throughout_visits=0, assigned_throughout_violations=0,
                     assigned_throughout_unknown=0)
    for r in rows:
        exact = r["inverse"]
        if exact and exact["combined"]:
            counts["obligation_pairs"] += 1
            counts["joint_attainable"] += bool(exact["combined"]["preimage"])
            counts["joint_conflict"] += bool(exact["combined"]["conflict"])
            counts["unreachable_conditions"] += exact["combined"]["unreachable"]
        for key in ("reads", "throughout", "endpoint"):
            counts[key+"_positions"] += len(r["scope"][key])
        if r["scope"]["active_preparation"] and r["scope"]["throughout"]:
            actual = r["arms"]["selected"]
            if actual is None:
                counts["assigned_throughout_unknown"] += 1
            else:
                counts["assigned_throughout_visits"] += actual["throughout"]["checked"]
                counts["assigned_throughout_violations"] += len(actual["throughout"]["violations"])
        for label, arm in r["arms"].items():
            if arm is None:
                counts[label+"_unknown"] += 1
                continue
            counts[label+"_checked"] += 1
            counts[label+"_goal"] += arm["goal"]
            for field in ("reads", "external"):
                for k, v in arm[field].items():
                    counts[label+"_"+field+"_"+k] += v
            for role in ("throughout", "endpoint"):
                counts[label+"_"+role+"_visits"] += arm[role]["checked"]
                counts[label+"_"+role+"_violations"] += len(arm[role]["violations"])
    return dict(counts)
