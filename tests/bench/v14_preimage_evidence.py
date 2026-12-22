"""Reconstruct a preparation at the original decision and at its confirmed receipt."""
from collections import Counter, defaultdict

from tests.bench.v14_computation_process import action_key, frame_identity, response_context
from tests.bench.v14_numeric_process import shape

PROVEN = "proven"
REFUTED = "disproven"
UNKNOWN = "unknown_truth"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def joint_result(target, rows):
    missing = not target
    for wanted in target:
        found = [r["value"] for r in rows if r["interface"] == wanted["interface"] and r["operand"] == wanted["operand"]]
        if not found or any(v != found[0] for v in found):
            missing = True
        elif found[0] != wanted["value"]:
            return REFUTED
    return UNKNOWN if missing else PROVEN


def typed_definition(q):
    expression = q.get("expression")
    definition = expression.get("definition") if isinstance(expression, dict) else None
    return definition.get("stable_id") if isinstance(definition, dict) else None


def check_preimage(witness, goal, action, declarations):
    target = goal["preparation"]
    p = witness["preimage"]
    answer = p["answer"]
    require(witness["query"] == target and witness["quantifier"] == target.get("quantifier", "guaranteed"),
            "Goal preimage changed its target or quantifier")
    readings = p["readings"]
    contracts = p["contracts"]
    if target["kind"] == "joint_effect_values":
        require(len(contracts) == len(readings) and [w["version"] for w in contracts] == p["projections"],
                "Typed preimage lost an original successor")
        for w, result in zip(contracts, readings):
            require(w["action"] == action and w["gate"] == PROVEN and w["reads"] and
                    result == joint_result(target["rows"], w["rows"]), "Typed world changed its joint output or action")
            for r in w["rows"]:
                require(any(q.get("open_owner") == w["rule"] and q["definition_version"] == w["version"]
                            and q["action"] == action and q["port"] == r["port"] and q["operand"] == r["operand"]
                            and typed_definition(q) == r["interface"]
                            and q["value"] == r["value"] and q.get("holds") is True and q["guard"] == PROVEN
                            for q in declarations.values()), "Typed successor used an undeclared output")
        original = {q["open_owner"] for q in declarations.values() if q.get("open_owner") and q["guard"] != REFUTED}
        require(original <= {w["rule"] for w in contracts} | set(p["open"]),
                "Possible alternative disappeared from the preimage")
    require(len(readings) == len(p["projections"]) and set(readings) <= {PROVEN, REFUTED, UNKNOWN},
            "Goal preimage changed its successor domain")
    partitions = [{i for i, v in enumerate(readings, 1) if v == state} for state in (PROVEN, REFUTED, UNKNOWN)]
    require(partitions == [set(answer[k]) for k in ("hits", "misses", "unresolved")],
            "Goal preimage changed its three-valued partition")
    hits, misses, unresolved = partitions
    closed = not p["open"] and not unresolved
    possible = PROVEN if hits else REFUTED if closed else UNKNOWN
    guaranteed = REFUTED if misses or closed and not readings else PROVEN if closed else UNKNOWN
    require((possible, guaranteed) == (answer["possible"], answer["guaranteed"]),
            "Goal preimage promoted a possible or incomplete outcome to control")
    mass, threshold = answer["mass"], target.get("threshold")
    if "distribution" in p:
        from scripts.v21_goal_probability import evaluate
        approved = evaluate(witness, hits, closed)
        if witness["quantifier"] != "probability":
            require(witness["quantifier"] in ("possible", "guaranteed"), "Invalid distribution quantifier")
            approved = witness["quantifier"] == "guaranteed" and guaranteed == PROVEN
        require(witness["control"] is approved and (approved or possible == PROVEN),
                "Unqualified probability or guarantee")
        return
    if mass is not None:
        weights = p.get("weights")
        require(closed and weights is not None and len(weights) == len(readings) and
                all(isinstance(v, (int, float)) and 0 <= v <= 1 for v in weights) and
                abs(sum(weights)-1) < 1e-12 and abs(sum(weights[i-1] for i in hits)-mass) < 1e-12,
                "Goal probability did not use a normalized original distribution")
    probability = UNKNOWN if mass is None or threshold is None else PROVEN if mass >= threshold else REFUTED
    require(answer["probability"] == probability and answer["threshold"] == threshold,
            "Goal preimage changed its declared threshold")
    quantifier = witness["quantifier"]
    require(quantifier in ("possible", "guaranteed", "probability") and
            witness["control"] is (quantifier != "possible" and answer[quantifier] == PROVEN)
            and (witness["control"] or possible == PROVEN), "Unqualified goal control or experiment")


def typed_observations(check, declarations, facts, question_effects):
    worlds = defaultdict(list)
    for result in check.get("effect_query_checks", ()):
        ref = result["query_ref"]
        q = declarations[ref]
        definition = typed_definition(q)
        qualified = (definition and q.get("open_owner") and q.get("holds") is True
                     and result["status"] in ("supported", "refuted"))
        actual = result.get("typed_observation")
        if not qualified:
            require(actual is None, "Unqualified effect reported a typed goal observation")
            continue
        expected = dict(interface=definition, operand=q["operand"], value=result["raw_value"], model=q["open_owner"],
                        port=q["port"], query=ref, status=result["status"])
        require(actual == expected, "Typed observation changed its original model, operand, definition or value")
        status = (facts.get(ref) or {}).get("status", question_effects.get(ref))
        if status != result["status"]:
            return None
        worlds[expected["model"]].append(expected)
    return worlds


def checked_preparation(c, check, event, prior, response, declarations, facts, question_effects, receipt=None, *,
                        bounded=False):
    from scripts.v14_public_prefix import continuous_history
    from scripts.v14_public_validation import program_guard_truth, receipt_boundary, semantic_digest
    from tests.bench.v14_construction_process import components

    probe = c["preparation_probe"]
    goal, witness = probe["goal"], probe["preimage"]
    target, op = goal["preparation"], probe["operation"]
    action = event["action"]
    require(c["source"] == "public_goal" and c["subject"] == [goal["definition"], op,
            [action["id"], action.get("x", -1), action.get("y", -1)]] and
            op == ("regress_public_goal" if witness["control"] else "observe_goal_preimage") and c["reason"] == op,
            "Preparation was attached to another original question")
    check_preimage(witness, goal, action, declarations)
    reading = check["goal_preimage_observations"][c["question"]]
    before, frame = prior["frame"][-1], response["frame"][-1]
    window = receipt_boundary(event, prior, response)
    if window == "continuous":
        window = "observed" if [len(r) for r in before] == [len(r) for r in frame] else "changed_global_extent"
    require(reading["scope"] == goal["definition"] and reading["event"] == event["event_id"] and
            reading["action"] == action and reading["window"] == "this_receipt" and
            reading["binding_window"] == dict(reason=window, readable=window == "observed", index=len(response["frame"])-1)
            and reading["terminal"] == response["state"] and reading["observed_advance"] ==
            (response["state"] == "WIN" or response["levels_completed"] > prior["levels_completed"]),
            "Preparation feedback changed its public receipt or phase")
    result = None
    kind = target["kind"]
    if window == "observed":
        if kind == "joint_effect_values":
            worlds = typed_observations(check, declarations, facts, question_effects)
            if worlds is None:
                return None
            answers = [joint_result(target["rows"], rows) for rows in worlds.values()]
            result = True if PROVEN in answers else False if answers and all(v == REFUTED for v in answers) else None
        elif kind == "joint_public_rows":
            values = [frame[y][x] == v if 0 <= y < len(frame) and 0 <= x < len(frame[y]) else None
                      for x, y, v in target["rows"]]
            result = False if False in values else True if values and None not in values else None
        elif kind == "observed_context":
            result = response_context(response) == target["context"]
        elif kind in ("role_output", "solid_rectangle", "interface_query", "template_membership"):
            owners, groups, _ = components(frame, False)
            if kind == "solid_rectangle":
                x, y, u, v = target["box"]
                result = (target["color"], {(a,b) for a in range(x,u+1) for b in range(y,v+1)}) in groups
            elif kind == "role_output":
                result = any({(x,y,ink) for x,y in cells} == set(map(tuple,target["role"])) for ink,cells in groups)
            else:
                names = [semantic_digest(shape(ink,cells)) for ink,cells in groups]
                adjacent = {tuple(sorted((names[i],names[j]))) for (x,y),i in owners.items()
                            for cell in ((x+1,y),(x,y+1)) if (j:=owners.get(cell)) is not None and i!=j}
                history = None
                if (target.get("query") or {}).get("kind") == "history_cell" and (h := reading.get("history")) is not None:
                    if receipt is None:
                        return None
                    require(type(h["width"]) is int and h["width"] >= 1 and type(h["receipts"]) is bool and
                            h["definition"] == semantic_digest(["public_pre_action_suffix",response_context(response),
                            h["width"],h["receipts"]]), "Preparation history changed its original scope")
                    ref, values, reads = event["event_id"], [], []
                    for _ in range(h["width"]):
                        entry, raw = receipt(ref)
                        prev = entry["before_ref"]
                        if not prev or (not continuous_history(entry,receipt(prev)[1],raw) if bounded else
                                        receipt_boundary(entry,receipt(prev)[1],raw) != "continuous"):
                            break
                        value = action_key(entry["action"])
                        if h["receipts"]:
                            value = [value,semantic_digest([response_context(raw),[frame_identity(f) for f in raw["frame"][:-1]]])]
                        reads.append(ref)
                        values.append(value)
                        ref = prev
                    require(h["value"] == values[::-1] and h["reads"] == reads[::-1],
                            "Preparation history differs from the ordered original receipts")
                    if not bounded:
                        history = h
                    elif values:
                        # Program conditions freeze a hash of the JSON array.
                        # The public settlement retains the underlying array.
                        history = dict(h, value=semantic_digest(values[::-1]))
                previous=action["id"] if not bounded or continuous_history(event,prior,response) else None
                if bounded and goal["goal_action"]["id"]==7:
                    previous=history=None
                result = program_guard_truth(target, dict(counts=Counter(names),adjacent=list(map(list,adjacent)),
                                                          previous_action=previous,history=history))

        else:
            require(kind == "admissible_contact", "Unknown preparation query")
    status = ("requires_contact_rebinding" if window == "observed" and kind == "admissible_contact" else
              "preparation_observed" if result is True else "preparation_absent" if result is False else "preparation_unknown")
    require(reading["query_status"] == status, "Preparation answer differs from the original public reading")
    if result is None:
        return "pending", "awaiting_preparation_read"
    return ("resolved" if result or op == "observe_goal_preimage" else "pending"), status
