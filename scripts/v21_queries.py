"""Reconstruct rejected first instructions and replay only dispatched public readers."""
import argparse
from collections import Counter, defaultdict
from copy import deepcopy
from functools import lru_cache
import json
from math import gcd
from pathlib import Path
import sys

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root / "python/src"), str(root)]

from scripts.check_v13_process import check_command_binding
from scripts.v14_public_prefix import (
    check_event_names, expand_effect_question_lists, ordered_event_paths, public_blob, read_public_check, receipt_boundary,
    temporal_input_protocol,
)
from scripts.v20_target_audit import context, load, require
from scripts.v21_query_roles import QueryRoles, check_role_protocol
from scripts.v21_numeric_history import check_numeric_history, history_version
from scripts.v21_query_endpoints import check_same_command, checked_reentry, evidence_version
from tests.bench.v14_computation_process import digest as wire_hash
from tests.bench.v14_numeric_process import components, digest, integer_program, read_state, scoped_read


def prefix_protocol(first, *others):
    """Legacy captures have no marker. New and legacy records cannot be mixed."""
    key = "prefix_history_version"
    current = key in first
    for record in (first, *others):
        require((key in record) == current and
                (not current or type(record[key]) is int and record[key] == 2),
                "Unsupported or changed experiment history version")
    return current


def check_protocol(session, decision=None, raw=False, *, configured=None):
    # Missing versions are legal only for offline reading of the old protocol.
    key = "unified_cognition_version"
    current = session.get(key)
    from scripts.v21_click_grid import check_grid_protocol
    check_grid_protocol(session, decision)
    check_role_protocol(session)
    numeric_version = history_version(session)
    meter_key = "meter_goal_version"
    if meter_key in session:
        require(type(session[meter_key]) is int and session[meter_key] in (1, 2)
                and session.get("effect_query_version") == 2, "Unsupported meter preparation protocol")
    if key in session or configured is not None:
        require(type(current) is int and current == 1 and
                (configured is None or type(configured) is int and configured == current),
                "Invalid session cognition version")
    endpoint = "endpoint_history_version"
    for record in (session,) if decision is None else (session, decision):
        require((endpoint in record) == (endpoint in session) and
                (endpoint not in record or type(record[endpoint]) is int and record[endpoint] == 1),
                "Unsupported or changed endpoint history version")
    if decision is None:
        temporal_input_protocol(session)
        prefix_protocol(session)
        return
    bounded = temporal_input_protocol(session, decision)
    if bounded:
        for proposal in (decision.get("task_arbitration") or {}).get("candidates", ()):
            if proposal.get("reason") in ("test_history_response", "prepare_history_response"):
                require(proposal["action"]["id"] in range(1, 7), "Isolated command proposed as a history test")
        history = decision.get("history_prediction")
        if history:
            require(history["action"]["id"] in range(1, 7), "History prediction for an isolated command")
    isolated = prefix_protocol(session, decision)
    award = decision.get("experiment_obligation") or {}
    duties = [d for d in award.get("duties", ()) if d.get("obligation") is not None]
    if award.get("obligation") is not None and prefix_protocol(session, award["obligation"]):
        require(any(d["obligation"] == award["obligation"] for d in duties), "Unbound experiment comparison")
    for duty in duties:
        purpose = duty["obligation"]
        if prefix_protocol(session, purpose):
            require(award["action"]["id"] in range(1, 6) and purpose["baseline"]["id"] in range(1, 6),
                    "Seventh command cannot serve an experiment comparison")
    queries = []
    for contract in decision.get("question_contracts") or ():
        for port in (contract.get("program_numeric") or {}).get("ports", ()):
            require(history_version(port["raw"]) == numeric_version, "Changed program numeric history protocol")
        query = contract.get("public_query") or {}
        if query.get("kind") == "prefix_contrast_response":
            prefix_protocol(session, query)
            queries.append(contract["question"])
    if isolated:
        require(len(queries) == len(set(queries)) and sorted(queries) == sorted(d["question"] for d in duties),
                "Missing or repeated experiment comparison")
    expected = current == 1 and not raw and (not session.get("frozen") or session.get("frozen_relation_version") == 1)
    require((key in decision) == (key in session) and type(decision.get(key)) is type(current)
            and decision.get(key) == current and ("query_batch" in decision) == expected,
            "Cognition version or required blocked-query evidence changed")
    if expected:
        batch = decision["query_batch"]
        check_role_protocol(session, batch)
        require((meter_key in session) == (meter_key in batch) and
                (meter_key not in batch or type(batch[meter_key]) is int and batch[meter_key] == session[meter_key]),
                "Meter preparation protocol changed")
        for attempt in decision["query_batch"].get("attempts", ()):
            for binding in attempt["bindings"]:
                for rejected in binding["rejections"]:
                    for effect in (rejected["evidence"] or {}).get("effects", ()):
                        if "search" in effect:
                            require(history_version(effect["contract"]) == numeric_version,
                                    "Changed blocked numeric history protocol")
        require(decision["query_batch"]["transfer"] is (session.get("frozen_relation_version") == 1),
                "Changed target-local query scope")
        require(evidence_version(session) == evidence_version(decision["query_batch"]),
                "Same-command endpoint protocol changed")
        if "effect_query_version" in session:
            require(type(session["effect_query_version"]) is int and session["effect_query_version"] == 2
                    and decision["query_batch"].get("effect_query_version") == 2, "Effect recheck protocol changed")
        else:
            require(decision["query_batch"].get("effect_query_version") != 2, "Undeclared effect recheck")
        key = "click_query_version"
        if key in session:
            require(type(session[key]) is int and session[key] == 1, "Unknown click question protocol")
        active = key in session and not decision["query_batch"]["transfer"] and decision.get("click_binding_domain") is not None
        require((key in decision["query_batch"]) == active, "Lost or invented the click question protocol")


def historical(data):
    """The old file has no per-expression branch evidence. Do not impute it."""
    sequences = defaultdict(list)
    refusals, requests, variants = Counter(), Counter(), Counter()
    seen = set()
    for row in data["checks"]:
        command = tuple(row[k] for k in ("id", "x", "y") if k in row)
        require(row["id"] != 6 or len(command) == 3, "Incomplete historical click")
        key = command, tuple(row["sought"])
        step = row["step"]
        require((key, step) not in seen and row["policy"] and len(set(row["policy"])) == len(row["policy"]),
                "Duplicated historical request")
        seen.add((key, step))
        reason = row["rejected"]
        primary = row["primary"]
        if primary is None:
            require(reason == "missing_target_producer", "No historical binding for refusal")
        else:
            require(primary["step"] == step and primary["id"] == command[0]
                    and primary["reason"] == reason == "competing_measurement_successors"
                    and primary["truth"] == "unknown_truth" and primary["status"] == "unverified"
                    and primary["support"] and all(i < step for i in primary["support"]),
                    "Unconfirmed or future historical producer")
            meters = [f for f in primary["fragments"] if f["family"] == "measurement"]
            motion = [f["expected"] for f in primary["fragments"] if f["family"] == "translation"]
            require(len(meters) == 1 and meters[0]["expected"] == "nothing" and len(motion) == 2
                    and motion[0] == motion[1], "Historical joint refusal lost a required port")
            variants[row["count_variants"]] += 1
        requests[reason] += len(row["policy"])
        refusals[reason] += 1
        sequences[key].append(row)
    require(requests == data["strategies"]["first_rejection"] and
            refusals == data["unique_task_and_action"]["first_rejection"], "Historical denominators changed")
    changes = []
    for (command, sought), rows in sorted(sequences.items()):
        rows.sort(key=lambda r: r["step"])
        require(all(r["policy"] == rows[0]["policy"] for r in rows), "Lost a waiting strategy")
        bound = [r for r in rows if r["primary"]]
        changes.append(dict(command=command, sought=sought, policies=rows[0]["policy"],
                            missing=[r["step"] for r in rows if r["primary"] is None],
                            first_bound=bound[0]["step"] if bound else None,
                            still_unresolved=[r["step"] for r in bound],
                            supports=[r["primary"]["support"] for r in bound],
                            variants=[r["count_variants"] for r in bound]))
    return dict(requests=sum(requests.values()), attempts=sum(refusals.values()), refusals=refusals,
                variants=variants, changes=changes, expression_branches="unavailable", interventions=0)


def continuous(event, prior, response):
    frame = prior["frame"][-1]
    return (receipt_boundary(event, prior, response) == "continuous" and event["action"]["id"] != 7
            and response["state"] == "NOT_FINISHED" and all(
                len(f) == len(frame) and all(len(r) == len(frame[0]) for r in f) for f in response["frame"]))


def read_probe(probe, event, prior, response, *, decision=None, check=None):
    if probe["kind"] == "slot_route":
        from scripts.v21_slot_routes import read_route
        return read_route(probe, event, prior, response)
    if not continuous(event, prior, response):
        return dict(status="interrupted", value=None, excluded=[])
    if probe["kind"] in {"quantity_samples", "pigment", "selection"}:
        from scripts.v21_effect_readers import read_effect
        return read_effect(probe, prior, response)
    if probe["kind"] == "endpoint":
        from scripts.v21_query_endpoints import read_endpoint
        return read_endpoint(probe, decision, check, event, prior, response)
    before, after = prior["frame"][-1], response["frame"][-1]
    if probe["kind"] == "support":
        def visible(frame, support):
            require(support and all(0 <= y < len(frame) and 0 <= x < len(frame[y]) for x, y, _ in support),
                    "Support probe outside its visible domain")
            return all(frame[y][x] == color for x, y, color in support)

        source, target = probe["source"], probe["target"]
        require(visible(before, source) and not visible(before, target) and len(source) == len(target)
                and len({(a-x, b-y, c-z) for (x, y, z), (a, b, c) in zip(source, target)}) == 1
                and all(a[2] == b[2] for a, b in zip(source, target)), "No observable support contrast")
        original, moved = visible(after, source), visible(after, target)
        excluded = ([] if original and not moved else ["persistence"]) + (
            [] if moved and not original else ["displacement"])
        return dict(status="separated" if original != moved else "neither",
                    value=dict(original=original, moved=moved), excluded=excluded)
    require(probe["kind"] == "value", "Unknown quantity experiment")
    scope = probe["binding"]
    alternatives = probe["alternatives"]
    require(len({a["value"] for a in alternatives}) >= 2, "Indistinguishable quantity branches")
    initial = scoped_read(scope, before, components(before))[0]
    actual = scoped_read(scope, after, components(after))[0] if initial == scope["before"] else None
    if actual is None:
        return dict(status="unread", value=None, excluded=[])
    excluded = sorted({p["definition"] for p in alternatives if p["value"] != actual})
    return dict(status="separated" if any(p["value"] == actual for p in alternatives) else "neither",
                value=actual, excluded=excluded)


def verify_quantity(effect, frame, groups, command, previous):
    scope, binding = effect["contract"], effect["binding"]
    require(scope["family"] == effect["family"] and all(
        wire_hash(scope[k]) == wire_hash(binding[k]) for k in ("instance", "before", "capacity", "unit")),
        "Changed quantity role")
    x, state = read_state(scope, frame, groups, command, previous)
    values, seen, gaps = set(), False, set()
    for branch in effect["branches"]:
        expr = branch["expression"]
        require(isinstance(expr["code"], str) and expr["code"].isdecimal()
                and str(int(expr["code"])) == expr["code"]
                and all(isinstance(k, str) for k in expr["ports"])
                and all(isinstance(k, str) and type(v) is int for k, v in expr["guard"]),
                "Malformed scalar expression")
        atoms = [state["features"].get(k) == v if k in state["features"] else None for k, v in expr["guard"]]
        truth = "disproven" if False in atoms else "unknown_truth" if None in atoms else "proven"
        raw = integer_program(int(expr["code"]), iter(expr["ports"]), x, state["slots"])
        valid = raw is not None and raw >= 0 and (scope["capacity"] is None or raw <= scope["capacity"])
        status = "read" if valid else "missing_operand" if raw is None else "outside_domain"
        require(branch["definition"] == digest([scope["instance"], expr]) and branch["applicable"] == truth
                and branch["status"] == status and wire_hash(branch["raw"]) == wire_hash(raw)
                and wire_hash(branch["value"]) == wire_hash(raw if valid else None),
                "Quantity expression, guard or codomain disagrees with the public input")
        if status != "read":
            gaps.add(status)
        if truth == "disproven":
            continue
        seen = True
        if truth != "proven":
            gaps.add("unknown_guard")
        if not valid:
            gaps.add("missing_value")
        elif truth == "proven":
            values.add(raw)
    complete = seen and not ({"unknown_guard", "missing_value"} & gaps)
    if not seen:
        gaps.add("no_expression")
    if len(values) > 1:
        gaps.add("value_conflict")
    require(sorted(effect["gaps"]) == sorted(gaps) and effect["complete"] is complete and
            wire_hash(effect["known_bounds"]) == wire_hash([min(values), max(values)] if values else None) and
            wire_hash(effect["expected"]) == wire_hash(next(iter(values)) if complete and len(values) == 1 else None),
            "Ambiguous quantity was promoted to an exact value")


# These are the materialized signatures of the five public effect readers.
# The use and observation window belong to the invocation, not the signature.
_EFFECT_DIMENSIONS = {
    "translation": ("support", "screen-pixel"),
    "pigment": ("support", "public-color"),
    "selection": ("support", "screen-point"),
    "count": ("members", "discrete-component"),
    "measurement": ("display", "complete-cross-section"),
}


def _meter_source(binding):
    face = binding["face"]
    box = [face["box"][k] for k in ("x", "y", "width", "height")]
    pattern = [box, face["fill"], face["rim"], binding["blank"], binding["from_end"]]
    return dict(pattern=pattern, source=face["source"], calibrated_at=binding["calibrated_at"])


def _check_quantity_dependencies(effect):
    contract, binding, search = effect["contract"], effect["binding"], effect["search"]
    source = contract["source"]
    if effect["family"] == "count":
        exclusions = list(map(_meter_source, source["exclusions"]))
        meters = [] if source["include_displays"] else list(map(_meter_source, contract["meters"]))
        expected = dict(source, exclusions=exclusions, meters=meters)
        dependencies = exclusions + meters
    else:
        expected = _meter_source(source["binding"])
        dependencies = [expected]
    refs = list(dict.fromkeys(m[k] for m in dependencies for k in ("source", "calibrated_at")))
    require(wire_hash(expected) == wire_hash(binding["source"]) and binding["reads"] == refs,
            "Quantity binding changed its calibration or input source")
    events = search["events"]
    require(len(events) == len(set(events)) and type(search["grammar_revision"]) is int
            and search["grammar_revision"] >= 0 and type(search["claims"]) is int
            and search["claims"] >= len(effect["branches"]) and search["cursor"].isdecimal()
            and set(search["obligations"]["missing"]) <= set(events)
            and all(set(row) <= set(events) for row in search["obligations"]["indistinguishable"]),
            "Invalid quantity search scope")
    require(len({row["definition"] for row in effect["branches"]}) == len(effect["branches"]),
            "Repeated quantity expression")
    language = contract.get("language", {})
    required = set(refs) | set(events)
    for branch in effect["branches"]:
        expr = branch["expression"]
        names = [*expr["ports"], *(name for name, _ in expr["guard"])]
        require(all(isinstance(name, str) and not name.startswith("partition-role/")
                    and (not name.startswith("definition-role/") or name in language) for name in names),
                "Quantity expression needs a published definition")
        roles = [language[name] for name in names if name in language]
        require(all(isinstance(role.get("parent"), str) and "members" not in role for role in roles)
                and branch["definitions"] == list(dict.fromkeys(role["parent"] for role in roles))
                and all(set(role["reads"]) <= set(branch["reads"]) for role in roles),
                "Quantity expression lost a role or its provenance")
        required.update(branch["reads"])
    require(sorted(required) == sorted(effect["reads"]), "Quantity search lost a branch or source read")


def _support_unit(support):
    cells = {(x, y): color for x, y, color in support}
    require(cells and len(cells) == len(support), "Empty or repeated support pixel")
    x0, y0 = min(x for x, _ in cells), min(y for _, y in cells)
    unit = 0
    for (x, y), color in cells.items():
        for dx, dy in ((1, 0), (0, 1)):
            if cells.get((x - dx, y - dy)) == color:
                continue
            n = 1
            while cells.get((x + n * dx, y + n * dy)) == color:
                n += 1
            unit = gcd(unit, n)
    reduced = {((x - x0) // unit, (y - y0) // unit, c) for (x, y), c in cells.items()}
    return [x0, y0], unit if len(reduced) * unit**2 == len(cells) else 1


def _effect_channel(effect, frame, action):
    family, binding = effect["family"], effect["binding"]
    if family in ("count", "measurement"):
        require(binding["unit"] == _EFFECT_DIMENSIONS[family][1] and type(binding["before"]) is int
                and binding["before"] >= 0 and isinstance(binding["instance"], str) and binding["instance"],
                "Invalid bound quantity unit or value")
        return family, binding["instance"]
    support = binding["support"]
    require(all(all(type(v) is int for v in (x, y, c)) and 0 <= y < len(frame)
                and 0 <= x < len(frame[y]) and frame[y][x] == c for x, y, c in support),
            "Effect support changed the public before pixels")
    anchor, unit = _support_unit(support)
    origin = binding["click_origin"]
    require(type(binding["relative"]) is bool and (origin is None or action["id"] == 6
            and len(origin) == 2 and all(type(x) is int for x in origin)), "Invalid click role")
    expression = effect["expression"]
    if family == "translation":
        require(wire_hash(binding["before"]) == wire_hash(anchor), "Wrong motion anchor")
        if "delta" in expression:
            trained, bound = expression["trained_unit"], expression["bound_unit"]
            delta = expression["delta"]
            require(set(expression) == {"trained_unit", "bound_unit", "delta"}
                    and type(trained) is int and trained > 0 and type(bound) is int and bound == unit
                    and len(delta) == 2 and all(type(d) is int and (d * bound) % trained == 0 for d in delta)
                    and wire_hash(effect["expected"]) == wire_hash([d * bound // trained for d in delta]),
                    "Motion prediction disagrees with its trained and bound units")
    elif family == "pigment":
        require(type(binding["before"]) is int and binding["before"] == frame[anchor[1]][anchor[0]],
                "Wrong initial pigment")
        if "values" in expression:
            require(type(effect["expected"]) is int and effect["expected"] == expression["values"][-1],
                    "Wrong pigment successor")
    elif family == "selection":
        require(action["id"] == 6 and any([x, y] == [action["x"], action["y"]] for x, y, _ in support)
                and wire_hash(effect["expected"]) == wire_hash(anchor), "Wrong selected public component")
    return family, tuple(anchor)


def _verify_effect(effect, port, frame, groups, action, previous):
    family = effect["family"]
    require(type(effect["port"]) is int and effect["port"] == port and family in _EFFECT_DIMENSIONS,
            "Missing or reordered effect port")
    role, unit = _EFFECT_DIMENSIONS[family]
    signature = dict(name=family, role=role, unit=unit, version=1, comparison="none")
    require(wire_hash(signature) == wire_hash(effect["signature"]), "Wrong dimension signature")
    if effect["binding"] is None:
        require(effect["expected"] is None and effect["complete"] is False and effect["gaps"] == ["missing_binding"]
                and effect["reads"] == [] and effect["branches"] == []
                and not ({"contract", "expression", "rows", "search", "known_bounds"} & effect.keys()),
                "Unbound effect credited as a reading")
        return None
    channel = _effect_channel(effect, frame, action)
    if "search" in effect:
        require(family in ("count", "measurement") and "expression" not in effect and "rows" not in effect,
                "Unexpected scalar reader")
        _check_quantity_dependencies(effect)
        verify_quantity(effect, frame, groups, action, previous)
        return channel
    expression, rows, expected = effect["expression"], effect["rows"], effect["expected"]
    require(effect["branches"] == [] and "contract" not in effect and "known_bounds" not in effect,
            "Unsupported alternative effect representation")
    if "program" in expression:
        width = 2 if family == "translation" else 1
        require(set(expression) == {"program"} and rows
                and all(len(row) == width and all(type(x) is int for x in row) for row in rows),
                "Invalid typed output rows")
        fixed = rows[0] if width == 2 else rows[0][0]
        require(wire_hash(expected) == wire_hash(fixed if len(rows) == 1 else None),
                "Typed effect projection changed its output")
    else:
        require(rows is None and expected is not None and
                (family == "translation" and "delta" in expression or
                 family in ("selection", "pigment") and set(expression) == {"values"} or
                 family in ("translation", "pigment") and set(expression) == {"selectors"}),
                "Missing primitive or typed effect expression")
    require(effect["complete"] is True and effect["gaps"] == (["value_conflict"] if rows and len(rows) > 1 else []),
            "Changed effect completeness or ambiguity")
    return channel


def _typed_joint(effects, joint):
    rows = joint["rows"]
    images = [r["row"] for r in rows]
    widths = [2 if e["family"] == "translation" else 1 for e in effects]
    require(set(joint) == {"rows", "complete", "gap", "definition", "scope", "revision"}
            and len(rows) > 1 and all(len(row) == sum(widths) for row in images)
            and all(set(r) == {"row", "event", "before", "binding"} for r in rows)
            and images == sorted(images) and joint["revision"] == digest([joint["scope"], images])
            and joint["definition"] and joint["complete"] is all(e["complete"] for e in effects),
            "Incorrect joint output revision or completeness")
    start = 0
    for effect, width in zip(effects, widths):
        values = list(dict.fromkeys(tuple(row[start:start + width]) for row in images))
        require(wire_hash([list(v) for v in values]) == wire_hash(effect["rows"]),
                "Joint alternatives do not recover the individual projections")
        start += width
    return {r[k] for r in rows for k in ("event", "before")}


def _check_joint(evidence, channels):
    effects, joint = evidence["effects"], evidence["joint"]
    opened = [e for e in effects if e["expected"] is None]
    rows, gap = [], None
    if evidence["reason"] in ("unresolved_joint_output", "unresolved_joint_role_equality"):
        gap = evidence["reason"]
    elif None in channels:
        gap = "missing_binding"
    elif not effects:
        gap = "no_effect"
    elif len(set(channels)) != len(channels):
        gap = "duplicate_channel"
    elif any(len(effect.get("rows") or []) > 1 for effect in effects):
        require(joint["gap"] == "joint_conflict", "Lost correlated joint alternatives")
        return _typed_joint(effects, joint)
    elif len(opened) > 1:
        gap = "unlinked_successors"
    elif not opened:
        rows.append(dict(values=[e["expected"] for e in effects]))
    else:
        port = opened[0]["port"]
        for i, branch in enumerate(opened[0]["branches"], 1):
            if branch["applicable"] == "proven" and branch["value"] is not None:
                values = [branch["value"] if e["port"] == port else e["expected"] for e in effects]
                rows.append(dict(port=port, branch=i, values=values))
    expected = dict(rows=rows, complete=bool(rows) and all(e["complete"] for e in effects), gap=gap)
    require(wire_hash(joint) == wire_hash(expected), "Joint dimensions changed rows, source branch, gap or completeness")
    return set()


def verify_dimension_evidence(rejection, frame, groups, action, previous, before):
    """Replay one V21 rejection from its permitted input and frozen port material."""
    try:
        return _verify_dimension_evidence(rejection, frame, groups, action, previous, before)
    except (KeyError, TypeError, IndexError, AttributeError, StopIteration) as exc:
        raise ValueError("Malformed dimension evidence") from exc


def _verify_dimension_evidence(rejection, frame, groups, action, previous, before):
    e = rejection["evidence"]
    if e is None:
        require(rejection["reason"] in ("local_counterexample", "competing_channels", "unknown_channels",
                                       "withdrawn_role"), "Lost rejected dimension evidence")
        return
    command = [action["id"], action.get("x", -1), action.get("y", -1)]
    require(e["before_ref"] == before and e["window"] == "final" and e["use"] == "exact"
            and isinstance(e["rule"], str) and e["rule"] and isinstance(e["references"], list)
            and wire_hash(e["command"]) == wire_hash(command),
            "Wrong dimension invocation")
    reason = e["reason"]
    unassessed = rejection["reason"] in ("channel_mismatch", "unverified_projection")
    require((reason in ("published_joint_effects", "unverified_competing_binding") if unassessed else
             reason == rejection["reason"]), "Rejection does not match its evaluation")
    refutations = {"resource_precondition", "observed_color_precondition", "selection_already_matches",
                   "joint_role_placement", "entry_colors_out_of_scope", "learned_condition_false"}
    unresolved = {"click_role_unproved", "incomplete_effect_binding", "unresolved_joint_output",
                  "unresolved_joint_role_equality", "competing_measurement_successors", "resource_interaction_scope",
                  "unobserved_destination", "unverified_competing_binding", "measurement_interaction_unproved",
                  "unresolved_condition", "learned_condition_unknown", "competing_joint_outputs"}
    truth = "proven" if reason == "published_joint_effects" else "disproven" if reason in refutations else "unknown_truth"
    require(e["truth"] == truth and (truth != "unknown_truth" or reason in unresolved),
            "Changed rejected evaluation truth")
    channels = [_verify_effect(effect, port, frame, groups, action, previous)
                for port, effect in enumerate(e["effects"], 1)]
    require((None in channels) == (reason in ("click_role_unproved", "incomplete_effect_binding")),
            "Missing port and rejection reason disagree")
    if reason == "competing_measurement_successors":
        require(any(f["family"] in ("measurement", "count") and f["expected"] is None for f in e["effects"]),
                "Quantity refusal lost its unresolved port")
    if reason == "click_role_unproved":
        require(action["id"] == 6 and all(c is None for c in channels), "Invalid click refusal")
    reads = _check_joint(e, channels) | {before}
    gaps = list(dict.fromkeys(gap for effect in e["effects"] for gap in effect["gaps"]))
    if e["joint"]["gap"] is not None:
        gaps.append(e["joint"]["gap"])
    for effect in e["effects"]:
        reads.update(effect["reads"])
    # Training events are explicit in observed rule names. Other rule IDs are
    # opaque and the original protocol allows one additional training source.
    observed = e["rule"].startswith("observed-e-")
    if observed:
        reads.add(e["rule"].removeprefix("observed-"))
    declared = set(e["reads"])
    require(e["gaps"] == gaps and e["reads"] == sorted(declared) and reads <= declared
            and len(declared - reads) <= int(not observed), "Incorrect dimension gaps or dependencies")


def outcome_status(observations, acquired):
    if any(o["status"] == "separated" for o in observations):
        return "separated"
    if any(o["status"] == "neither" for o in observations):
        return "neither"
    if any(o["status"] == "observed" for o in observations):
        return "observed"
    return "producer_observed" if not observations and acquired else "unresolved"


def request_outcome(row, action, observations, producer):
    binding, = (b for b in row["bindings"] if b["action"] == action)
    local = [o for o in observations if o["id"] in binding["readers"]]
    if "duties" in binding:
        from scripts.v21_effect_readers import settle_effects
        return settle_effects(row, binding, local, outcome_status)
    sought = row["request"].get("layout", {}).get("relations")
    acquired = producer and any(not sought or p["relations"] == sought for p in [producer, *producer["domains"]])
    return dict(id=row["id"], readers=binding["readers"], status=outcome_status(local, acquired))


def matches_effect(probe, effect):
    binding = effect["binding"]
    if not binding:
        return False
    if probe["kind"] == "support" and effect["family"] == "translation" and effect["expected"]:
        dx, dy = effect["expected"]
        return (probe["source"] == binding["support"] and probe["target"] ==
                [[x + dx, y + dy, c] for x, y, c in binding["support"]])
    if probe["kind"] in ("value", "quantity_samples") and "contract" in effect:
        scope = effect["contract"]
        return (all(probe["binding"][k] == scope[k] for k in
                    ("family", "instance", "unit", "capacity", "source", "before"))
                and probe["alternatives"] == [dict(definition=a["definition"], value=a["value"])
                                              for a in effect["branches"]
                                              if a["applicable"] == "proven" and a["value"] is not None])
    return False


def verify_batch(decision, check, event, prior, response, heads=None, local=None, *, service=None, slot_sources=None, receipt=None):
    if "query_branch_storage" in decision or "query_field_storage" in decision:
        from scripts.v14_public_prefix import expand_query_branches
        decision = expand_query_branches(decision)
    batch = decision["query_batch"]
    version = batch.get("effect_query_version", 0)
    require(type(version) is int and version in (0, 1, 2) and ("effect_query_version" in batch) == bool(version),
            "Unsupported effect query protocol")
    prior_heads = {}
    before, action = event["before_ref"], event["action"]
    require(decision["unified_cognition_version"] == 1 and event["completion"] == "confirmed"
            and before == batch["before"] == decision["before_ref"] and context(prior) == batch["context"]
            and action == decision["action"] == check["action"] and check["event_ref"] == event["event_id"]
            and batch["changed"] is (batch["without"]["action"] != action), "Changed query prefix or command")
    frame = prior["frame"][-1]
    groups = None
    from scripts.v21_click_queries import check_click_queries
    check_click_queries(batch, action, frame)
    roles = QueryRoles(batch)
    attempts = {a["id"]: a for a in batch["attempts"]}
    require(len(attempts) == len(batch["attempts"]), "Repeated evaluation")
    for key, row in attempts.items():
        require(key == digest(row["request"]) and row["before"] == before and row["consumers"]
                and row["request"]["level"] == prior["levels_completed"] and row["version"] ==
                wire_hash(dict(context=batch["context"], bindings=row["bindings"], reason=row["reason"])),
                "Invalid question identity or input version")
        if heads is not None:
            old = heads.get(key)
            require(not old or not old.get("slot_refuted"), "Repeated a refuted slot route")
            change = ("first" if not old else "blocker_changed" if old["reason"] != row["reason"] else
                      "inputs_changed" if old["version"] != row["version"] else "unchanged")
            require(row["attempt"] == (old["attempt"] + 1 if old else 1) and
                    row["previous"] == (old["before"] if old else None) and row["change"] == change,
                    "Broken query predecessor")
            due = None
            if row["reason"] != "ready":
                due = old["pending_since"] if old else None
                if due is None and row["reason"] == "missing_target_producer":
                    due = before
            require(row["pending_since"] == due, "Unverified second chance")
            prior_heads[key] = old or {}
            heads[key] = dict(row, resolved=dict((old or {}).get("resolved", {})),
                              tried=dict((old or {}).get("tried", {})),
                              effect_answers=dict((old or {}).get("effect_answers", {})))
        for b in row["bindings"]:
            require(b["action"]["id"] in prior["available_actions"] and
                    (b["reason"] != "missing_target_producer" or not b["producers"]),
                    "Missing-producer claim disagrees with binding")
            if local is not None:
                require(set(b["reads"]) <= local, "Transferred qualification or future read")
            for raw in b["rejections"]:
                rejected = roles.restore(raw)
                e = rejected["evidence"]
                require(rejected["key"] in b["producers"] and
                        (e is None or set(e["reads"]) <= set(b["reads"])), "Incorrect dimension dependencies")
                if groups is None and e and any("search" in effect for effect in e["effects"]):
                    groups = components(frame)
                for effect in (e or {}).get("effects", ()):
                    if "search" in effect:
                        check_numeric_history(effect["contract"], event, receipt, command=b["action"])
                verify_dimension_evidence(rejected, frame, groups, b["action"], prior["action_input"]["id"], before)
    roles.finish()
    from scripts.v21_effect_readers import pending_meter_goals
    meter_goals = pending_meter_goals(batch, decision, event, prior, receipt)
    readers = {r["id"]: r for r in batch["readers"]}
    require(len(readers) == len(batch["readers"]) and all(k == wire_hash(dict(
        before=before, action=r["action"], probe=r["probe"])) for k, r in readers.items()), "Reader digest changed")
    for row in attempts.values():
        for b in row["bindings"]:
            original = checked_reentry(row, b, batch, readers, prior_heads.get(row["id"], {}),
                                        decision.get("task_arbitration", {}).get("candidates", ()))
            if version:
                from scripts.v21_effect_readers import verify_binding
                goals = meter_goals if row["request"]["use"] == "local_effect" else ()
                verify_binding(b, batch, prior, readers, prior_heads.get(row["id"], {}), goals=goals)
                if "duties" in b:
                    continue
            else:
                require("duties" not in b and not any("plan" in r for r in b["rejections"]),
                        "Effect query protocol was removed")
            effects = [f for r in b["rejections"] if r["evidence"] and r["reason"] in
                       {"competing_measurement_successors", "unresolved_joint_output"}
                       for f in r["evidence"]["effects"]]
            for key in b["readers"]:
                reader = readers[key]
                if "frontier" in reader["probe"]:
                    from scripts.v21_role_scale import verify_frontier
                    verify_frontier(row, original, reader, prior, local, receipt, digest)
                    continue
                if reader["probe"]["kind"] == "slot_route":
                    from scripts.v21_slot_routes import verify_route
                    verify_route(row, b, reader, batch, prior, slot_sources, local)
                    continue
                if reader["probe"]["kind"] == "endpoint":
                    from scripts.v21_query_endpoints import verify_source
                    verify_source(row, original, reader, batch, decision.get("task_arbitration", {}).get("candidates", ()))
                    continue
                require(reader["action"] == b["action"] and any(
                    matches_effect(reader["probe"], f) for f in effects), "Reader not derived from its rejected port")
    contracts = {c["question"]: c for c in decision["question_contracts"] if c["reason"] == "probe_blocked_query"}
    arbitration = decision["query_arbitration"] if batch["transfer"] else decision["task_arbitration"]
    if batch["transfer"]:
        choice = decision["target_revalidation"]["choice"]
        require(all(arbitration["choice"][k] == v for k, v in choice.items()), "Changed target experiment")
    from tests.bench.check_real_public import frozen_history_priority, frozen_offer_ranking
    offered = [p for p in arbitration["candidates"] if p["ready"]]
    ranking = set(arbitration.get("ranking_ready", arbitration["ready"]))
    priority = frozen_history_priority(arbitration)
    for remove in (False, True):
        eligible = [p for p in offered if not remove or p["reason"] != "probe_blocked_query"]
        questions = {p["question"] for p in eligible}
        in_round = ranking & questions or questions
        if not remove:
            actual_round = in_round
        winner, _, _ = frozen_offer_ranking(
            eligible, in_round, arbitration["service_index"], priority=priority & questions,
            compatible=arbitration.get("service_vote_version") == 1, arbitration=arbitration)
        if remove:
            from scripts.v21_source_routes import alternative
            winner = alternative(arbitration, "query", winner)
        claimed = batch["without"] if remove else arbitration["choice"]
        require(all(winner[k] == claimed[k] for k in ("question", "action")),
                "Cannot reproduce action with and without blocked queries")
    require(action == arbitration["choice"]["action"], "Experiment command was replaced")
    candidates = [p for p in arbitration["candidates"] if p["reason"] == "probe_blocked_query"]
    require(len(candidates) == len(batch["proposals"]) and
            len({wire_hash(p["action"]) for p in candidates}) == len(candidates),
            "Missing or duplicated blocked-query proposal")
    require(any(o["question"] == batch["without"]["question"] and o["action"] == batch["without"]["action"]
                and o["reason"] != "probe_blocked_query" for o in arbitration["candidates"]),
            "Unknown no-query alternative")
    statuses = {}
    expected = []
    for p, offer in zip(batch["proposals"], candidates, strict=True):
        question = p["question"]
        subject = offer["subject"][-1]
        require(offer["source"] == "relation" and offer["control"] is False and offer["action"] == p["action"]
                and offer["question"] == question and p["selected"] is (question == arbitration["choice"]["question"])
                and p["served"] is (question in arbitration["served"] and p["action"] == action)
                and subject["before"] == before and subject["requests"] == p["requests"]
                and subject["readers"] == p["readers"] and subject["scope"] == digest(p["requests"])
                and p["requests"] == sorted(set(p["requests"])) and p["readers"] == sorted(set(p["readers"])),
                "Blocked-query proposal differs from arbitration")
        require(p["served"] is (question in contracts) and p["requests"] and all(
            k in attempts and any(b["action"] == p["action"] for b in attempts[k]["bindings"])
            for k in p["requests"]), "Wrong service for query")
        requested = {r for key in p["requests"] for b in attempts[key]["bindings"]
                     if b["action"] == p["action"] for r in b["readers"]}
        require(p["readers"] == sorted(requested), "Incomplete query reader union")
        reopened = [key for key in p["requests"] if attempts[key]["pending_since"] and any(
            b["readers"] and b["action"] == p["action"] for b in attempts[key]["bindings"])]
        require(subject["reopened"] == reopened, "Experiment took another question's turn")
        if service is not None:
            service.append(dict(question=question, action=p["action"], ready=offer["ready"],
                                in_round=offer["ready"] and question in actual_round, reopened=bool(reopened),
                                served=p["served"], selected=p["selected"]))
        if not p["served"]:
            continue
        c = contracts[question]
        require(action == p["action"] == c["action"] and c["subject"][-1]["requests"] == p["requests"]
                and c["subject"][-1]["readers"] == p["readers"] and question not in statuses,
                "Probe served on another command or twice")
        observations = []
        for key in p["readers"]:
            require(readers[key]["action"] == action and any(key in b["readers"] for q in p["requests"]
                    for b in attempts[q]["bindings"] if b["action"] == action), "Unbound reader")
            observations.append(dict(id=key, **read_probe(
                readers[key]["probe"], event, prior, response, decision=decision, check=check)))
        producer = (check["public_relation_feedback"] or {}).get("producer") if continuous(event, prior, response) else None
        outcomes = [request_outcome(attempts[k], action, observations, producer) for k in p["requests"]]
        status = outcome_status(observations, any(o["status"] == "producer_observed" for o in outcomes))
        if any("complete" in o for o in outcomes):
            if any(o["status"] in ("unresolved", "partial") for o in outcomes):
                status = "partial" if any(o["status"] != "unresolved" for o in outcomes) else "unresolved"
            elif status == "unresolved":
                status = "observed"
        expected.append(dict(question=question, requests=p["requests"], event=event["event_id"],
                             observations=observations, outcomes=outcomes, status=status))
        for outcome in outcomes:
            if heads is not None and "checks" in outcome and continuous(event, prior, response):
                state = heads[outcome["id"]]
                binding, = (b for b in state["bindings"] if b["action"] == action)
                for trial in outcome["checks"]:
                    duty = binding["duties"][trial["duty"] - 1]
                    state["tried"][duty["attempt"]] = event["event_id"]
                    if trial["verdict"] != "unread":
                        state["resolved"][duty["key"]] = event["event_id"]
                        if version == 2:
                            record = dict(key=duty["key"], event=event["event_id"],
                                          value=trial["value"], verdict=trial["verdict"])
                            state["effect_answers"][duty["key"]] = dict(record, seal=wire_hash(record))
                state["pending_since"] = None if outcome["complete"] else state["pending_since"] or before
            elif heads is not None and outcome["status"] in ("separated", "neither"):
                heads[outcome["id"]]["pending_since"] = None
                if any(r["id"] in outcome["readers"] and readers[r["id"]]["probe"]["kind"] == "slot_route"
                       and "route" in r["excluded"] for r in observations):
                    heads[outcome["id"]]["slot_refuted"] = True
        statuses[question] = ("pending" if status in ("unresolved", "partial") else "resolved", status)
    require(statuses.keys() == contracts.keys() and wire_hash(expected) == wire_hash(check["query_results"]),
            "Query settlement differs from original public observations")
    check_same_command(decision, check, event, prior, response, continuous(event, prior, response),
                       attempts, readers, heads)
    # Remove just the contradicted proof, even if this receipt also
    # clears the short-lived blocked-query predecessor table.
    if slot_sources:
        from scripts.v21_slot_routes import retire_routes
        retire_routes(slot_sources, readers, expected)
    if heads is not None and not continuous(event, prior, response):
        heads.clear()
    return statuses


def prefix_events(public, prefix):
    """Pin the audit to a previously verified ledger while a live solver keeps appending."""
    paths = ordered_event_paths(public)[:len(prefix)]
    require(len(paths) == len(prefix), "Incomplete public prefix")
    events = []
    for path, row in zip(paths, prefix, strict=True):
        event = load(path)
        require(path.stem == event["event_id"] == row["event"] and event["sequence"] == row["sequence"]
                and event["response_blob"] == row["response"] and event["command_ref"] == row["command"],
                "Query audit and window audit disagree on the receipt prefix")
        events.append(event)
    return events


def _query_receipts(public):
    """Reuse only decoding of the same two predecessor bodies inside one command."""
    @lru_cache(maxsize=2)
    def decode(raw):
        data = json.loads(raw)
        frames = data.get("frame") if isinstance(data, dict) else None
        if (type(frames) is list and all(type(frame) is list and all(
                type(row) is list and all(type(cell) is int for cell in row) for row in frame) for frame in frames)):
            data["frame"] = None
            return data, frames
        return data, None

    def receipt(ref):
        row = load(public / "events" / (ref + ".json"))
        # Reopen every event and check its referenced blob's exact bytes each
        # time. A changed event or corrupt body cannot hit by receipt identity.
        template, frames = decode(public_blob(public, row["response_blob"]))
        response = deepcopy(template)
        if frames is not None:
            response["frame"] = [[line.copy() for line in frame] for frame in frames]
        return row, response

    return receipt


def audit(public, *, prefix=None):
    session = load(public / "learning/session.json")
    check_protocol(session, configured=1)
    from scripts.v21_slot_routes import observe_outcome, prior_routes
    slot_sources = prior_routes(public, session)

    heads, local, trace, isolated = {}, set(), [], {}
    prior = previous = previous_event = None
    events = (sorted((load(p) for p in (public / "events").glob("*.json")), key=lambda e: e["sequence"])
              if prefix is None else prefix_events(public, prefix))
    for event in events:
        check_event_names(event)
        ref = event["event_id"]
        require(event["before_ref"] == previous and ref not in local and event["completion"] == "confirmed",
                "Duplicate or disconnected event")
        response = json.loads(public_blob(public, event["response_blob"]))
        reopen = check_command_binding(public, event, response["game_id"], reopen=True,
                                       previous=(previous_event, prior) if previous_event else None)
        previous_event = event
        action = event["action"]
        reply = response["action_input"]
        require(reply["id"] == action["id"] and (reply["id"] != 6 or all(
            action[k] == reply["data"][k] for k in ("x", "y"))), "Incorrect command echo")
        if not action["id"]:
            heads.clear()
        else:
            name = event["command_ref"] + ".json"
            frozen, decision_digest = reopen(public, event)
            require(decision_digest == event["dispatch"]["decision_sha256"], "Changed dispatch or observation")
            decision = expand_effect_question_lists(public, frozen)
            del frozen
            check = read_public_check(public, name, revision_headers=True)
            if "query_batch" not in decision:
                prediction = load(public / "predictions" / name, event["dispatch"]["prediction_sha256"])
                raw = "verify_public_parameter_in_isolated_cognitive_scope" in prediction.get("assumptions", ())
                check_protocol(session, decision, raw)
                if raw:
                    isolated[ref] = action
                if not continuous(event, prior, response):
                    heads.clear()
                local.add(ref)
                previous, prior = ref, response
                continue
            check_protocol(session, decision)
            service = [] if prefix is not None else None
            receipt = _query_receipts(public)
            statuses = verify_batch(decision, check, event, prior, response, heads, local, service=service,
                                    slot_sources=slot_sources, receipt=receipt)
            outcome = (check.get("public_relation_feedback") or {}).get("public_outcome")
            if outcome:
                observe_outcome(slot_sources, outcome, event, receipt)
            batch = decision["query_batch"]
            for q in check["question_settlement"]["questions"]:
                if q["question"] in statuses:
                    require(statuses.pop(q["question"]) == (q["status"], q["reason"]), "Wrong service outcome")
            require(not statuses, "Lost a probe settlement")
            trace.append(dict(event=ref, action=action, changed=batch["changed"], without=batch["without"]["action"],
                              attempts=[dict(id=a["id"], use=a["request"]["use"], attempt=a["attempt"],
                                             consumers=len(a["consumers"]), reason=a["reason"], change=a["change"],
                                             action=a["request"].get("action", a["request"].get("layout", {})).get("id"))
                                        for a in batch["attempts"]],
                              proposals=len(batch["proposals"]), selected=sum(p["selected"] for p in batch["proposals"]),
                              answers=check["query_results"], levels=response["levels_completed"]))
            if prefix is not None:
                arbitration = decision["query_arbitration"] if batch["transfer"] else decision["task_arbitration"]
                trace[-1].update(primary=arbitration["choice"]["reason"], service=service,
                                 served=sum(p["served"] for p in batch["proposals"]))
        local.add(ref)
        previous, prior = ref, response
    require(events, "No confirmed events")
    return dict(**({"isolated_dispatches": isolated} if prefix is not None else {}),
                actions=len(trace), proposals=sum(r["proposals"] for r in trace),
                selected=sum(r["selected"] for r in trace), changed=sum(r["changed"] for r in trace),
                results=Counter(q["status"] for r in trace for q in r["answers"]), trace=trace)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.path) if args.path.is_dir() else historical(load(args.path)), indent=2))
