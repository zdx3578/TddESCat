"""Independent probability checks on immutable, pre-action successor evidence."""
from fractions import Fraction
from math import gcd

from scripts.v21_scoped_claims import digest


def require(condition, message):
    if not condition:
        raise ValueError(message)


def ratio(x):
    if type(x) is int:
        return Fraction(x)
    require(isinstance(x, dict) and set(x) == {"num", "den"}
            and all(type(i) is int for i in x.values()) and x["den"] > 0
            and gcd(x["num"], x["den"]) == 1, "Noncanonical probability")
    return Fraction(x["num"], x["den"])


def weights(partition, records, groups):
    """Rows in the same confirmation group must have a single visible label."""
    origins, seen = {}, {}
    for i, row in enumerate(partition, 1):
        require(row["sources"], "Empty empirical outcome")
        for source in row["sources"]:
            ref = source["event"]
            event, _ = records(ref)
            group = groups.get(ref)
            require(group and event["before_ref"] == source["before"]
                    and seen.setdefault(ref, i) == i, "Unassigned or contradictory successor")
            first, label = origins.setdefault(group, (event["sequence"], i))
            require(label == i, "A single confirmation group voted for two outcomes")
            origins[group] = min(first, event["sequence"]), i
    samples = sorted((dict(group=g, sequence=n, outcome=i) for g, (n, i) in origins.items()),
                     key=lambda s: s["sequence"])
    require(len(samples) == len({s["sequence"] for s in samples}), "Duplicate independent group position")
    fit, check = [0]*len(partition), [0]*len(partition)
    for i, example in enumerate(samples):
        (fit if i < len(samples)//2 else check)[example["outcome"]-1] += 1
    return dict(samples=samples, fit=fit, check=check)


def evaluate(witness, hits, closed):
    """Recompute mass and threshold with exact arithmetic, including the equality case."""
    p = witness["preimage"]
    d, target, answer = p["distribution"], witness["query"], p["answer"]
    require(d["version"] == 1 and d["action"] and len(d["partition"]) == len(p["readings"])
            and target.get("threshold") == answer["threshold"], "Substituted probability query")
    fit, check = d["fit"], d["check"]
    require(len(fit) == len(check) == len(p["readings"]) and
            all(type(c) is int and c >= 0 for c in fit+check), "Invalid empirical counts")
    n = sum(fit)+sum(check)
    require(n and n == len(d["samples"]), "Lost independent observations")
    expected = [Fraction(x+y, n) for x, y in zip(fit, check, strict=True)]
    mass = answer["mass"]
    if not closed or mass is None:
        require(mass is None and p.get("weights") is None and answer["probability"] == "unknown_truth",
                "Open input granted probability")
        return False
    require([ratio(weight) for weight in p["weights"]] == expected
            and ratio(mass) == sum(expected[i-1] for i in hits), "Duplicated or changed probability weight")
    if witness["quantifier"] != "probability":
        require(answer["threshold"] is None and answer["probability"] == "unknown_truth",
                "Attached risk to an unweighted question")
        return False
    threshold = ratio(target["threshold"])
    require(0 < threshold <= 1 and target["risk"]["purpose"] == "empirical_preparation",
            "Invalid goal risk policy")
    passed = ratio(mass) >= threshold
    require(answer["probability"] == ("proven" if passed else "disproven"), "Altered threshold verdict")
    return (passed and bool(hits) and all(fit) and all(
        sum(a) and Fraction(sum(a[i-1] for i in hits), sum(a)) >= threshold for a in (fit, check)))


def check_distribution(probe, action, original, prior, event, receipt, visits, groups, reads,
                       *, refutations=None, history_version=None, goals=None):
    from scripts.v14_control_qualification import preparation_value
    from scripts.v14_public_validation import verified_receipt_partition
    from tests.bench.v14_computation_process import action_key, response_context
    from tests.bench.v14_policy_evidence import observable_successor, projected_public_history, refutes_projected_scope
    from tests.bench.v14_preimage_evidence import check_preimage

    goal, w = probe["goal"], probe["preimage"]
    p = w["preimage"]
    d = p["distribution"]
    history, cutoff, partition = d["history"], d["cutoff"], d["partition"]
    context, public = response_context(prior), observable_successor(prior)
    target = goal["preparation"]
    require((d["action"], d["context"], d["game"], d["level"], cutoff) ==
            (action, context, prior["game_id"], prior["levels_completed"], event["sequence"]) and
            action["id"] in public["actions"] and history == projected_public_history(
                event["before_ref"], len(history), receipt) and not p.get("successor_review"),
            "Wrong empirical successor scope")
    require(probe["operation"] == ("regress_public_goal" if w["control"] else "observe_goal_preimage"),
            "Goal risk changed its requested operation")
    if w["quantifier"] == "probability":
        parent = {k: v for k, v in target.items() if k not in ("threshold", "quantifier", "risk")}

        def identity(condition):
            return digest([goal["level"], goal["source_level"], public["actions"], goal["goal_action"],
                           condition, sorted(goal["reads"])])

        base = identity(parent)
        require(target["risk"] == dict(version=1, purpose="empirical_preparation", parent=base)
                and goal["definition"] == identity(target) and goal["level"] == goal["source_level"] == d["level"]
                and (goals is None or goals.get(base) == dict(goal, preparation=parent, definition=base)),
                "Unbound risk reader")
    elif goals is not None:
        require(goals.get(goal["definition"]) == goal, "Unbound probability support")
    verified_receipt_partition(partition, public, history, action_key(action), d["game"], context, cutoff,
                               event, receipt, visits)
    for field, expected in weights(partition, receipt, groups).items():
        require(digest(d[field]) == digest(expected), "Misallocated empirical samples")
    sent = {r["event"] for g in partition for r in g["sources"]}
    required = sent | {r["before"] for g in partition for r in g["sources"]}
    require(required <= set(p["reads"]) <= set(w["reads"]) <= set(reads)
            and set(p["reads"]) == set(p["answer"]["reads"]), "Missing public distribution dependencies")
    require(len(p["contracts"]) == len(original), "Unaccounted qualified projection")
    for source, row in zip(original, p["contracts"], strict=True):
        require((source["rule"], source["mechanism"], source["expected"]) ==
                (row["rule"], row["version"], row["outputs"]) and row["action"] == action and row["gate"] == "proven",
                "Changed projection in a goal distribution")
    aliases, representatives = d["aliases"], {}
    scope = dict(public, action=action, game=d["game"], level=d["level"], history=history,
                 history_version=history_version)
    require({b["slot"] for b in aliases} == set(range(1, len(original)+1)), "Missing a projection proof")
    assignments, supports = set(), {}
    for b in aliases:
        i = b["outcome"]
        require(type(i) is int and 1 <= i <= len(partition) and type(b["slot"]) is int
                and b["support"] in sent, "Invented successor assignment")
        slot = b["slot"]
        require((slot, i) not in assignments and supports.setdefault(slot, b["support"]) == b["support"],
                "Repeated or incompatible branch support")
        assignments.add((slot, i))
        branch = partition[i-1]
        witness = dict(source=b["support"], sources=branch["sources"], history=history, cutoff=cutoff, context=context,
                       game=d["game"], level=d["level"], action=action, before=public["frame"], after=branch["frame"],
                       actions=public["actions"], next_actions=branch["actions"], partition=partition)
        require(b["version"] == digest([b["id"], witness]), "Changed successor identity")
        binding = original[b["slot"]-1]
        successor = {k: branch[k] for k in ("frame", "shape", "actions")}
        require(not any(refutes_projected_scope(r, scope, binding["rule"], binding["mechanism"], successor)
                        for r in (refutations or {}).values()), "Refuted branch entered a probability")
        representatives.setdefault(i, b["version"])
    for slot, support in supports.items():
        require(any((slot, i) in assignments and any(s["event"] == support for s in g["sources"])
                    for i, g in enumerate(partition, 1)), "Projection cannot explain its own support")
    require(set(representatives) == set(range(1, len(partition)+1)) and
            p["projections"] == [representatives[i+1] for i in range(len(partition))],
            "Lost or swapped visible outcomes")
    expected = []
    for g in partition:
        _, response = receipt(g["sources"][0]["event"])
        expected.append(preparation_value(target, response, action))
    require(expected == p["readings"], "Changed original branch membership")
    check_preimage(w, goal, action, {})
    require(w["projection"] == p["projections"][min(p["answer"]["hits"])-1],
            "Unwitnessed probability target")


def check_offers(session, decision, prediction, event, prior, receipt, visits, groups, refutations, history_version):
    version = session.get("goal_probability_version", 0)
    require(type(version) is int and version in (0, 1) and decision.get("goal_probability_version", 0) == version,
            "Changed goal probability protocol")
    arbitration = decision.get("task_arbitration") or {}
    seen = {}
    goals = None
    payments = [*arbitration.get("candidates", ()), arbitration.get("choice") or {},
                *decision.get("question_contracts", ())]
    for offer in payments:
        probe = offer.get("preparation_probe")
        if not probe:
            continue
        w = probe["preimage"]
        p = w["preimage"]
        if not p.get("distribution"):
            if version:
                require(p.get("weights") is None and p["answer"]["mass"] is None and not (
                    w["quantifier"] == "probability" and w["control"]), "Missing probability sources")
            continue
        key = offer["question"]
        require(version == 1 and offer["source"] == "public_goal", "Unversioned goal risk")
        if key in seen:
            require(seen[key] == digest([offer["action"], probe]), "Changed frozen distribution")
            continue
        seen[key] = digest([offer["action"], probe])
        if goals is None:
            from scripts.v14_control_qualification import checked_public_goal_sources
            goals = checked_public_goal_sources(decision, event, prior, receipt)
        if w["quantifier"] == "probability":
            risk = w["query"]["risk"]
            require(any(a.get("risk_reader") == probe["goal"]["definition"] and a["definition"] == risk["parent"]
                        and a["action"] == offer["action"] and a["operation"] == probe["operation"]
                        and set(w["reads"]) <= set(a["reads"]) for a in decision["goal_producers"]["alternatives"]),
                    "Lost parent of probability alternative")
        original, = [c["projected_sources"] for c in decision["candidates"] if c["action"] == offer["action"]]
        check_distribution(probe, offer["action"], original, prior, event, receipt, visits, groups,
                           prediction["event_reads"], refutations=refutations, history_version=history_version,
                           goals=goals)
    return len(seen)
