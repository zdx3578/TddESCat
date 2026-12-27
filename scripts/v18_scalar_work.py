"""Replay the bounded arithmetic work of one ordinary ranking.

The independent public effect audit verifies frozen numeric scopes. Here a
matching scope can identify a declared use. Other candidates only establish
arithmetic work, never adoption or causal credit.
"""
from collections import defaultdict
from itertools import chain, repeat
from math import isfinite
import re

from tests.bench.v14_numeric_process import components, digest, integer_program, read_state


def require(condition, message):
    if not condition:
        raise ValueError(message)


def natural(value):
    return type(value) is int and value >= 0


def scalar_columns(code, ports):
    """Observe the independent interpreter's reads, including implicit x."""
    require(isinstance(code, str) and re.fullmatch(r"0|[1-9][0-9]{0,38}", code) and
            int(code).bit_length() <= 128 and isinstance(ports, (list, tuple)) and len(ports) <= 32 and
            all(isinstance(p, str) for p in ports) and sum(len(p.encode()) for p in ports) <= 1024,
            "Invalid or out-of-budget scalar program")
    names = []

    def inputs():
        for name in chain(ports, repeat("")):
            names.append(name)
            yield name

    integer_program(int(code), inputs(), 0, {})
    return tuple(names)


def replay_scalar(code, ports, values):
    names = scalar_columns(code, ports)
    require(isinstance(values, (tuple, list)) and len(names) == len(values),
            "Wrong number of scalar reads")
    slots = {}
    for name, value in zip(names, values):
        require((value is None or type(value) is int and -(1 << 63) <= value < (1 << 63))
                and slots.setdefault(name, value) == value, "Changed or non-integer scalar input")
    return integer_program(int(code), iter(ports), slots.get(""), slots)


def check_scalar_stream(rows, version=1):
    """Replay every lookup from the start of this call, without a warm cache."""
    require(isinstance(rows, list) and len(rows) <= 512, "Unbounded scalar work")
    require(type(version) is int and version in (1, 2), "Unsupported arithmetic equivalence")
    first, verified = {}, set()
    projection = evaluation = maintenance = last = 0
    for i, row in enumerate(rows, 1):
        code, ports, values = row["code"], row["ports"], row["values"]
        result = replay_scalar(code, ports, values)
        require(row["result"] == (None if result is None else str(result)),
                "Scalar work recorded a clipped, missing or incorrect raw result")
        key = (code, tuple(ports), tuple(values)) if version == 1 else (code, tuple(values))
        source = row["source"]
        require((source is None or natural(source)) and source == first.get(key),
                "Scalar work did not use its first identical ordered input")
        checked = False
        if version == 2:
            checked = source is not None and rows[source-1]["ports"] != ports and code not in verified
            require(row.get("checked") is checked, "Missing or invented cross-port verification")
            if checked:
                verified.add(code)
        first.setdefault(key, i)
        start, lookup, value, stop = (row[k] for k in ("start_ns", "lookup_ns", "value_ns", "stop_ns"))
        require(all(natural(t) for t in (start, lookup, value, stop)) and
                last <= start <= lookup <= value <= stop and (source is None or checked or lookup == value),
                "Scalar work intervals overlap or a lookup charged another evaluation")
        projection += lookup - start
        evaluation += value - lookup
        maintenance += stop - value
        last = stop
    return dict(requests=len(rows), evaluations=len(first), hits=len(rows)-len(first),
                projection_ns=projection, evaluation_ns=evaluation, maintenance_ns=maintenance,
                wall_ns=projection+evaluation+maintenance)


def checked_attempts(row):
    groups = row.get("attempts")
    require(isinstance(groups, list), "Missing declaration groups")
    fields = {"active", "dormant", "withdrawn", "protected", "attempted", "programs", "aliases"}
    seen = set()
    for g in groups:
        require(isinstance(g, dict) and set(g) in (fields | {"version"}, fields | {"version", "demand"})
                and isinstance(g["version"], str) and re.fullmatch(r"mechanism-[0-9a-f]{64}", g["version"])
                and g["version"] not in seen and all(natural(g[k]) for k in fields)
                and g["attempted"] == g["active"] + g["dormant"] + g["withdrawn"]
                and g["protected"] <= g["active"] + g["withdrawn"]
                and g["aliases"] <= max(0, g["active"] - 1)
                and (not (g["protected"] or g["aliases"] or g["dormant"]) or g["programs"])
                and (not g["dormant"] or g["active"]),
                "Invalid attempted declaration group")
        if "demand" in g:
            from tddesc_tools.generation_diagnosis import inspect_branch
            inspect_branch(g)
        seen.add(g["version"])
    p = row.get("projection", {})
    a = row.get("meter_activation", {})
    live = [g for g in groups if g["active"]]
    require(sum(g["active"] for g in live) == row["total"]
            and sum(g["programs"] for g in live) == p.get("programs", 0)
            and sum(g["aliases"] for g in live) == p.get("aliases", 0)
            and all(sum(g[k] for g in groups) == a.get(k, 0) for k in ("dormant", "protected"))
            and (not a or a["version"] == 3 and sum(g["attempted"] for g in groups) == a["before_filter"]),
            "Live and attempted projection groups disagree")


def check_scalar_summary(work, totals):
    """Bounded rows are replayed. Beyond the sample only accounting identities are checkable."""
    require(natural(work["bypassed"]) and all(natural(work[k]) and totals[k] == work[k]
                                             for k in ("requests", "evaluations", "hits")),
            "Unverified scalar work totals")
    if work["version"] == 1:
        return {}
    physical, projection = work["physical"], work["projection"]
    require(all(natural(physical[k]) for k in ("calls", "unshared", "reused", "aliases", "checks", "saved", "evaluations"))
            and physical["calls"] == totals["requests"] + work["bypassed"]
            and physical["unshared"] <= work["bypassed"]
            and physical["checks"] <= physical["aliases"] <= physical["reused"]
            and physical["saved"] == physical["reused"] - physical["checks"]
            and physical["evaluations"] + physical["saved"] == physical["calls"]
            and totals["hits"] <= physical["reused"] <= totals["hits"] + work["bypassed"] - physical["unshared"]
            and totals["evaluations"] + physical["checks"] + physical["unshared"] <= physical["evaluations"],
            "Scalar arithmetic accounting is inconsistent")
    checks = sum(r["checked"] for r in work["rows"])
    aliases = sum(r["source"] is not None and r["ports"] != work["rows"][r["source"]-1]["ports"]
                  for r in work["rows"])
    for field, observed in (("checks", checks), ("aliases", aliases)):
        require(observed <= physical[field] <= observed + physical["reused"] - totals["hits"],
                "Scalar reuse diverged from replayed rows")
    require(all(natural(projection[k]) for k in ("requests", "covered", "templates", "verified", "rejected", "reused"))
            and projection["verified"] + projection["rejected"] <= projection["templates"] <= projection["requests"]
            and projection["verified"] + projection["reused"] == projection["covered"] <= projection["requests"],
            "Meter projection accounting is inconsistent")
    frame_fields = {"inputs", "scans", "meter_reads", "meter_reuses"}
    if frame_fields.intersection(projection):
        require(frame_fields <= projection.keys() and all(natural(projection[k]) for k in frame_fields)
                and projection["scans"] <= projection["inputs"] <= projection["requests"]
                and bool(projection["scans"]) == bool(projection["inputs"])
                and (not projection["meter_reads"] or projection["scans"] > 0)
                and projection["meter_reuses"] <= (projection["inputs"] - projection["scans"]) * projection["meter_reads"],
                "Frame and meter input accounting is inconsistent")
    route = ("recheck_components" if projection["rejected"] else
             "verified_projection" if projection["reused"] else "no_repeated_projection")
    require(work["route"] == route, "Meter reuse did not follow its verification")
    for row in work["competition"]:
        require(all(natural(row[k]) for k in ("expanded", "total", "deferred", "disputed"))
                and row["expanded"] + row["deferred"] == row["total"]
                and row["disputed"] <= row["expanded"] and bool(row["expanded"]) == bool(row["disputed"]),
                "Competition expansion lost declarations")
        if "attempts" in row:
            checked_attempts(row)
        if "meter_activation" in row:
            a = row["meter_activation"]
            fields = {"version", "ports", "candidates", "protected", "dormant", "before_filter"}
            if isinstance(a, dict) and a.get("version") in (2, 3):
                fields.update(("mixed", "prefiltered"))
            require(isinstance(a, dict) and set(a) == fields and all(natural(v) for v in a.values())
                    and a["version"] in (1, 2, 3) and a.get("mixed", 0) <= a["dormant"]
                    and a.get("prefiltered", 0) <= a["dormant"] and not a.get("prefiltered", 0) % 2
                    and a["dormant"] + a["protected"] == a["candidates"]
                    and (a["version"] == 3 and "attempts" in row or a["version"] != 3
                         and a["before_filter"] == row["total"] + a["dormant"])
                    and (a["candidates"] == 0 or a["ports"] > 0 and (a["version"] == 3 or "projection" in row))
                    and (a["version"] != 3 or not projection["rejected"] or not a["dormant"])
                    and (a["dormant"] == 0 or row["total"] > 0),
                    "Unbalanced meter activation counts")
        if "projection" in row:
            plan = row["projection"]
            fields = {"version", "programs", "transferred", "refinements", "verified", "aliases", "usage", "bodies"}
            require(isinstance(plan, dict), "Declaration projection must be a record")
            if plan.get("version") == 2:
                fields.update(("reuses", "reused_rows"))
            hits, rows = plan.get("reuses", 0), plan.get("reused_rows", 0)
            require(set(plan) == fields and all(natural(v) for k, v in plan.items() if k != "usage")
                and plan["version"] in (1, 2) and 2 * hits <= rows <= hits * plan["verified"] and
                isinstance(plan["usage"], list) and len(plan["usage"]) == 4 and all(map(natural, plan["usage"])) and
                sum(plan["usage"]) == plan["programs"] > 0 and plan["transferred"] <= plan["programs"] and
                plan["refinements"] <= 2 * (plan["programs"] - plan["transferred"]) and
                2 * plan["programs"] <= plan["verified"] and 0 < plan["bodies"] <= row["total"] and
                plan["aliases"] + plan["bodies"] == row["total"] and plan["aliases"] < 2 * (plan["verified"] + rows),
                "Declaration projection lost aliases, verification or program lineage")
    return dict(physical=physical, projection=projection, route=route, competition=work["competition"],
                replayed=totals["requests"])


def action_key(action):
    return action["id"], action.get("x", -1), action.get("y", -1)


def ranked_repeat_command(decision, prior, confirmation_history):
    """Reconstruct a required repeat from the preceding prefix, even if it lost arbitration."""
    from tests.bench.check_effect_confirmation import (
        boundary, changed, dispatch_confirmation_window, independent_observation, legal, next_question,
    )

    offers = [c for c in (decision.get("task_arbitration") or {}).get("candidates", ())
              if c["source"] == "repeat_confirmation"]
    require(len(offers) == 1 and confirmation_history is not None,
            "Incomplete ordinary scalar ranking before goal binding")
    offer = offers[0]
    receipt, decision_at, check_at = confirmation_history
    last = decision["before_ref"]
    subject = offer.get("subject")
    require(isinstance(subject, list) and len(subject) == 3, "Missing repeat subject")
    if subject[2] == "revisit":
        from scripts.v21_revisit_proofs import ranked_revisit
        return ranked_revisit(offer, last, prior, confirmation_history, digest)
    group = check_at(last).get("repeat_confirmation") or {}
    require(group.get("schema_version") == 2 and group["status"] == "pending"
            and group["remaining"] == 1 and group["last_event"] == last and group["question"] is not None,
            "No open sequential confirmation before scalar ranking")
    origin, action = group["origin"], group["action"]
    subject = [origin, group["question"], "sequential"]
    require(group["group"] == origin and offer["reason"] == "confirm_changed_action"
            and offer["control"] is False and offer["contrast"] is True and offer["action"] == action
            and legal(offer["action"], prior)
            and set(action) == {"id", "x", "y"} and action["id"] == 6 and legal(action, prior)
            and offer["subject"] == subject and offer["question"] == digest(["repeat_confirmation", subject]),
            "Changed repeat confirmation candidate")
    refs = [origin, *group["receipts"]]
    require(len(set(refs)) == len(refs) and refs[-1] == last and group["confirmed_repeats"] == len(refs)-1,
            "Stale repeat confirmation chain")
    observations = []
    for i, ref in enumerate(refs):
        event, after = receipt(ref)
        before_ref = event["before_ref"]
        _, before = receipt(before_ref)
        issued = decision_at(ref)
        require(event["event_id"] == ref and event["completion"] == "confirmed" and event["action"] == action
                and before_ref == (refs[i-1] if i else group["before_ref"]) and issued["action"] == action
                and issued["before_ref"] == before_ref and legal(action, before) and legal(action, after)
                and boundary(before, after) is None, "Repeat confirmation crossed its public domain")
        plan = issued.get("repeat_confirmation")
        if not i:
            visible = changed(before, after)
            require(plan is None and group["trigger"] == ("public_change" if visible else "controlled_absence")
                    and (visible or (issued.get("effect_comparison") or {}).get("stage") == "one_condition"),
                    "Unlicensed repeat confirmation origin")
            window = dispatch_confirmation_window(issued, before, after)
        else:
            require(plan and plan["origin"] == origin and plan["group"] == origin and plan["ordinal"] == i
                    and plan["mode"] == "sequential" and plan["action"] == action and plan["before_ref"] == before_ref
                    and plan["question"] == next_question(observations), "Repeat confirmation lost its previous question")
        observations.append(independent_observation(before, after, window))
        require(next_question(observations) is not None, "Repeat confirmation had already closed")
    require(after == prior and group["question"] == next_question(observations),
            "Wrong repeat confirmation response or question")
    return action_key(action)


def unprojected_click(reason, experimental):
    if reason in ("uncovered", "click_role_unproved"):
        return True
    # MechanismPrediction joins the sorted, distinct refusals of all
    # applicable models only when none supplies support. "uncovered"
    # (no model) and positive or disputed supports cannot occur in a join.
    if not experimental or not isinstance(reason, str):
        return False
    refusals = reason.split(",")
    negative = {"click_role_unproved", "read_output_binding", "incomplete_effect_binding",
                "unresolved_joint_output", "unresolved_joint_role_equality", "competing_measurement_successors",
                "resource_precondition", "observed_color_precondition", "selection_already_matches",
                "joint_role_placement", "resource_interaction_scope", "unobserved_destination",
                "entry_colors_out_of_scope", "unverified_competing_binding", "measurement_interaction_unproved",
                "unresolved_condition", "learned_condition_false", "learned_condition_unknown",
                "shared_resource_binding_unproved"}
    return refusals == sorted(set(refusals)) and set(refusals) <= negative


def checked_late_goal_commands(decision, prior, ordinary, extra, verified_goal_bindings, *,
                               confirmation_history=None, verified_effect_bindings=(), verified_operational=None):
    """Public goals are bound after scalar ranking. Only admit additional,
    unselected probes after independent source, menu and branch validation."""
    if not extra:
        return []
    require(prior is not None and 6 in prior["available_actions"]
            and (verified_goal_bindings or verified_effect_bindings)
            and verified_goal_bindings == decision.get("public_goal_bindings"),
            "Unverified public goal outside scalar ranking")
    bound = {action_key(r["action"]): r for r in verified_goal_bindings}
    # bind_effect_command! runs after bind_public_goal_commands!. An
    # unselected experimental probe has no control or scalar credit.
    experiments = defaultdict(list)
    for question, (op, action) in verified_effect_bindings:
        experiments[action_key(action)].append(dict(question=question, operation=op))
    require(len(bound) == len(verified_goal_bindings)
            and all(k[0] == 6 and (k in experiments or k in bound and
                                   (bound[k]["goals"] or bound[k]["continuation"])) for k in extra),
            "Spurious late goal command")
    # Reconstruct the complete visible shortlist before attributing any
    # difference to a late binding. A missing ordinary vote remains an error.
    frame = prior["frame"][-1]
    visible = set()
    groups = components(frame)
    for _, cells in groups:
        xs, ys = zip(*cells)
        cx, cy = min(xs) + max(xs), min(ys) + max(ys)
        x, y = min(cells, key=lambda p: ((2*p[0]-cx)**2 + (2*p[1]-cy)**2, *p))
        visible.add((6, x, y))
    menu = {(i, -1, -1) for i in prior["available_actions"] if i != 6}
    count = decision["coordinate_domain"]["visible_candidates"]
    # The ranking also includes the exact command of an open repeat.
    # Its historical point need not be a center in the changed frame.
    expected = visible | menu
    pending = False
    if confirmation_history is not None:
        receipt, _, check_at = confirmation_history
        last = decision["before_ref"]
        previous = receipt(last)[0]["action"]
        if previous["id"] == 6 and action_key(previous) not in expected:
            group = check_at(last).get("repeat_confirmation") or {}
            pending = group.get("schema_version") == 2 and group["status"] == "pending"
    if verified_operational is not None:
        from scripts.v22_ranking import verified_ranking
        offered = any(p["source"] == "repeat_confirmation" and p["action"]["id"] == 6
                      for p in decision["task_arbitration"]["candidates"])
        repeat = ranked_repeat_command(decision, prior, confirmation_history) if pending or offered else None
        expected, expected_count = verified_ranking(decision, verified_operational, groups, menu, repeat)
    else:
        if pending or ordinary - expected:
            expected.add(ranked_repeat_command(decision, prior, confirmation_history))
        expected_count = len(visible)
    require(natural(count) and count == expected_count and ordinary == expected,
            "Incomplete ordinary scalar ranking before goal binding")
    additions = []
    for candidate in decision["candidates"]:
        action = candidate["action"]
        key = action_key(action)
        if key not in extra:
            continue
        _, x, y = key
        require(set(action) == {"id", "x", "y"} and all(natural(i) for i in key)
                and x < 64 and y < 64 and y < len(frame) and x < len(frame[y])
                and unprojected_click(candidate["reason"], key in experiments)
                and not candidate["projected_sources"]
                and not candidate["projection_conflicts"] and not candidate["relation_reads"],
                "Late goal command lacks a legal, unqualified current coordinate")
        pigment, cells = next((color, cells) for color, cells in groups if (x, y) in cells)
        # The exact public coordinate is legal here. A component identity,
        # effect or control grant cannot be transported by position alone.
        binding = bound.get(key, dict(goals=[], continuation=None))
        additions.append(dict(action=action, before=decision["before_ref"], level=prior["levels_completed"],
                              goals=binding["goals"], continuation=binding["continuation"],
                              pigment=pigment, component_size=len(cells), role="unselected_probe",
                              refusal=candidate["reason"], object_continuity=None, authorization=None))
        if key in experiments:
            additions[-1]["experiments"] = experiments[key]
    return additions


def checked_scalar_work(decision, prediction, event, version, *, prior=None, previous_action=None, ledger=False,
                        verified_goal_bindings=(), confirmation_history=None, verified_effect_bindings=(),
                        verified_operational=None):
    supplement = decision.get("scalar_supplement")
    require(("scalar_supplement" in decision) == ledger, "Unversioned or missing supplement outcome")
    if not ledger:
        return check_stage(decision, prediction, event, version, prior=prior, previous_action=previous_action)
    require(version == 2, "Wrong scalar ledger protocol")
    selected = action_key(event["action"])
    ranking = decision["scalar_work"]
    ordinary = {tuple(c["action"]) for c in ranking["competition"]}
    candidates = [action_key(c["action"]) for c in decision["candidates"]]
    extra = set(candidates) - ordinary - {selected}
    additions = checked_late_goal_commands(decision, prior, ordinary, extra, verified_goal_bindings,
                                           confirmation_history=confirmation_history,
                                           verified_effect_bindings=verified_effect_bindings,
                                           verified_operational=verified_operational)
    require(len(candidates) == len(set(candidates)) and selected in candidates
            and (supplement is not None) == (selected not in ordinary)
            and set(candidates) == ordinary | {selected} | extra, "Missing or spurious scalar candidate")
    for stage in [ranking] + ([] if supplement is None else [supplement["work"]]):
        for vote in stage["competition"]:
            require("attempts" in vote, "Missing frozen group inventory")
            from tddesc_tools.generation_diagnosis import verify_forecast_version
            for group in vote["attempts"]:
                verify_forecast_version(group, decision)
            require(all(("demand" in g) == (decision.get("count_branch_demand_version") == 1)
                        for g in vote["attempts"]), "Missing or unversioned generation inventory")
    result = check_stage(decision, prediction, event, version, prior=prior, previous_action=previous_action)
    if additions:
        result["late_goal_commands"] = additions
    result["supplement"] = None
    if supplement is not None:
        work = supplement["work"]
        # OnlineDriver starts prediction before binding the arbitrated command.
        # Only this phase contains selected_scalar_supplement!, including compilation.
        binding = decision["timing_seconds"].get("action_binding_and_prediction")
        require(type(binding) in (float, int) and isfinite(binding) and binding >= 0
                and set(supplement) == {"work", "elapsed_ns"} and natural(supplement["elapsed_ns"])
                and supplement["elapsed_ns"] <= round(1e9 * binding) + 1
                and [tuple(v["action"]) for v in work["competition"]] == [selected],
                "Supplement does not belong to the arbitrated choice")
        replacement = dict(decision, scalar_work=work, candidates=[dict(action=event["action"])],
                           timing_seconds=dict(action_ranking=supplement["elapsed_ns"] / 1e9))
        result["supplement"] = dict(elapsed_ns=supplement["elapsed_ns"],
                                    **check_stage(replacement, prediction, event, version, prior=prior,
                                                  previous_action=previous_action))
    return result


def check_stage(decision, prediction, event, version, *, prior, previous_action):
    require(type(version) is int and version in (0, 1, 2), "Unsupported scalar work protocol")
    if not version:
        require("scalar_work" not in decision, "Unversioned scalar work")
        return None
    work = decision.get("scalar_work")
    require(isinstance(work, dict) and type(work.get("version")) is int and work["version"] == version and
            work["before"] == decision["before_ref"] == event["before_ref"] and
            decision["action"] == event["action"], "Scalar work missing or from a different ranking")
    rows = work["rows"]
    totals = check_scalar_stream(rows, version)
    summary = check_scalar_summary(work, totals)
    elapsed = decision["timing_seconds"]["action_ranking"]
    require(type(elapsed) in (float, int) and isfinite(elapsed) and elapsed >= 0 and
            totals["wall_ns"] <= round(elapsed*1e9)+1 and
            (not rows or rows[-1]["stop_ns"]-rows[0]["start_ns"] <= round(elapsed*1e9)+1),
            "Scalar work exceeded its enclosing ranking")
    candidates = {action_key(c["action"]) for c in decision["candidates"]}
    if version == 2:
        compared = [tuple(r["action"]) for r in work["competition"]]
        require(len(compared) == len(set(compared)) and set(compared) <= candidates,
                "Competition work refers to a different ranking")
    selected = action_key(event["action"])
    observed = defaultdict(list)
    for i, row in enumerate(rows, 1):
        action = row["action"]
        require(isinstance(action, list) and all(type(n) is int for n in action) and tuple(action) in candidates and
                (version != 2 or tuple(action) in compared) and natural(row["port"]) and row["port"] > 0 and
                re.fullmatch(r"mechanism-[0-9a-f]{64}", row["version"]) and
                re.fullmatch(r"(?:count|measurement)-[0-9a-f]{64}", row["channel"]) and
                (row["capacity"] is None or natural(row["capacity"])), "Unbound scalar ranking candidate")
        if tuple(action) == selected:
            observed[row["version"], row["port"], row["channel"], row["code"], tuple(row["ports"])].append(i)
    bound, queries = set(), set()
    groups = None
    scopes, matches = {}, {}
    for claim in decision.get("effect_declarations") or ():
        expression = claim.get("expression")
        scope = claim.get("numeric_scope")
        if (prior is None or not scope or not isinstance(expression, dict) or "kind" in expression or
                "code" not in expression or claim.get("open_owner") or claim.get("output_reads")):
            continue
        key = (claim["definition_version"], claim["port"], claim["channel"],
               expression["code"], tuple(expression["ports"]))
        if key not in observed:
            continue
        reading = prediction["predicted_values"]["numeric-scope-"+scope]
        require(scope == digest(list(key[:3])) and
                key[2] == reading["family"]+"-"+reading["instance"] and
                claim["action"] == event["action"] and claim["before_ref"] == work["before"] and
                claim["window"] == "final" and claim["phase"] == -1, "Scalar read changed its public owner")
        if scope not in scopes:
            frame = prior["frame"][-1]
            if groups is None:
                groups = components(frame)
            scopes[scope] = read_state(reading, frame, groups, event["action"], previous_action)
        primary, state = scopes[scope]
        if key not in matches:
            reads = [state["slots"].get(name) if name else primary for name in scalar_columns(*key[3:])]
            capacity = reading["capacity"]
            positions = [i for i in observed[key]
                         if rows[i-1]["values"] == reads and rows[i-1]["capacity"] == capacity]
            require(positions, "Scalar input projection disagrees with the public numeric scope")
            raw = rows[positions[0]-1]["result"]
            value = None if raw is None else int(raw)
            if value is not None and (value < 0 or capacity is not None and value > capacity):
                value = None
            matches[key] = positions, value
        positions, value = matches[key]
        require(claim["value"] == value, "Scalar result changed at the frozen local bound")
        # A missing, clipped or ambiguous reading cannot identify a specific
        # physical call. It still contributes to the checked arithmetic stream.
        if primary is None or value is None or len(positions) != 1:
            continue
        bound.add(positions[0])
        queries.add(claim["query_ref"])
    sources = [rows[i-1]["source"] for i in bound if rows[i-1]["source"] is not None]
    return dict(version=version, **totals, **summary, bypassed=work["bypassed"], bound_requests=len(bound),
                bound_hits=len(sources), paired_bound_hits=sum(i in bound for i in sources),
                declared_queries=len(queries))
