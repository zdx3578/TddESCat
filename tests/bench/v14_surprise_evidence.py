"""Compare reported surprise measures with the independently verified frozen forecast and feedback."""
import math
import re


def numeric_value(cell, kind):
    if not isinstance(cell, str):
        return None
    pattern = r"\[i(-?[0-9]+);i(-?[0-9]+);\]" if kind == "pixel_displacement" else r"i([0-9]+);"
    matched = re.fullmatch(pattern, cell)
    return list(map(int, matched.groups())) if matched else None


def literal_numeric_ports(prediction, decision):
    from tests.bench.v14_computation_process import frozen_claims

    bindings = {}
    for claim in frozen_claims(decision):
        if (claim.get("guard") == "proven" and claim.get("holds") is True and claim.get("window") == "final"
                and claim.get("phase") == -1 and claim.get("before_ref") == prediction["before_ref"]
                and claim.get("action") == prediction["action"] and isinstance(claim.get("channel"), str)
                and isinstance(claim.get("query_ref"), str)):
            bindings.setdefault(claim["channel"], set()).add(claim["query_ref"])
    quantities = {"translation": ("pixel_displacement","pixel"),"count": ("component_count","component"),
                  "measurement": ("meter_occupancy","complete-cross-section")}
    ports = []
    for position,target in enumerate(prediction["targets"],1):
        channel = target["id"]
        family, separator, _ = channel.partition("-")
        if target["kind"] != "effect" or not separator or family not in quantities or channel not in bindings:
            continue
        kind, unit = quantities[family]
        values = [numeric_value(cell, kind) for cell in target["domain"]]
        if values and None not in values:
            ports.append(dict(position=position, channel=channel, kind=kind, unit=unit,
                              values=values, queries=sorted(bindings[channel])))
    return ports


def checked_numeric_effect_errors(p, actual, ports, weights):
    from tests.bench.v14_computation_process import coordinate_fibres

    def normalized(probabilities):
        return all(type(v) in (int,float) and 0 <= v <= 1 for v in probabilities) and math.isclose(
            math.fsum(probabilities), 1, rel_tol=0, abs_tol=1e-6)

    if not normalized(weights):
        return []
    models = [(w,m["forecast"]) for w,m in zip(weights,p["members"],strict=True) if w]
    if any(f["status"] != "supported" or not normalized(f["probabilities"]) for _,f in models):
        return []
    sizes = [len(t["domain"]) for t in p["targets"]]
    result = []
    for port in ports:
        column = port["position"]-1
        measured = numeric_value(actual[column],port["kind"])
        if measured is None:
            continue
        fibres = coordinate_fibres(sizes, [column])
        masses = [math.fsum(w*f["probabilities"][i] for w,f in models for i in group) for group in fibres]
        errors = [abs(value-math.fsum(x[axis]*mass for x,mass in zip(port["values"],masses,strict=True)))
                  for axis,value in enumerate(measured)]
        result.append((port,math.fsum(errors),math.fsum(error**2 for error in errors)))
    return result


def extended_surprise(prediction):
    version = prediction.get("extended_surprise_contract", 0)
    if type(version) is not int or version not in (0, 1):
        raise ValueError("Unsupported extended surprise contract")
    return version == 1


def shared_confidence_parameters(members, reference):
    by_id = {m["id"]: m.get("posterior") for m in reference["members"]}
    return all(m.get("parameter_status") == "qualified" and isinstance(m.get("posterior_ref"), str)
               and m["posterior_ref"] and by_id.get(m["id"]) == m["posterior_ref"] for m in members)


def confidence_surprise_from_receipt(prediction, feedback, label):
    from tests.bench.v14_computation_process import log_sum

    references = prediction.get("confidence_references") or {}
    reference = references.get(label, {})
    if (reference.get("status") != "declared" or
            feedback["mass_status"] not in ("supported", "numeric_underflow", "structural_zero")):
        return None, None, "missing_qualified_reference_prior"
    if any(type(m["weight"]) not in (int, float) or not 0 <= m["weight"] <= 1 for m in prediction["members"]):
        raise ValueError("Confidence surprise requires resolved structure weights")
    active = [(m, o) for m, o in zip(prediction["members"], feedback["members"], strict=True) if m["weight"]]
    weights = {m["id"]: m["log_weight"] for m in reference["members"]}
    if (len(weights) != len(active) or len(weights) != len(reference["members"])
            or set(weights) != {m["id"] for m, _ in active}
            or not active
            or not all(m["id"] == o["id"] and (o["status"] == "structural_conflict" or o["status"] == "scored"
                       and type(o["log_probability"]) in (int, float) and math.isfinite(o["log_probability"]))
                       for m, o in active)):
        raise ValueError("Confidence surprise changed its original population")
    before = [m["log_weight"] for m, _ in active]
    for logs in (before, list(weights.values())):
        if not all(type(v) in (int, float) and math.isfinite(v) for v in logs) or abs(log_sum(logs)) > 1e-6:
            raise ValueError("Confidence surprise requires normalized structure weights")
    posterior = [weights[m["id"]] + o["log_probability"] if o["status"] == "scored" else -math.inf for m, o in active]
    normalizer = log_sum(posterior)
    if normalizer == -math.inf:
        return None, None, "zero_observation_support"
    if -math.inf in posterior:
        if shared_confidence_parameters([m for m, _ in active], reference):
            return "positive_infinity", "structure_and_parameters", "marginal_support_excluded"
        return "positive_infinity", "structure_only", "support_excluded"
    value = max(0., math.fsum(math.exp(p) * (p - q + normalizer) for p, q in zip(before, posterior, strict=True)))
    joint = feedback.get("bayesian_update") or {}
    if joint.get("parameter") is not None:
        return value + joint["parameter"], "structure_and_parameters", joint["status"]
    return value, "structure_only", "structure_marginal"


def checked_surprise(p, feedback, decision=None):
    catalog = feedback["surprise"]
    if (catalog["version"] != "surprise-definitions/v1" or catalog["comparison"] != "original_action_conditional_prediction"
            or [catalog[k] for k in ("before","prediction","model","command","targets","weight_version")] !=
            [p[k] for k in ("before_ref","digest","model_ref","command","targets","weight_version")]):
        raise ValueError("Surprise catalogue differs from the original prediction")
    entries = catalog["entries"]
    required = {f"{name}.{suffix}" for suffix in ("mixed","old")
                for name in ("absolute_error","squared_error","unsigned_reward_error","shannon","state_prediction_error",
                             "bayesian","postdictive")}
    if set(entries) != required | {"confidence_corrected.uniform","confidence_corrected.reset","bayes_factor","minimized_free_energy"}:
        raise ValueError("Missing or unrecognized surprise measure")
    for entry in entries.values():
        if (entry["status"] not in ("qualified","inapplicable","unsupported","incomplete","failed") or
                not entry["reason"] or (entry["status"] == "qualified") != (entry["value"] is not None)):
            raise ValueError("A surprise value conflicts with its qualification")

    def check(key, value, unit=None, unavailable=None):
        row = entries[key]
        if isinstance(value, (int,float)):
            ok = isinstance(row["value"], (int,float)) and math.isclose(row["value"], value, rel_tol=2e-5, abs_tol=2e-6)
        else:
            ok = value == row["value"]
        if not ok or unit is not None and row["unit"] != unit or unavailable and row["status"] != unavailable:
            raise ValueError(f"{key} differs from the qualified original comparison")

    def divergence(a,b):
        if any(v and not q for v,q in zip(a,b)):
            return "positive_infinity"
        return max(0.,sum(v*math.log(v/q) for v,q in zip(a,b) if v))

    def kl(comparison):
        return "positive_infinity" if comparison.get("status") == "support_excluded" else comparison.get("kl")

    rate = p.get("change_rate") or {}
    reset = p.get("change_hypothesis") or {}
    c = rate.get("probability")
    old = [m["weight"] for m in p["members"]]
    mixed = posterior = None
    if (rate.get("before_ref") == p["before_ref"] and rate.get("model_ref") == p["model_ref"]
            and rate.get("status") == "qualified" and type(c) in (float,int) and 0 <= c <= 1
            and reset.get("status") == "declared" and all(v is not None for v in old)):
        alt = {m["id"]:0 if m["log_weight"] is None else math.exp(m["log_weight"]) for m in reset["members"]}
        if (set(alt) == {m["id"] for m in p["members"]} and math.isclose(sum(alt.values()),1,abs_tol=1e-8)
                and math.isclose(sum(old),1,abs_tol=1e-8)):
            weights = [(1-c)*w+c*alt[m["id"]] for w,m in zip(old,p["members"])]
            if (len(feedback["members"]) == len(weights) and all(m["id"] == o["id"] and
                    (not w or o["status"] in ("scored","structural_conflict"))
                    for w,m,o in zip(weights,p["members"],feedback["members"]))):
                mixed = weights
                logs = [math.log(w)+o["log_probability"] if w and o["status"]=="scored" else -math.inf
                        for w,o in zip(mixed,feedback["members"])]
                maximum = max(logs,default=-math.inf)
                mixture = maximum+math.log(sum(math.exp(v-maximum) for v in logs)) if math.isfinite(maximum) else None
                if mixture is not None:
                    posterior = [math.exp(v-mixture) for v in logs]

    numeric = p.get("numeric_encoding")
    ports = p.get("numeric_ports", [])
    if "numeric_ports" in p and ports != literal_numeric_ports(p, decision or {}):
        raise ValueError("Numeric effect ports differ from the original executable queries")
    incomplete = "failed" if any(m["status"] in ("failed","execution_error","worker_error") for m in feedback["members"]) else "incomplete"
    for suffix, weights in (("old",old),("mixed",mixed)):
        def at(name, value, unit=None, unavailable=None):
            check(name+"."+suffix, value, unit, unavailable)
        at("unsigned_reward_error", None, unavailable="unsupported" if p.get("reward_contract") is not None else "inapplicable")
        missing_rate = suffix == "mixed" and weights is None
        mass = "unsupported" if missing_rate else feedback["mass_status"] if suffix == "old" else (
            "structural_zero" if mixture is None else "supported")
        logp = feedback["log_probability"] if suffix == "old" else None if missing_rate else mixture
        finite_mass = mass in ("supported","numeric_underflow") and logp is not None
        if mass == "structural_zero":
            at("shannon","positive_infinity","nats")
            at("state_prediction_error",1,"probability_error")
        elif finite_mass:
            at("shannon",-logp,"nats")
            at("state_prediction_error",-math.expm1(logp),"probability_error")
        else:
            for name in ("shannon","state_prediction_error"):
                at(name,None,unavailable="unsupported" if missing_rate else incomplete)
        unavailable = None
        if ports:
            numeric_errors = [] if missing_rate else checked_numeric_effect_errors(p, feedback["actual"], ports, weights)
            if missing_rate or not numeric_errors:
                unavailable = "unsupported" if missing_rate else incomplete
            else:
                for i, name in enumerate(("absolute_error","squared_error"),1):
                    row = entries[f"{name}.{suffix}"]
                    values = row["value"]
                    if (row["scope"] != "per_typed_effect_port" or not isinstance(values,list)
                            or len(values) != len(numeric_errors)):
                        raise ValueError(f"{name} lost its individual effect scopes")
                    for reported, result in zip(values,numeric_errors,strict=True):
                        port = result[0]
                        unit = port["unit"] + ("^2" if name == "squared_error" else "")
                        if (reported["channel"] != port["channel"] or reported["unit"] != unit
                                or not math.isclose(reported["value"],result[i],rel_tol=2e-5,abs_tol=2e-6)):
                            raise ValueError(f"{name} differs from the frozen typed effect comparison")
        elif numeric is None:
            unavailable = "inapplicable"
        elif missing_rate:
            unavailable = "unsupported"
        elif not finite_mass or len(p["targets"]) != 1 or len(feedback["actual"]) != 1 or feedback["actual"][0] is None:
            unavailable = incomplete
        else:
            domain = p["targets"][0]["domain"]
            values, unit = numeric.get("values"), numeric.get("unit")
            if (not isinstance(values,list) or len(values) != len(domain) or feedback["actual"][0] not in domain or unit is None
                    or any(type(v) not in (int,float) or not math.isfinite(v) for v in values)):
                unavailable = "unsupported"
            else:
                mean = sum(w*sum(v*a for v,a in zip(values,m["forecast"]["probabilities"]))
                           for w,m in zip(weights,p["members"]) if w)
                delta = values[domain.index(feedback["actual"][0])]-mean
                at("absolute_error",abs(delta),unit)
                at("squared_error",delta**2,unit+"^2")
        if unavailable:
            for name in ("absolute_error","squared_error"):
                at(name,None,unavailable=unavailable)
        if missing_rate:
            for name in ("bayesian","postdictive"):
                at(name,None,unavailable="unsupported")
        elif mixed is None:
            at("bayesian",kl(feedback.get("bayesian_update") or {}))
            full = feedback.get("parameter_predictive_update") or {}
            predicted = full if full.get("status") == "supported" else (feedback.get("postdictive_update") or {})
            at("postdictive",kl(predicted.get("prediction") or {}))
            if predicted.get("scope") and entries["postdictive.old"]["scope"] != predicted["scope"]:
                raise ValueError("Postdictive comparison misstates the updated parameter scope")
        else:
            forecasts = [m["forecast"] for m in p["members"]]
            width = math.prod(len(t["domain"]) for t in p["targets"])
            valid = posterior is not None and all(len(f.get("structural_support",()))==width and
                all(not present or value is not None for present,value in zip(f["structural_support"],f["log_probabilities"]))
                for f in forecasts)
            def project(ws, models):
                return [sum(w*math.exp(f["log_probabilities"][i]) for w,f in zip(ws,models,strict=True)
                            if w and f["structural_support"][i]) for i in range(width)]
            after = [(o.get("direct") or {}).get("receipt_prediction") for o in feedback["members"]]
            full = valid and p.get("receipt_parameter_conditioning") and all(
                not w or a and a["status"] == "supported" for w,a in zip(posterior,after,strict=True))
            updated = [{**f, "log_probabilities":after[i]["log_probabilities"]} if posterior[i] else f
                       for i,f in enumerate(forecasts)] if full else forecasts
            at("bayesian",divergence(weights,posterior) if valid else None)
            at("postdictive",divergence(project(weights,forecasts),project(posterior,updated)) if valid else None)
            if entries["postdictive."+suffix]["value"] is not None:
                scope = "structure_and_parameters_on_original_input" if full else "same_input_frozen_parameters"
                if entries["postdictive."+suffix]["scope"] != scope:
                    raise ValueError("Propagated postdictive comparison misstates the parameter scope")
    extended = extended_surprise(p)
    for ref in ("uniform","reset"):
        key = "confidence_corrected."+ref
        if extended:
            value, scope, reason = confidence_surprise_from_receipt(p, feedback, ref)
            unavailable = ("unsupported" if p.get("confidence_references") is None else incomplete) if value is None else None
            check(key, value, "nats" if value is not None else None, unavailable)
            if (entries[key]["scope"], entries[key]["reason"]) != (scope, reason):
                raise ValueError("Confidence surprise misstates the scope of its original comparison")
        else:
            scores = (feedback.get("confidence_comparison") or {}).get(ref) or {}
            value = scores.get("structural_and_parameter_kl")
            check(key, (scores.get("structure") or {}).get("kl") if value is None else value)
    layers = (feedback.get("change_comparison") or {}).get("layers") or []
    factor = layers[-1].get("log_bayes_factor") if layers else None
    check("bayes_factor",factor,"log_ratio" if factor is not None else None)
    check("minimized_free_energy",None,unavailable="unsupported" if p.get("variational_contract") is not None else "inapplicable")
    if feedback["structure_growth"] != (feedback["mass_status"] == "structural_zero"):
        raise ValueError("A structural refit did not follow the original evidence")
    return True
