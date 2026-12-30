"""Separate experiment ranking, receipt information and paid follow-up choices."""
from collections import Counter
from fractions import Fraction
from itertools import product
import math

from scripts.v21_common_actions import binding
from scripts.v21_goal_probability import ratio, weights
from scripts.v21_information_routes import original_positions, preference, relation
from scripts.v22_health import identity, require
from tests.bench.v14_computation_process import checked_circuit_weight_read, close, digest, frame_identity, raw_class


def disagreements(branches, observed, probabilities=None):
    """Pairs with different next commands only. A novel reply refutes the census, it cannot resolve it."""
    models = {}
    for row in branches:
        successor = row["successor"]
        label = identity({k: successor[k] for k in ("shape", "frame", "actions", "level")})
        follow = tuple(binding(successor["next_action"]))
        key = row["rule"], row["mechanism"]
        require(follow[0] in successor["actions"] and models.setdefault(key, (label, follow)) == (label, follow),
                "conflicting continuations for one explanation")

    def differing(actions):
        counts = Counter(actions)
        n = sum(counts.values())
        return (n*n - sum(x*x for x in counts.values())) // 2

    by_label = {}
    for key, (label, follow) in sorted(models.items()):
        by_label.setdefault(label, []).append(follow)
    pairs = differing(a for _, a in models.values())
    remaining = {label: differing(follows) for label, follows in by_label.items()}
    actual = identity(observed) if observed else None
    expected = None
    if probabilities is not None:
        require(probabilities.keys() == remaining.keys() and all(p >= 0 for p in probabilities.values())
                and sum(probabilities.values()) == 1, "swapped decision-value domain")
        value = sum((pairs-remaining[k])*p for k, p in probabilities.items())
        expected = [value.numerator, value.denominator]
    return dict(models=[[list(k), v[0], list(v[1])] for k, v in sorted(models.items())],
                before=pairs, after=remaining.get(actual), actual=actual, expected=expected)


def branch_reads(event, decision, check, data, groups, events, continuous):
    """Only use a weight table from this command, question and set of observable successors."""
    tickets = {x["question"]: x["control_use"] for x in decision.get("question_contracts", ()) if "control_use" in x}
    paid = {x["question"]: x for x in check.get("control_qualifications", ())}
    for q, use in tickets.items():
        definition = use["definition"]
        branches = ((definition.get("target") or {}).get("successor") or {}).get("branches")
        if not branches or definition["owner"] != "public_goal":
            continue
        require(use["before_ref"] == event["before_ref"] and definition["action"] == event["action"]
                and q in paid and paid[q]["scope"] == use["scope"] and paid[q]["event"] == event["event_id"],
                "unrelated continuation ticket")
        probabilities = None
        for offer in decision["task_arbitration"]["candidates"]:
            probe = offer.get("preparation_probe")
            if offer["question"] != q or not probe:
                continue
            p = probe["preimage"]["preimage"]
            if not p.get("weights"):
                continue
            distribution = p["distribution"]
            require(offer["action"] == distribution["action"] == event["action"] and probabilities is None,
                    "foreign decision distribution")
            table = distribution["partition"]
            samples = weights(table, lambda k: (events[k], None), groups)
            require(all(samples[k] == distribution[k] for k in samples)
                    and all(s["sequence"] < event["sequence"] for s in samples["samples"]), "future decision sample")
            probabilities = {}
            for row, mass, a, b in zip(table, p["weights"], samples["fit"], samples["check"], strict=True):
                key = identity(dict(frame=row["frame"], shape=row["shape"], actions=row["actions"],
                                    level=distribution["level"]))
                require(key not in probabilities and ratio(mass) == Fraction(a+b, len(samples["samples"])),
                        "changed branch probability")
                probabilities[key] = ratio(mass)
        observed = None
        if continuous:
            shape, frame = frame_identity(data["frame"][-1])
            observed = dict(frame=frame, shape=shape, level=data["levels_completed"], actions=sorted(data["available_actions"]))
        row = disagreements(branches, observed, probabilities)
        yield dict(question=q, scope=use["scope"], dispatch=paid[q]["participation"] == "dispatch", **row)


def route_replay(arb, event, menu):
    """Rebind each physical rank to its actual offers. Hold history constant for the information deletion."""
    candidates = arb.get("candidates", ())
    direct = [i for i, p in enumerate(candidates, 1) if p["source"] == "circuit"]
    slots = [i for i, p in enumerate(candidates, 1) if relation(p)]
    route = arb.get("circuit_routes")
    require(bool(direct or slots) == bool(route), "missing or unearned information ranking")
    if not route:
        return None
    require(route["version"] == 1 and route["direct_slots"] == direct and route["relation_slots"] == slots,
            "changed information offer domain")
    order = route["order"]
    origin = original_positions(candidates, order, slots)
    base = route["outcomes"][0]["result"]["trace"]
    require(base["choice"] == dict(question=arb["choice"]["question"], action=event["action"])
            and arb["choice"]["action"] == event["action"] and base["eligible"] == sorted(arb["ranking_ready"]),
            "information winner was not issued")
    ids = {}
    cases = {}
    for flags, case in zip(product((True, False), repeat=3), route["cases"], strict=True):
        use, score, history = flags
        first = preference(order, score, history)
        positions = sorted(origin, key=lambda i: candidates[i-1]["action"] != first)
        key = bool(use and direct), tuple(positions)
        i = ids.setdefault(key, len(ids)+1)
        require(type(case["id"]) is int and case["id"] == i, "changed order identity")
        result = route["outcomes"][i-1]
        trace = result["result"]["trace"]
        choice = trace["choice"]
        answers = [p for p in candidates if p["ready"] and (use or p["source"] != "circuit")]
        require(set(trace["eligible"]) <= {p["question"] for p in answers}
                and choice["question"] in trace["eligible"] and choice["action"]["id"] in menu
                and any(p["question"] == choice["question"] and p["action"] == choice["action"] for p in answers)
                and result["positions"] == positions, "foreign choice in information comparison")
        changed = dict(changed_candidates=trace["eligible"] != base["eligible"],
                       changed_question=choice["question"] != base["choice"]["question"],
                       changed_command=choice["action"] != event["action"])
        expected = dict(direct=use, indirect=score, history=history, preferred=first, id=i, **changed)
        require(identity(case) == identity(expected), "inconsistent information deletion")
        cases[flags] = trace
    require(len(route["outcomes"]) == len(ids), "duplicate information computation")
    contrasts = [c for c in (arb.get("source_replay") or {}).get("contrasts", ()) if c["source"] == "circuit"]
    if contrasts:
        require(len(contrasts) == 1 and contrasts[0]["removed"] == direct
                and contrasts[0]["replay"] == cases[False, True, True], "independent direct removal differs")
    costs = [x["cost"] for x in route["outcomes"][1:]]
    require(route["outcomes"][0]["cost"] is None and all(all(type(c[k]) is int and c[k] >= 0
            for k in ("allocated", "elapsed_ns")) for c in costs), "missing variant costs")
    control = cases[False, False, True]
    active = [candidates[i-1] for i in direct if candidates[i-1]["ready"]]
    return dict(scored=bool((order or {}).get("scored")), direct=len(direct), ready=len(active),
                rank_reads=sum(p["question"] in base["eligible"] for p in active),
                selected=arb["choice"]["source"] == "circuit", question=base["choice"]["question"],
                without=control["choice"]["question"], alternative=binding(control["choice"]["action"]),
                eligible=identity(base["eligible"]), eligible_without=identity(control["eligible"]),
                before=event["before_ref"], domain=identity([[p["question"], p["action"], p["ready"]]
                                                             for p in candidates]),
                variants=len(costs), elapsed_ns=sum(c["elapsed_ns"] for c in costs),
                allocated=sum(c["allocated"] for c in costs))


def posterior_domains(designs, offers, arb, model_read):
    """Each direct comparison has its own denominator. Only an indirect sort needs a common one."""
    by_domain, reports, commands = {}, {}, set()
    common = None
    for d, offer in zip(designs,offers,strict=True):
        key = identity(d["action"])
        source = d["model_ref"]
        if source not in reports:
            reports[source] = model_read(source)
        report = reports[source]
        job, members = report["job"], report["members"]
        basis = (source, d["schema_digest"], d["scope"], d["question_scope"])
        common = common or basis
        require(basis == common and job["schema_digest"] == d["schema_digest"] and key not in commands
                and d["information_route_version"] == 1 and not d["unresolved"]
                and d["metric"] == "structure_and_parameter_information"
                and d["qualification"] == "model_domain_estimate" and d["covered_members"]
                and len(set(d["weight_events"])) == len(d["weight_events"]),
                "mixed model sources or repeated information design")
        commands.add(key)
        ids = set()
        supported = []
        for mid, weight, status in d["weights"]:
            require(mid in members and mid not in ids, "unbound or repeated weighted model")
            ids.add(mid)
            if status == "supported":
                require(type(weight) in (int,float) and math.isfinite(weight) and weight <= 0, "invalid log weight")
                supported.append((mid,math.exp(weight)))
            else:
                require(status == "excluded" and weight is None, "invalid excluded model")
        require(len(supported) == len(d["covered_members"]) and all(
            member["id"] == mid and member["posterior_ref"] == members[mid]["posterior"]
            and close(weight,member["weight"]) for (mid,weight),member in zip(supported,d["covered_members"],strict=True)),
            "different supported posterior members")
        axes = dict(scope=d["scope"],metric=d["metric"],targets=job["targets"],covered_members=d["covered_members"],
                    weight_version=d["weight_version"],model_ref=source)
        domain = digest(axes)
        require(domain == d["comparison_domain"] and offer["comparison_domain"] == dict(unit="nats",target=domain)
                and offer["comparison_scope"] == digest(dict(unit="nats",target=domain)),
                "changed posterior comparison domain")
        bucket = by_domain.setdefault(domain,dict(model=source,version=d["weight_version"],domain=domain,
                                                designs=0,ready=0,rank_reads=0))
        bucket["designs"] += 1
        if offer["ready"]:
            bucket["ready"] += 1
            bucket["rank_reads"] += int(offer["question"] in arb["ranking_ready"])
    return list(by_domain.values())


def information(event, decision, check, prior, data, groups, events, continuous, *, model_read):
    arb = decision.get("task_arbitration") or {}
    route = route_replay(arb, event, prior["available_actions"])
    designs = decision.get("information_designs", [])
    offers = [p for p in arb.get("candidates", ()) if p["source"] == "circuit"
              and p["reason"] == "test_circuit_structure"]
    require(len(designs) == len(offers), "missing circuit producer or information consumer")
    chosen = None
    for d, p in zip(designs, offers, strict=True):
        require(d["before_ref"] == event["before_ref"] and d["action"] == p["action"]
                and p["action"]["id"] in prior["available_actions"]
                and d["unit"] == p["unit"] == "nats" and p["subject"] == d["question_scope"]
                and d["comparison_domain"] == p["comparison_domain"]["target"]
                and math.isfinite(d["value"]) and d["value"] == p["information"] >= 0
                and d["weight_version"] == digest(dict(generation=d["scope"], weights=d["weights"],
                                                        prior_events=d["weight_events"]))
                and all(e in groups and events[e]["sequence"] < event["sequence"] for e in d["weight_events"]),
                "detached posterior input or exchanged domain")
        if p["action"] == event["action"]:
            require(chosen is None, "ambiguous paid design")
            chosen = d
    if designs:
        versions = posterior_domains(designs, offers, arb, model_read)
        require(len(versions) == 1 or not route["scored"], "mixed indirect model domains")
        route.update(designs=len(designs), versions=versions,
                     scores=identity([[binding(d["action"]), d["value"]] for d in designs]))
        if chosen:
            route.update(model=chosen["model_ref"], version=chosen["weight_version"])
    if chosen:
        forecast = decision.get("circuit_prediction")
        feedback = check.get("circuit_prediction_feedback")
        require(forecast and all(forecast[k] == chosen[k] for k in ("action", "before_ref", "model_ref",
                "schema_digest", "comparison_domain", "question_scope", "weight_version", "value")),
                "changed paid information forecast")
        route.update(forecast=forecast["digest"], nats=chosen["value"])
        if feedback:
            require(feedback["prediction"] == forecast["digest"] and feedback["before"] == event["before_ref"]
                    and feedback["event"] == event["event_id"] and feedback["command"] == event["command_ref"]
                    and feedback["weight_version"] == chosen["weight_version"], "foreign information receipt")
            actual = raw_class({event["event_id"]: (event, data), event["before_ref"]: (None, prior)}, event["event_id"])
            positions = [i for i, t in enumerate(forecast["targets"]) if t["id"] == "public-action-response"]
            if positions:
                require(len(positions) == 1 and feedback["actual"][positions[0]] == actual, "altered public outcome")
                route["observed"] = actual
            updated = checked_circuit_weight_read(forecast, feedback, check.get("circuit_weight_gain"))
            if updated:
                route.update(revised=updated["after_version"], consumer=updated["consumer"])
    branches = list(branch_reads(event, decision, check, data, groups, events, continuous))
    return dict(routing=route, branches=branches)
