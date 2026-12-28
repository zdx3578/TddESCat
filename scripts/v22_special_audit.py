"""Independent finite comparisons at the public dispatch boundary."""
from fractions import Fraction
import re

from scripts.v21_goal_probability import check_offers, ratio
from scripts.v21_literal_routes import check_literal_route
from scripts.v22_health import identity, require
from scripts.v22_special_calibration import origin
from tests.bench.v14_computation_process import checked_literal_model_evaluation, digest, response_context


def compile_inputs(widths, rows):
    """Recover both Julia factor input digests, including the mask for non-power-of-two domains."""
    def cube(bits):
        return dict(op="cube", literals=bits)

    def either(terms):
        return terms[0] if len(terms) == 1 else dict(op="or", args=terms)

    def bits(value, n, offset):
        return [[offset+i, bool(value & 1 << (n-1-i))] for i in range(n)]

    blocks, masks, offset = [], [], 0
    for size in widths:
        n = (size-1).bit_length()
        blocks.append((n, offset))
        digits = bits(size, n, offset)
        masks.append(dict(op="constant", value=True) if 2**n == size else
                     either([cube(digits[:i]+[[b, False]]) for i, (b, one) in enumerate(digits) if one]))
        offset += n
    layout = dict(order=list(range(offset)), style="balanced")
    mask = dict(op="and", args=masks)
    cubes = [cube([pair for x, block in zip(row, blocks, strict=True) for pair in bits(x, *block)]) for row in rows]
    return digest(dict(layout=layout, formula=dict(op="and", args=[mask, either(cubes)])))


def kernel(scope, compiled, request, cutoff, operation, inputs, bits=None):
    require(scope["operation"] == operation and len(compiled) == 2, "special wrong kernel operation")
    previous = 0
    for part in [c["scope"] for c in compiled]+[scope]:
        require(part["snapshot"] == request and part["evidence_cutoff"] == cutoff
                and part["protocol"] == "compute/v2" and type(part["request_id"]) is int
                and part["request_id"] > previous and all(re.fullmatch("[0-9a-f]{64}", part[k])
                and part[k] == scope[k] for k in ("backend_pin", "config_digest")), "special foreign worker")
        previous = part["request_id"]
    for row, reference in zip(compiled, inputs, strict=True):
        require(row["scope"]["operation"] == "compile_bool" and row["scope"]["input_digest"] == reference,
                "special changed compiled formula or variable layout")
    left, right = [row["handle"] for row in compiled]
    require(left["session"] == right["session"] and left["session"], "special mixed compiler sessions")
    payload = (dict(left=left, right=right) if bits is None else
               dict(value=left, target=right, semiring="natural_count", bits=bits, weights=[]))
    require(scope["input_digest"] == digest(payload), "special wrong handle or variable order")
    return identity([left["session"], scope["request_id"]])


def role_meters(contract, before, proof):
    from tests.bench.v14_numeric_process import binding_read

    ports = [r["port"] for r in contract["roles"] if r["family"] == "measurement"]
    query = proof.get("meter_query")
    if not query or not ports or proof.get("value") is None:
        return None
    require(query["version"] == 1 and type(query["evaluation_ns"]) is int and query["evaluation_ns"] >= 0,
            "50 invalid meter query")
    required, observed = [], []
    for port, binding in zip(ports, query["bindings"], strict=True):
        instance, _, actual = binding_read(binding, before)
        require(instance == port["instance"] and type(actual) is int and type(port["value"]) is int,
                "50 changed or unread meter")
        required.append((instance, port["value"]))
        observed.append((instance, actual))
    instances = list(dict.fromkeys(x for x, _ in required))
    values = list(dict.fromkeys(y for pair in zip(required, observed, strict=True) for _, y in pair))
    domain = [[["String", x, i] for i, x in enumerate(instances)],
              [["Integer", y, i] for i, y in enumerate(values)]]
    widths = [len(col) for col in domain]
    formulas = [compile_inputs(widths, [(instances.index(x), values.index(y)) for x, y in rows])
                for rows in (required, observed)]
    scope = proof["requested_scope"]
    require(proof["definition"] == "public_measurement_roles" and proof["domain_sha256"] == identity(domain)
            and proof["execution_status"] == "completed" and proof["covered_scope"] == scope
            and proof["completeness"] == "complete" and proof["domain_status"] == "nonempty"
            and proof["source_reads"] == [scope["snapshot"]], "50 meter domain or source")
    physical = kernel(scope, proof["compiled"], scope["snapshot"], scope["snapshot"], "entails_bool", formulas)
    miss = next((r for r in required if r not in observed), None)
    if miss and proof["value"]["entailed"] is False:
        require(tuple(proof["binding"]) in set(required)-set(observed), "50 wrong meter counterexample")
    return dict(role=identity([contract["producer"], contract["scope"], ports]), expected=miss is None,
                assignment=list(miss) if miss else None, widths=widths, binding=identity([required, observed]),
                meters=len(ports), verified_inputs=True, elapsed_ns=query["evaluation_ns"], physical=physical)


def role_cells(contract, before, original, proof):
    """Only asserted assignments can disprove inclusion. Check all, including duplicate-role overlap."""
    meter = None
    if any(r["family"] == "measurement" for r in contract["roles"]):
        if not proof:
            return None
        nested = proof.get("meter_proof", proof)
        meter = role_meters(contract, before, nested)
        if meter is None:
            return None
        require(nested["requested_scope"]["snapshot"] == proof["receipt"], "50 stale meter")
        if nested is proof:
            require(not meter["expected"] or all(r["family"] == "measurement" for r in contract["roles"]),
                    "50 missing pixel premise")
            return meter
        require(meter["expected"] and nested["value"]["entailed"] is True, "50 ignored meter rejection")
    rows, parts = set(), []
    for role in contract["roles"]:
        family, port = role["family"], role["port"]
        if not port:
            return None
        if family == "measurement":
            parts.append((family, port["instance"], None))
            continue
        values = port["support"] if family == "count" else port
        if not values:
            return None
        for x, y, color in values:
            require(all(type(i) is int for i in (x, y, color)) and 0 <= color < 16
                    and 0 <= y < len(before) and 0 <= x < len(before[y]), "50 role outside finite domain")
            rows.add((x, y, color))
        parts.append((family, port["instance"] if family == "count" else None, values))
    if not rows:
        return None
    x0, y0 = min(x for x, _, _ in rows), min(y for _, y, _ in rows)
    normalized = [[family, instance, sorted((x-x0, y-y0, c) for x, y, c in cells) if cells else None]
                  for family, instance, cells in parts]
    role = identity([contract["producer"], contract["scope"], normalized])
    required = [(x-x0, y-y0, c) for x, y, c in sorted(rows)]
    observed = [(x, y, before[y+y0][x+x0]) for x, y, _ in required]
    miss = next((row for row, actual in zip(required, observed, strict=True) if row != actual), None)
    widths = [len(before[0]), len(before), 16]
    result = dict(role=role, cells=len(rows), origin=[x0, y0], expected=miss is None,
                  assignment=list(miss) if miss else None, widths=widths, binding=identity([required, observed]),
                  verified_inputs=False, elapsed_ns=None, physical=None)
    if meter:
        result["measurement"] = meter
    if not proof or proof["execution_status"] != "completed" or proof.get("value") is None:
        return result
    require(proof["origin"] == [x0, y0] and proof["covered_scope"] == proof["requested_scope"]
            and proof["completeness"] == "complete", "50 incomplete role binding")
    if proof.get("physical_plan") == "direct_membership":
        require(not proof["reused"] and proof["requested_scope"]["operation"] == "finite_membership"
                and proof["requested_scope"]["snapshot"] == proof["receipt"] == proof["proved_at"]
                and proof["proof_origin"] == proof["origin"], "50 changed direct check source")
        if not proof["value"]["entailed"] and miss:
            require(proof["value"]["counterexample"] == [miss[0]+x0, miss[1]+y0, miss[2]],
                    "50 wrong direct counterexample")
        return result
    scope = proof["requested_scope"]
    require(scope["operation"] == "entails_bool" and scope["snapshot"] == proof["proved_at"]
            and scope["evidence_cutoff"] == proof["proved_at"] and proof["source_reads"] == [proof["proved_at"]]
            and proof["definition"] == "bound_membership" and proof["domain_status"] == "nonempty"
            and proof["domain_sha256"] == identity([[["Integer", i, i] for i in range(n)] for n in widths]),
            "50 changed finite domain or snapshot")
    px, py = proof["proof_origin"]
    require(len(original) == widths[1] and len(original[0]) == widths[0] and
            all(0 <= x+px < widths[0] and 0 <= y+py < widths[1] and original[y+py][x+px] == v
                for x, y, v in observed), "50 stale translated assignment")
    query = proof.get("role_query")
    if query:
        require(type(query["version"]) is int and query["version"] == 1 and query["role"] == role
                and type(query["evaluation_ns"]) is int and query["evaluation_ns"] >= 0,
                "50 foreign role or cost")
        original_id = kernel(scope, proof["compiled"], proof["proved_at"], proof["proved_at"], "entails_bool",
                             [compile_inputs(widths, data) for data in (required, observed)])
        result.update(physical=original_id, elapsed_ns=query["evaluation_ns"], verified_inputs=True)
    else:
        require("compiled" not in proof, "50 unbound compilation")
    if proof["value"]["entailed"] is False and miss:
        require(tuple(proof["binding"]) in set(required)-set(observed), "50 wrong counterexample")
    return result


def role(event, prior, data, decision, check, prediction, receipt):
    task = decision.get("public_relation_task") or {}
    proof = decision.get("factor_role_proof")
    contracts = task.get("contracts", [])
    basis = next((c for c in contracts if c["scope"] in ("bound", "replicated")), None)
    if not basis:
        require(not proof, "50 proof without bound role")
        return "no_bound_role", []
    require(task["action"] == event["action"], "50 wrong command")
    row = dict(problem=basis["producer"], version=identity(contracts), reason=None, read=False, reported=None,
               realized=None, proved_at=None, direct=False, reused=False, eligibility=None, correct=None)
    if any(c["roles"] != basis["roles"] or c["expected"] != basis["expected"] for c in contracts):
        require(not proof, "50 role disagreement bypassed")
        return "conflicting_roles", [dict(row, reason="conflicting_roles")]
    if proof and proof.get("value") is not None:
        require(proof["receipt"] == event["before_ref"] and type(proof["value"]["entailed"]) is bool,
                "50 proof read another receipt")
        row.update(reported=proof["value"]["entailed"], proved_at=proof.get("proved_at"),
                   direct=proof.get("physical_plan") == "direct_membership", reused=proof["reused"])
        if row["reused"]:
            require(row["proved_at"] in prediction["event_reads"], "50 missing original proof source")
        elif row["proved_at"]:
            require(row["proved_at"] == event["before_ref"], "50 foreign proof input")
    before = prior["frame"][-1]
    original = receipt(row["proved_at"])[1]["frame"][-1] if row["reused"] else before
    result = role_cells(basis, before, original, proof)
    if result is None:
        return "unread_binding", [dict(row, reason="unread_binding")]
    row.update(result)
    if row["reported"] is None:
        return "missing_proof", [dict(row, reason="incomplete_proof" if proof else "missing_proof")]
    require(proof["semantic_status"] == str(row["reported"]).lower(), "50 changed proof polarity")
    row["correct"] = result["expected"] == row["reported"]
    resource = decision.get("resource_constraint_proof")
    eligible = (bool(task["reads"] and basis["expected"]) and task.get("intent") != "test_rebound_omission"
                and (not resource or resource["status"] == "proven"))
    fields = {"relation-"+k: v for k, v in basis["expected"].items()}
    outputs = prediction["predicted_values"]
    row["read"] = bool(fields) and all(k in outputs and outputs[k] == v for k, v in fields.items())
    row["eligibility"] = eligible
    require(not row["read"] or row["reported"] and eligible and row["correct"], "50 false relation admission")
    if not row["read"]:
        row["reason"] = "not_admitted" if not eligible or not row["reported"] else "no_signed_prediction"
    elif (len(basis["roles"]) == len(fields) == 1 and data["state"] == "NOT_FINISHED"
          and prior["levels_completed"] == data["levels_completed"] and not data.get("full_reset")):
        frame = data["frame"][-1]
        spec = basis["roles"][0]
        expected = next(iter(fields.values()))
        if spec["family"] == "pigment" and all(0 <= y < len(frame) and 0 <= x < len(frame[y])
                                                for x, y, _ in spec["port"]):
            row["realized"] = all(frame[y][x] == expected for x, y, _ in spec["port"])
        elif spec["family"] == "measurement" and type(expected) is int and "meter_query" in proof:
            from tests.bench.v14_numeric_process import binding_read
            _, _, found = binding_read(proof["meter_query"]["bindings"][0], frame)
            if found is not None:
                row["realized"] = found == expected
    return "compared", [row]


def compare_slots(expected, actual):
    """Do not use the reference to fill failed or swapped output slots."""
    found = (actual or {}).get("literals", [])
    slots = expected["literals"]
    mistakes = [i for i, row in enumerate(slots) if i >= len(found) or digest(row) != digest(found[i])]
    return dict(slots=len(slots), matched=len(slots)-len(mistakes),
                first_wrong=mistakes[0]+1 if mistakes else len(slots)+1 if len(found) != len(slots) else None,
                exact=digest(expected) == digest(actual))


def rerank(arb, key):
    """Remove just this question's exclusion margin in an otherwise frozen vote."""
    if arb.get("service_index") is None:
        return None
    from tests.bench.check_real_public import frozen_history_priority, frozen_offer_ranking
    compatible = arb.get("service_vote_version") == 1
    ready = set(arb["ranking_ready"] if compatible else arb["ready"])
    offers = [o for o in arb["candidates"] if o["ready"] and (compatible or o["question"] in ready)]
    if not any(o.get("scientific_question") == key and o["question"] in ready for o in offers):
        return None
    priority = frozen_history_priority(arb)

    def rank(rows):
        return frozen_offer_ranking(rows, ready, arb["service_index"], priority=priority, compatible=compatible,
                                    arbitration=arb)[0]

    winner = rank(offers)
    require(winner == arb["choice"], "51 ranking did not recover signed choice")
    other = rank([dict(o, separation=0) if o.get("scientific_question") == key else o for o in offers])
    return dict(alternate=other["action"], question=other["question"],
                changed=other["action"] != winner["action"], changed_question=other["question"] != winner["question"])


def literals(event, prior, data, decision, check):
    from scripts.v14_public_validation import checked_bound_effect_responses
    arb = decision["task_arbitration"]
    registry = arb.get("scientific_questions", {})
    routes = arb.get("literal_routes", {})
    comparisons = arb.get("literal_comparisons", {})
    candidates = [c for c in arb.get("candidates", ()) if "scientific_question" in c]
    contracts = {c["question"]: c for c in decision.get("question_contracts", ()) if "scientific_question" in c}
    require(set(registry) == {p["scientific_question"] for p in candidates} and comparisons.keys() <= routes.keys()
            and all(c["scientific_question"] in registry for c in contracts.values()),
            "51 unmatched question or route")
    if not registry:
        require(not routes and not contracts, "51 foreign count")
        return ("no_questions" if "literal_routes" in arb else "unobserved_registry"), []
    settled = check.get("question_settlement") or {}
    outcomes = (checked_bound_effect_responses(registry, contracts, settled, event, prior, data)
                if contracts and settled.get("scientific_responses") else {})
    rows = []
    for key, record in sorted(registry.items()):
        cmd = record["action"]
        require(digest(record) == key and record["before_ref"] == event["before_ref"]
                and record["context"] == response_context(prior) and 0 <= record["cutoff"] < event["sequence"],
                "51 wrong question or prefix")
        legal = cmd["id"] in prior["available_actions"] and (cmd["id"] != 6 or all(
            type(cmd.get(k)) is int and 0 <= cmd[k] < 64 for k in ("x", "y")))
        reference = checked_literal_model_evaluation(record) if legal else None
        if reference is None:
            require(key not in routes, "51 count outside comparable domain")
            continue
        attempt, counted = routes.get(key), comparisons.get(key)
        offers = [c for c in candidates if c["scientific_question"] == key]
        paid = [c for c in contracts.values() if c["scientific_question"] == key]
        if attempt:
            check_literal_route(key, record["before_ref"], reference, attempt, counted)
        answer = counted["values"] if counted else (attempt or {}).get("answer")
        values = compare_slots(reference["values"], answer) if answer is not None else None
        state = attempt["status"] if attempt else "missing_attempt"
        marker, physical = None, None
        if counted:
            require(values["exact"] and digest({k: v for k, v in counted.items() if k not in
                    ("backend", "computation")}) == digest(reference), f"51 wrong batch {key} slot {values['first_wrong']}")
            if counted["backend"] == "factor_kernel":
                c = counted["computation"]
                physical = kernel(c["scope"], c["compiled"], key, event["before_ref"], "count_literals",
                                  reference["compile_inputs"], [lit["bit"] for lit in reference["literals"]])
            else:
                require(counted["computation"] is None, "51 local count claimed native cost")
            chosen, = [r for r in reference["literals"] if r["bit"] == reference["bit"]]
            marker = dict(proof=digest(counted), bit=chosen["bit"], reader=chosen["reader"], value=chosen["value"])
        readers = []
        for o in offers:
            require(o["action"] == cmd, "51 reader changed command")
            if "literal_count" in o:
                require(marker and o["literal_count"] == marker and o["unit"] == "excluded_models"
                        and o["separation"] == reference["separation"], "51 foreign reader")
                readers.append(o["question"])
            if not counted:
                require(not o["ready"] and o["unit"] == "unscored" and o["separation"] is None,
                        "51 failed count received a ranking")
        selected = arb["choice"].get("scientific_question") == key
        require(not selected or marker and arb["choice"]["literal_count"] == marker and cmd == event["action"],
                "51 substituted selected count")
        require(all(c["question"] in readers and c["literal_count"] == marker and cmd == event["action"]
                    for c in paid), "51 unsigned reader")
        result = outcomes.get(key)
        reason = (state if not counted else "no_reader" if not readers else
                  ("selected_not_signed" if selected else "not_selected") if not paid else
                  "missing_receipt" if not result or not result[1] else "settled")
        slots = []
        for lit, counts in zip(reference["literals"], reference["values"]["literals"], strict=True):
            poles = [[int(counts[p][v][0]) for v in ("total", "joint")] for p in ("negative", "positive")]
            slots.append([lit["bit"], lit["reader"], lit["value"], *poles])
        rows.append(dict(problem=digest([record["request"]["premise"], cmd]), version=key, reason=reason,
                         delivered=bool(counted), state=state, readers=sorted(set(readers)), paid=bool(paid),
                         domain=digest(reference["domain"]), slots=slots, rerank=rerank(arb, key) if readers else None,
                         selected=selected, physical=physical, elapsed_ns=(attempt or {}).get("elapsed_ns"),
                         requested_slots=len(reference["literals"]), slot_check=values, marker=marker,
                         distinguished=result[0][1] == "bound_effects_distinguished" if result and result[1] else None))
    require(set(routes) <= {r["version"] for r in rows}, "51 invented request")
    return ("requested" if rows else "no_comparable_literals"), rows


def fraction(value):
    return [value.numerator, value.denominator]


def risk_test(fit, check, hits, threshold):
    """The fitting segment must already contain every class, including eventual failures."""
    require(len(fit) == len(check) and 0 < threshold <= 1
            and all(type(x) is int and x >= 0 for x in fit+check)
            and all(type(i) is int and 0 < i <= len(fit) for i in hits) and len(set(hits)) == len(hits),
            "54 invalid risk domain")
    def mass(counts):
        return Fraction(sum(counts[i-1] for i in hits), sum(counts)) if sum(counts) else None
    a, b = mass(fit), mass(check)
    pooled = mass([x+y for x, y in zip(fit, check, strict=True)])
    eligible = bool(hits and all(fit) and a is not None and b is not None and min(a, b) >= threshold)
    return dict(fit_mass=fraction(a) if a is not None else None, check_mass=fraction(b) if b is not None else None,
                eligible=eligible, risk=fraction(1-pooled) if pooled is not None else None)


def risk_origin(event, check, paid, selected, sources, groups):
    # A standalone offer can establish eligibility before a receipt exists.
    ref = event.get("event_id")
    if ref is None and not (paid or selected or check):
        return "unknown"
    require(isinstance(ref, str) and ref, "54 missing event for a selected or settled risk")
    group = (check.get("coverage") or {}).get("confirmation_group")
    status = origin(ref, group, sources, groups)
    return "repeat" if status == "separate" and ref != group else status


def preimages(event, prior, data, decision, check, prediction, receipt, visits, groups):
    from tests.bench.v14_preimage_evidence import checked_preparation
    arb = decision["task_arbitration"]
    alternatives = (decision.get("goal_producers") or {}).get("alternatives", ())
    requests = {(a["risk_reader"], identity(a["action"])) for a in alternatives if a.get("risk_reader")}
    def risky(o):
        return (o.get("preparation_probe") or {}).get("preimage", {}).get("quantifier") == "probability"
    candidates = [o for o in arb.get("candidates", ()) if risky(o)]
    probes = {o["question"]: o for o in candidates}
    require(len(probes) == len(candidates) and
            all(o["question"] in probes for o in [*decision.get("question_contracts", ()), arb.get("choice", {})]
                if risky(o)), "54 duplicate or orphaned question")
    if not requests and not probes:
        return ("no_risk_reader" if decision.get("goal_probability_version") == 1 else "unobserved_risk"), []
    check_offers({"goal_probability_version": 1}, decision, prediction, event, prior, receipt,
                 visits, groups, {}, None)
    rows = []
    for key, offer in sorted(probes.items()):
        probe = offer["preparation_probe"]
        w = probe["preimage"]
        p, definition = w["preimage"], probe["goal"]["definition"]
        requests.discard((definition, identity(offer["action"])))
        d = p.get("distribution")
        if not d:
            require(not w["control"], "54 unsupported risk admission")
            rows.append(dict(problem=definition, version=key, reason="missing_distribution"))
            continue
        threshold, hits = ratio(w["query"]["threshold"]), p["answer"]["hits"]
        result = risk_test(d["fit"], d["check"], hits, threshold)
        if p["answer"]["mass"] is None:
            result.update(eligible=False, risk=None)
        require(result["eligible"] is w["control"], "54 incorrect risk eligibility")
        paid = [c for c in decision.get("question_contracts", ()) if c["question"] == key]
        require(len(paid) <= 1 and all(c["action"] == event["action"] == offer["action"]
                and c.get("preparation_probe") == probe for c in paid), "54 foreign contract")
        selected = arb.get("choice", {}).get("question") == key
        actual = None
        if paid and key in check.get("goal_preimage_observations", {}):
            answer = checked_preparation(paid[0], check, event, prior, data, {}, {}, {}, receipt)
            if answer and answer[1] in ("preparation_observed", "preparation_absent"):
                actual = answer[1] == "preparation_observed"
        reason = ("selected_not_signed" if selected else "not_selected") if not paid else (
            "unread" if actual is None else "settled")
        scope = identity([definition, d["game"], d["level"], d["context"], d["history"], d["action"]])
        outcomes = identity([{k: g[k] for k in ("frame", "shape", "actions")} for g in d["partition"]])
        sources = sorted(set(w["reads"]) | set(probe["goal"]["reads"]))
        status = risk_origin(event, check, paid, selected, sources, groups)
        rows.append(dict(problem=w["query"]["risk"]["parent"], version=key, definition=definition,
                         risk_scope=scope, outcomes=outcomes, risk_sources=sources, risk_origin=status,
                         reason=reason, fit=d["fit"], check=d["check"], threshold=fraction(threshold),
                         hits=hits, partition=identity(d["partition"]), samples=d["samples"], admitted=w["control"],
                         paid=bool(paid), selected=selected, actual=actual, **result))
    for definition, cmd in sorted(requests):
        rows.append(dict(problem=definition, version=cmd, reason="missing_distribution"))
    return "risk_requested", rows
