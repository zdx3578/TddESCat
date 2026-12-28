"""Score only prospectively frozen circuit mixtures on their own public outcomes."""
import json
import math

from scripts.v14_public_prefix import expand_public_decision, public_blob
from scripts.v22_health import identity, require
from tests.bench.v14_computation_process import (
    checked_circuit_weight_read, checked_public_output_scope, digest, frozen_claims, raw_class, wire,
)


def close(left, right):
    return type(left) in (int, float) and math.isclose(left, right, rel_tol=1e-8, abs_tol=1e-10)


def distribution(values, size):
    require(isinstance(values, list) and len(values) == size
            and all(type(v) in (int, float) and math.isfinite(v) and 0 <= v <= 1 for v in values)
            and close(math.fsum(values), 1.), "52 invalid probability mass")
    return values


def score(targets, observed, law, baseline):
    """Joint Brier score with the last target varying fastest. No retroactive 'other' bin."""
    require(targets and len(targets) == len(observed)
            and len({t["id"] for t in targets}) == len(targets), "52 target identity")
    index, size = 0, 1
    absent = None
    for target, value in zip(targets, observed, strict=True):
        keys = [identity(item) for item in target["domain"]]
        require(keys and len(set(keys)) == len(keys), "52 duplicate category")
        size *= len(keys)
        if value is None or identity(value) not in keys:
            absent = "unread" if value is None else "outside_domain"
        else:
            index = index * len(keys) + keys.index(identity(value))
    if baseline is not None:
        distribution(baseline, size)
    if law is not None:
        distribution(law, size)
    if absent or law is None:
        return dict(reason=absent or "unresolved_members", index=None, brier=None, baseline_brier=None,
                    gain=None, hit=None, confidence=None, overconfident=None)

    def loss(row):
        return math.fsum((v - int(i == index))**2 for i, v in enumerate(row))

    value = loss(law)
    other = loss(baseline) if baseline is not None else None
    hit = index == law.index(max(law))
    return dict(index=index, brier=value, baseline_brier=other,
                gain=None if other is None else other-value, hit=hit, confidence=max(law),
                overconfident=not hit and max(law) > 0.5,
                reason="scored" if other is not None else "missing_same_domain_baseline")


def mixture(ticket):
    members = ticket["members"]
    active = [m for m in members if m["weight_status"] != "excluded"]
    require(len(members) == len({m["id"] for m in members})
            and all(m["weight"] == 0. and m["log_weight"] is None for m in members
                    if m["weight_status"] == "excluded"), "52 invalid member roster")
    unknown = set()
    laws = []
    size = math.prod(len(t["domain"]) for t in ticket["targets"])
    for m in active:
        f = m["forecast"]
        if m["weight_status"] != "supported":
            require(m["weight"] is None and m["weight_status"] in ("conditioning_unknown", "numeric_unknown"),
                    "52 uncertain weight")
        else:
            require(type(m["log_weight"]) in (int, float) and m["log_weight"] <= 0
                    and close(m["weight"], math.exp(m["log_weight"])) and m["weight"] > 0, "52 log weight")
        if m["weight_status"] != "supported" or f["status"] != "supported":
            unknown.add(m["id"])
            continue
        require(m["parameter_status"] == "qualified" and m["posterior_ref"], "52 unqualified posterior")
        values = distribution(f["probabilities"], size)
        for value, log, support in zip(values, f["log_probabilities"], f["structural_support"], strict=True):
            require((support is False and value == 0 and log is None)
                    or (support is True and type(log) in (int, float) and math.isfinite(log)
                        and log <= 0 and close(value, math.exp(log))), "52 structural support")
        laws.append((m, values))
    if active and all(m["weight_status"] == "supported" for m in active):
        distribution([m["weight"] for m in active], len(active))
    require(sorted(unknown) == sorted(u["id"] for u in ticket["unresolved"])
            and ticket["covered_members"] == [dict(id=m["id"], posterior_ref=m["posterior_ref"],
                                                   weight=m["weight"]) for m, _ in laws],
            "52 omitted or renormalized unresolved member")
    if unknown or not laws:
        return None
    return [math.fsum(m["weight"]*p[i] for m, p in laws) for i in range(size)]


def actual_outputs(public, event, prior, data, decision, check, targets):
    cls = raw_class({event["event_id"]: (event, data), event["before_ref"]: (None, prior)}, event["event_id"])
    post = {}
    if any(t["kind"] != "response" for t in targets):
        allowed = {(c["definition"], c["channel"]) for c in frozen_claims(expand_public_decision(public, decision))}
        for item in check.get("effect_query_checks", ()):
            key = item["channel"]
            if item["event"] == event["event_id"] and (item["definition"], key) in allowed and item["actual"] is not None:
                value = wire(item["actual"]).decode()
                post[key] = value if post.get(key, value) == value else None
    return [cls if t["kind"] == "response" else post.get(t["id"]) for t in targets]


def route(decision):
    """An unchosen information proposal and a changed command have separate evidence."""
    arb = decision["task_arbitration"]
    offers = [o for o in arb.get("candidates", ()) if o["source"] == "circuit" and not o.get("output_distinction")]
    paid = [o for o in offers if o["action"] == decision["action"] and o["question"] in arb["served"]]
    trial = decision.get("circuit_experiment")
    require(bool(paid) == bool(trial), "52 missing circuit proposal or payment")
    if not trial:
        return dict(offers=len(offers), readers=[], changed=None, alternate=None)
    from tests.bench.v14_program_process import circuit_dispatch_changed
    changed = circuit_dispatch_changed(decision)
    other = trial["without_circuit"]
    require(changed == (other != decision["action"]) and trial["action"] == decision["action"],
            "52 wrong alternative command")
    signed = {q["question"] for q in decision["question_contracts"] if q["source"] == "circuit"}
    require(all(o["question"] in signed for o in paid), "52 unsigned circuit proposal")
    return dict(offers=len(offers), readers=sorted({o["question"] for o in paid}), changed=changed, alternate=other)


def parent_law(ticket, source):
    """Apply predecessor weights to this input's frozen member forecasts before revealing its label."""
    if not source or ticket["random"] or ticket["weight_version"] != source["revision"] or (
            source["event"] not in ticket["weight_events"]):
        return None
    members = {m["id"]: m for m in ticket["members"]}
    if members.keys() != source["weights"].keys() or source["targets"] != identity(ticket["targets"]):
        return None
    contributions = []
    size = math.prod(len(t["domain"]) for t in ticket["targets"])
    for key, weight in source["weights"].items():
        if not weight:
            continue
        forecast = members[key].get("forecast") or {}
        if forecast.get("status") != "supported":
            return None
        contributions.append((weight, distribution(forecast["probabilities"], size)))
    distribution([w for w, _ in contributions], len(contributions))
    return dict(source=source["event"], version=source["version"],
                law=[math.fsum(w*values[i] for w, values in contributions) for i in range(size)])


def circuit(public, event, prior, data, decision, check, prediction, past, parents, reader=None, receipt=None):
    ticket = decision.get("circuit_prediction")
    answer = check.get("circuit_prediction_feedback")
    update = check.get("circuit_weight_gain")
    duty = decision.get("special_circuit_duty")
    marker = prediction.get("predicted_values", {}).get("circuit_prediction")
    selected = route(decision)
    if "isolated_probe" in decision:
        require(not any((ticket, answer, update, marker, duty, selected["offers"], selected["readers"])),
                "52 isolated dispatch used ensemble")
        return "isolated_probe", []
    if duty is not None:
        require(type(duty["version"]) is int and duty["version"] in (1, 2)
                and type(duty["model_available"]) is bool
                and duty["model_available"] == bool(duty["scope"]), "52 unbound producer duty")
        require(not ticket or duty["scope"] == ticket["scope"], "52 switched model")
    if not ticket:
        require(answer is None and update is None and not marker and not selected["readers"],
                "52 orphan response or missing signed distribution")
        if duty and duty["model_available"] or selected["offers"] or decision.get("information_designs"):
            require(duty is None or duty["model_available"], "52 proposal without declared model")
            return "missing_forecast", [dict(problem=identity(duty), reason="missing_forecast", route=selected,
                                             declared=duty is not None)]
        return ("no_model" if duty else "unobserved_model"), []
    require(digest({k: v for k, v in ticket.items() if k != "digest"}) == ticket["digest"]
            and ticket["provenance"] == "live_decision" and ticket["command"] == event["command_ref"]
            and ticket["before_ref"] == event["before_ref"] and ticket["action"] == event["action"],
            "52 foreign forecast")
    require(marker == ticket["digest"], "52 prediction digest not signed")
    report = json.loads(public_blob(public, ticket["model_ref"]))
    job = report["job"]
    checked_public_output_scope(ticket, report, prior)
    sources = set(job["construction_events"]) | set(ticket["weight_events"]) | set(ticket["reads"])
    require(sources <= past.keys() and len(set(ticket["weight_events"])) == len(ticket["weight_events"])
            and ticket["targets"] == [job["schema"][i-1] for i in job["targets"]]
            and ticket["baseline"] == job["baseline"]
            and ticket["schema_digest"] == job["schema_digest"], "52 changed prefix, targets or baseline")
    require({m["id"] for m in ticket["members"]} == {s["identity"] for s in job["structures"]
            if report["members"].get(s["identity"], {}).get("status") != "conflict"}, "52 lost model")
    for m in ticket["members"]:
        expected = report["members"].get(m["id"], {})
        require(m["parameters"] == expected.get("parameters") and
                (m["posterior_ref"] is None or m["posterior_ref"] == expected.get("posterior")),
                "52 wrong member version")
    weights = [[m["id"], m["log_weight"], m["weight_status"]] for m in ticket["members"]]
    if not ticket["random"] and all(row[2] in ("supported", "excluded") for row in weights):
        require(ticket["weight_version"] == digest(dict(generation=ticket["scope"], weights=weights,
                prior_events=ticket["weight_events"])), "52 incorrect weight version")
    targets, law = ticket["targets"], mixture(ticket)
    key = ticket["stratum"], ticket["model_ref"], ticket["scope"]
    parent = parent_law(ticket, parents.get(key)) if law is not None else None
    if selected["readers"]:
        use = decision["circuit_experiment"]["obligation"]
        require(use["circuit"] == ticket["scope"] and all(use[k] == ticket[k] for k in
                ("model_ref", "weight_version", "schema_digest", "targets")), "52 experiment did not read this law")
    actual = actual_outputs(public, event, prior, data, decision, check, targets)
    revision = None
    if answer is not None:
        require(answer["event"] == event["event_id"] and answer["before"] == event["before_ref"]
                and answer["prediction"] == ticket["digest"] and identity(answer["actual"]) == identity(actual)
                and answer["qualification"] == "frozen_forecast_on_confirmed_intervention"
                and all(answer[k] == ticket[k] for k in ("scope", "model_ref", "stratum", "command", "weight_version")),
                "52 changed receipt, member, scope or version")
        if checked_circuit_weight_read(ticket, answer, update):
            revision = update["after_version"]
            if law is not None and not ticket["random"]:
                parents[key] = dict(event=event["event_id"], version=ticket["weight_version"], revision=revision,
                                    targets=identity(targets), weights={m["id"]: m["weight"] for m in ticket["members"]})
    else:
        require(update is None, "52 update without receipt")
    graded = score(targets, actual, law, ticket["baseline"])
    if answer is not None and answer["accuracy"] is not None:
        acc = answer["accuracy"]
        require(graded["brier"] is not None and close(acc["brier"], graded["brier"])
                and close(acc["confidence"], graded["confidence"])
                and (graded["baseline_brier"] is None or close(acc["baseline_brier"], graded["baseline_brier"])),
                "52 changed Brier feedback")
    row = dict(problem=ticket["stratum"], model=ticket["model_ref"], scope=ticket["scope"],
            version=ticket["weight_version"], forecast=ticket["digest"], history=ticket["weight_events"],
            fit=sorted({past[k] for k in [*job["construction_events"], *ticket["weight_events"]] if past[k]}),
            targets=targets, observed=actual, law=law, baseline=ticket["baseline"], revision=revision,
            parent=parent, declared=duty is not None, settled=answer is not None, route=selected, **graded)
    if reader is None:
        require((duty or {}).get("version") != 2 and "response_choice" not in ticket
                and "response_trial" not in (answer or {}), "52 missing response verifier")
    else:
        reader.consume(ticket, job, decision, event, prediction, answer, past, row,
                       lambda: receipt(event["before_ref"])[0], (check.get("coverage") or {}).get("confirmation_group"))
    return "frozen", [row]
