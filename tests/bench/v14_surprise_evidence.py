"""Compare reported surprise measures with the independently verified frozen forecast and feedback."""
from itertools import combinations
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
    if type(version) is not int or version not in (0, 1, 2):
        raise ValueError("Unsupported extended surprise contract")
    return version > 0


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


def probability(value):
    return type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 1


def change_weight_logs(members, hypothesis, *, legacy=False):
    from tests.bench.v14_computation_process import log_sum

    if not hypothesis or hypothesis["status"] != "declared":
        return None
    changed = {m["id"]: m["log_weight"] for m in hypothesis["members"]}
    if len(changed) != len(hypothesis["members"]) or len(members) != len({m["id"] for m in members}):
        return None
    old, reset = [], []
    for member in members:
        if legacy:
            identity, weight = member["id"], member.get("weight")
            b = changed.get(identity)
            if (identity not in changed or not probability(weight) or
                    b is not None and (type(b) not in (int, float) or not math.isfinite(b))):
                return None
            old.append(math.log(weight) if weight else -math.inf)
            reset.append(b if b is not None else -math.inf)
            continue
        identity, state, forecast = (member[k] for k in ("id", "weight_status", "forecast"))
        if state == "excluded" and forecast["status"] == "excluded_by_evidence" and identity not in changed:
            old.append(-math.inf)
            reset.append(-math.inf)
            continue
        a, b = member.get("log_weight"), changed.get(identity)
        if (state != "supported" or forecast["status"] != "supported" or
                any(type(v) not in (int, float) or not math.isfinite(v) for v in (a, b))):
            return None
        old.append(a)
        reset.append(b)
    if (len(changed) != (len(old) if legacy else sum(math.isfinite(v) for v in reset)) or
            any(abs(log_sum(values)) > 1e-6 for values in (old, reset))):
        return None
    return old, reset


def checked_frozen_change_rate(prediction, config):
    from tests.bench.v14_computation_process import digest

    process = config.get("learning", {}).get("circuit_policy", {}).get("change_process")
    expected = None
    if process is not None and prediction["provenance"] == "live_decision":
        if (not isinstance(process, dict) or set(process) != {"kind", "probability"}
                or process["kind"] != "reset_prospective_structure_scores"
                or not probability(process["probability"])):
            raise ValueError("Unrecognized conditional change process")
        p = prediction
        hypothesis = p["change_hypothesis"]
        status = hypothesis["status"]
        if status == "declared":
            if hypothesis["kind"] != process["kind"]:
                raise ValueError("Frozen change hypothesis differs from the declared process")
            status = "qualified" if change_weight_logs(p["members"], hypothesis) is not None else "unresolved_member_weights"
        expected = dict(source="configured_conditional_prior", kind=process["kind"],
                        probability=float(process["probability"]), status=status,
                        input=digest([p[k] for k in ("schema_digest", "conditions", "random", "targets", "weight_events", "reads")]),
                        members=digest([[m[k] for k in ("id", "weight_status", "log_weight", "posterior_ref")]
                                        for m in p["members"]]), hypothesis=digest(hypothesis))
        expected.update({k: p[k] for k in ("before_ref", "command", "action", "model_ref", "scope", "stratum", "weight_version")})
    if prediction.get("change_rate") != expected:
        raise ValueError("Frozen change rate differs from the declared run process or original prediction")


def qualified_change_rate(prediction):
    rate = prediction.get("change_rate")
    if rate is None:
        return None
    c = rate.get("probability")
    if (rate.get("before_ref") == prediction["before_ref"] and rate.get("model_ref") == prediction["model_ref"]
            and rate.get("status") == "qualified" and probability(c)):
        return c
    return None


def change_terms(old, reset, c):
    from tests.bench.v14_computation_process import log_sum

    a = -math.inf if c == 1 else math.log1p(-c) + old
    b = -math.inf if c == 0 else math.log(c) + reset
    return b, log_sum((a, b))


def variational_structure_prior(prediction):
    from tests.bench.v14_computation_process import log_sum

    members = prediction["members"]
    ids = [member["id"] for member in members]
    if len(ids) != len(set(ids)):
        return None
    if prediction.get("change_rate") is not None:
        rate = qualified_change_rate(prediction)
        weights = change_weight_logs(members, prediction.get("change_hypothesis")) if rate is not None else None
        if weights is None:
            return None
        logs = [change_terms(a, b, rate)[1] for a, b in zip(*weights, strict=True)]
    else:
        logs = []
        for member in members:
            weight, status = member.get("log_weight"), member.get("weight_status")
            if status == "excluded" and weight is None:
                logs.append(-math.inf)
            elif (type(weight) in (int, float) and math.isfinite(weight) and
                    (status == "supported" or status == "numeric_unknown" and weight < 0 and not math.exp(weight))):
                logs.append(weight)
            else:
                return None
    if abs(log_sum(logs)) > 1e-6:
        return None
    return {key: value for key, value in zip(ids, logs, strict=True) if math.isfinite(value)}


def checked_variational_fit(prediction, feedback, catalog):
    entry = catalog["entries"]["minimized_free_energy"]
    contract = prediction.get("variational_contract")
    fit = catalog.get("variational_fit")

    def unavailable(status, reason, scope):
        if (entry != dict(status=status, reason=reason, value=None, unit=None, scope=scope)
                or "variational_fit" in catalog):
            raise ValueError("Variational fit claims an unqualified minimum")

    if prediction.get("extended_surprise_contract", 0) != 2:
        if contract is None:
            unavailable("inapplicable", "no_variational_model_or_objective", None)
        else:
            unavailable("unsupported", "missing_verified_optimum", None)
        return
    prior = variational_structure_prior(prediction)
    scope = "propagated_structure_prior" if prediction.get("change_rate") is not None else "frozen_structure_prior"
    expected = dict(family="uniform_on_nonempty_structure_subsets/v1", prior=scope,
                    status="unresolved_prior" if prior is None else "declared", members=list(prior or ()))
    if contract != expected or prediction["provenance"] != "live_decision":
        raise ValueError("Frozen variational family differs from the original prediction")
    if prior is None:
        unavailable("incomplete", "unresolved_structure_prior", scope)
        return
    positions = [j for j, value in enumerate(feedback["actual"], 1) if value is not None]
    if not positions:
        unavailable("incomplete", "unread_observation", scope)
        return
    outcomes = feedback["members"]
    if [o["id"] for o in outcomes] != [m["id"] for m in prediction["members"]]:
        raise ValueError("Variational scoring changed the frozen candidate order")
    joint = {}
    for outcome in outcomes:
        m, status, likelihood = (outcome[k] for k in ("id", "status", "log_probability"))
        if m not in prior or status == "structural_conflict":
            continue
        if status != "scored" or type(likelihood) not in (int, float) or not math.isfinite(likelihood):
            failed = status in ("failed", "execution_error", "worker_error")
            unavailable("failed" if failed else "incomplete", "unresolved_observation_likelihood", scope)
            return
        joint[m] = prior[m] + likelihood
        if not math.isfinite(joint[m]):
            unavailable("incomplete", "unresolved_joint_log_mass", scope)
            return
    if not joint:
        unavailable("incomplete", "zero_observation_support", scope)
        return

    peak = max(joint.values())
    offsets = {m: mass - peak for m, mass in joint.items()}

    def gain(support):
        return math.log(len(support)) + math.fsum(offsets[m] / len(support) for m in support)

    ranked = sorted(offsets, key=offsets.get, reverse=True)
    if len(ranked) <= 8:
        gains = [max(map(gain, combinations(ranked, size))) for size in range(1, len(ranked) + 1)]
    else:
        # For larger families verify all optimal sizes by the exchange bound.
        mean = 0.0
        gains = []
        for size, m in enumerate(ranked, 1):
            mean += (offsets[m] - mean) / size
            gains.append(math.log(size) + mean)
    evidence_gain = math.log(math.fsum(math.exp(v) for v in offsets.values()))

    def matches(value, expected):
        return (type(value) in (int, float) and math.isfinite(expected)
                and math.isclose(value, expected, rel_tol=1e-10, abs_tol=2e-8))

    if not math.isfinite(-peak - min(gains)) or not math.isfinite(-peak - evidence_gain):
        unavailable("incomplete", "unresolved_joint_log_mass", scope)
        return
    if not isinstance(fit, dict) or set(fit) != {
        "method", "read_positions", "winner", "size_objectives", "neg_log_evidence", "posterior_gap",
        "exact_posterior_in_family",
    }:
        raise ValueError("Missing finite variational certificate")
    winner, values = fit["winner"], fit["size_objectives"]
    optimum = max(gains)
    if (fit["method"] != "top_k_uniform_support/v1" or fit["read_positions"] != positions
            or not isinstance(winner, list) or not winner or not all(isinstance(m, str) and m in offsets for m in winner)
            or len(winner) != len(set(winner)) or not matches(gain(winner), optimum)
            or not isinstance(values, list) or len(values) != len(gains)
            or any(not matches(v, -peak - g) for v, g in zip(values, gains, strict=True))
            or not matches(fit["neg_log_evidence"], -peak - evidence_gain)
            or not matches(fit["posterior_gap"], max(0.0, evidence_gain - optimum))
            or fit["exact_posterior_in_family"] is not all(v == 0 for v in offsets.values())
            or (entry["status"], entry["reason"], entry["unit"], entry["scope"]) !=
            ("qualified", "verified_finite_optimum", "nats", scope) or not matches(entry["value"], -peak - optimum)):
        raise ValueError("Variational optimum or certificate differs from the frozen joint likelihood")


def checked_change_probability(prediction, record):
    from tests.bench.v14_computation_process import close

    c = qualified_change_rate(prediction)
    expected, log_probability, status = None, None, "no_qualified_change_rate"
    if c is not None:
        scores = record["layers"][-1]
        old, reset = (-math.inf if scores[k] is None else scores[k] for k in ("old", "changed"))
        numerator, normalizer = change_terms(old, reset, c)
        if normalizer == -math.inf:
            status = "zero_observation_support"
        elif numerator == -math.inf:
            expected, status = 0.0, "zero_change_prior"
        else:
            log_probability = min(0., numerator - normalizer)
            expected = math.exp(log_probability)
            status = "qualified" if expected else "numeric_underflow"
    def matches(value, measured):
        return measured is None if value is None else type(measured) in (int, float) and close(value, measured)
    measured = record["change_probability"]
    probability_matches = (type(measured) in (int, float) and measured == expected
                           if expected in (0., 1.) else matches(expected, measured))
    if (record["change_probability_status"] != status or not probability_matches
            or ("change_log_probability" in record) != (c is not None)
            or not matches(log_probability, record.get("change_log_probability"))):
        raise ValueError("Change posterior differs from the frozen prior and receipt likelihoods")


def checked_surprise(p, feedback, decision=None):
    from tests.bench.v14_computation_process import log_sum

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
        if any(math.isfinite(v) and not math.isfinite(q) for v,q in zip(a,b,strict=True)):
            return "positive_infinity"
        return max(0.,math.fsum(math.exp(v)*(v-q) for v,q in zip(a,b,strict=True) if math.isfinite(v)))

    def kl(comparison):
        return "positive_infinity" if comparison.get("status") == "support_excluded" else comparison.get("kl")

    c = qualified_change_rate(p)
    old = [m["weight"] for m in p["members"]]
    mixed = mixed_logs = old_logs = posterior = mixture = None
    mixed_status = "unresolved"
    prior = (change_weight_logs(p["members"], p.get("change_hypothesis"), legacy="source" not in p["change_rate"])
             if c is not None else None)
    if prior is not None:
        old_logs, reset_logs = prior
        mixed_logs = [change_terms(a, b, c)[1] for a,b in zip(old_logs,reset_logs,strict=True)]
        mixed = [math.exp(w) for w in mixed_logs]
        if (len(feedback["members"]) == len(mixed_logs) and all(m["id"] == o["id"] and
                (w == -math.inf or o["status"] == "structural_conflict" or o["status"] == "scored"
                 and type(o["log_probability"]) in (int, float) and math.isfinite(o["log_probability"]))
                for w,m,o in zip(mixed_logs,p["members"],feedback["members"],strict=True))):
            logs = [w+o["log_probability"] if math.isfinite(w) and o["status"] == "scored" else -math.inf
                    for w,o in zip(mixed_logs,feedback["members"],strict=True)]
            mass = log_sum(logs)
            if mass == -math.inf:
                mixed_status = "structural_zero"
            else:
                mixture = min(0., mass)
                mixed_status = "supported" if math.exp(mixture) else "numeric_underflow"
                posterior = [v-mass for v in logs]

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
        mass = "unsupported" if missing_rate else feedback["mass_status"] if suffix == "old" else mixed_status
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
        if suffix == "mixed" and (finite_mass or mass == "structural_zero"):
            if any(entries[name+".mixed"]["reason"] != mass for name in ("shannon", "state_prediction_error")):
                raise ValueError("Mixed surprise changed the receipt mass qualification")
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
            valid = posterior is not None and all(w == previous == -math.inf or len(f.get("structural_support", ())) ==
                len(f.get("log_probabilities", ())) == width and
                all(not present or type(value) in (int, float) and math.isfinite(value)
                    for present,value in zip(f["structural_support"],f["log_probabilities"],strict=True))
                for w,previous,f in zip(mixed_logs,old_logs,forecasts,strict=True))
            def project(ws, models):
                return [log_sum(w+f["log_probabilities"][i] for w,f in zip(ws,models,strict=True)
                                if math.isfinite(w) and f["structural_support"][i]) for i in range(width)]
            after = [(o.get("direct") or {}).get("receipt_prediction") for o in feedback["members"]]
            full = valid and p.get("receipt_parameter_conditioning") and all(
                w == -math.inf or a and a["status"] == "supported" for w,a in zip(posterior,after,strict=True))
            updated = [{**f, "log_probabilities":after[i]["log_probabilities"]} if math.isfinite(posterior[i]) else f
                       for i,f in enumerate(forecasts)] if full else forecasts
            prior_logs = old_logs if suffix == "old" else mixed_logs
            at("bayesian",divergence(prior_logs,posterior) if valid else None)
            at("postdictive",divergence(project(prior_logs,forecasts),project(posterior,updated)) if valid else None)
            if valid and entries["bayesian."+suffix]["scope"] != "structure_only":
                raise ValueError("Propagated Bayesian comparison misstates its structure scope")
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
    checked_variational_fit(p, feedback, catalog)
    if feedback["structure_growth"] != (feedback["mass_status"] == "structural_zero"):
        raise ValueError("A structural refit did not follow the original evidence")
    return True
