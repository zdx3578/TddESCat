"""Replay method selection from past, paid responses with the same command id.

The reference remains available. Each other policy uses that reference when
its own forecast is absent, so absence can never become an independent win.
"""
from fractions import Fraction
from itertools import combinations

from scripts.v20_target_audit import require
from scripts.v21_cover_modifiers import verify_cost

# Profile columns 1 and 2 come from the execution's actual answer ports.
# The last five are observed properties of the executing program.
POLICIES = ("reference", "conditioned", "arguments", "history", "point")


def reference_method(frozen):
    if not frozen["projection"]:
        return "history"
    return "projection" if frozen["projection"]["internal"] else "window"


def forecasts(frozen):
    plan = frozen["projection"]
    ports = frozen["ports"]
    base = frozen["history"] if plan is None else plan["internal"] or plan["history"]
    if not base:
        return None
    point = (dict(observations=1, changes=int(any(ports["emitted"]))) if ports["status"] == "forecast" else None)
    return dict(reference=base, conditioned=frozen["conditioned"], arguments=plan and plan["external"],
                history=frozen["history"], point=point)


def values(rates):
    return [Fraction(r["changes"], r["observations"])
            for r in (rates[name] or rates["reference"] for name in POLICIES)]


def profile(rates, ports):
    rates0 = values(rates)
    return [tuple(rates[name] is not None for name in POLICIES), tuple(x == y for x, y in combinations(rates0, 2)),
            ports["emitted"], ports["kinds"], ports["modes"], ports["lengths"], ports["status"]]


def joint_keys(profiles, choices):
    """Independently enumerate minimal row obstructions (at most five rows).
    A usable key must separate each such set in at least one column.
    """
    keys, cores = [frozenset()], []
    for size in range(2, len(choices)+1):
        for block in combinations(range(len(choices)), size):
            if any(core.issubset(block) for core in cores) or set.intersection(*(choices[i] for i in block)):
                continue
            cores.append(frozenset(block))
            split = [k for k in range(len(profiles[0]))
                     if any(profiles[i][k] != profiles[block[0]][k] for i in block)]
            if not split:
                return []
            expanded = set()
            for key in keys:
                if key.isdisjoint(split):
                    expanded.update(key | {k} for k in split)
                else:
                    expanded.add(key)
            keys = [s for s in expanded if not any(t < s for t in expanded)]
    return sorted([i+1 for i in sorted(key)] for key in keys)


def outcomes(rates, changed):
    answers = values(rates)
    losses = [(v-int(changed))**2 for v in answers]
    return [i+1 for i, value in enumerate(losses) if value == min(losses)]


def regulate(past, frozen):
    rates = forecasts(frozen)
    if rates is None:
        return None
    present = values(rates)
    if len(set(present)) < 2:
        return None
    context = profile(rates, frozen["ports"])
    reference = reference_method(frozen)
    evidence = [r for r in past[-5:] if r["command"][0] == frozen["command"][0] and r.get("regulation")
                and r["regulation"]["reference"] == reference]
    profiles = [profile(r["regulation"]["rates"], r["ports"]) for r in evidence]
    decisions = [set(r["regulation_result"]["winners"]) for r in evidence]
    keys = joint_keys(profiles, decisions) if decisions else []
    votes, readings = set(range(1, len(POLICIES)+1)), []
    reason = "no_trial" if not evidence else "conflict"
    chosen = 1
    for key in keys:
        match = [i+1 for i, fields in enumerate(profiles) if all(fields[k-1] == context[k-1] for k in key)]
        acceptable = set.intersection(*(decisions[i-1] for i in match)) if match else set()
        # A successful fallback without a differing forecast is not a vote to switch.
        independent = {1}
        for i in match:
            answers = values(evidence[i-1]["regulation"]["rates"])
            independent.update(j+1 for j, a in enumerate(answers) if a != answers[0])
        votes.intersection_update(acceptable & independent)
        readings.append(dict(key=key, matches=match, eligible=sorted(acceptable & independent)))
    if keys:
        eligible = sorted(i for i in votes if rates[POLICIES[i-1]] is not None)
        if not eligible:
            reason = "no_consensus"
        elif 1 in eligible:
            reason = "retained"
        elif len({present[i-1] for i in eligible}) > 1:
            reason = "ambiguous"
        else:
            chosen = eligible[0]
            reason = "equivalent" if present[chosen-1] == present[0] else "revised"
    return dict(version=1, reference=reference, events=[r["event"] for r in evidence], rates=rates, readings=readings,
                policy=POLICIES[chosen-1], reason=reason)


def settlement(plan, changed, loss):
    if not plan or changed is None:
        return None
    rates = plan["rates"]
    return dict(winners=outcomes(rates, changed), reference=loss(rates["reference"], changed),
                selected=loss(rates[plan["policy"]], changed))


def verify_regulation(rows, frozen, reported):
    result = regulate(rows, frozen)
    if result:
        require(type(reported) is dict and not verify_cost(reported["price"]), "Lost method selection cost")
        result["price"] = reported["price"]
    return result


def method_scores(rows):
    trials = paired = revised = improved = worse = conflicts = allocations = elapsed = 0
    old = new = Fraction(0)
    for row in rows:
        plan = row.get("regulation")
        if not plan:
            continue
        trials += 1
        conflicts += int(plan["reason"] == "conflict" or any(r["key"] for r in plan["readings"]))
        allocations += plan["price"]["allocated"]
        elapsed += plan["price"]["elapsed_ns"]
        if not (result := row["regulation_result"]):
            continue
        paired += 1
        a, b = [Fraction(s["numerator"], s["denominator"]) for s in (result["reference"], result["selected"])]
        old += a
        new += b
        revised += plan["reason"] == "revised"
        improved += b < a
        worse += a < b
    return dict(trials=trials, paired=paired, revised=revised, improved=improved, worse=worse, conflicts=conflicts,
                reference_brier=float(old/paired) if paired else None, selected_brier=float(new/paired) if paired else None,
                allocated=allocations, elapsed_ns=elapsed)
