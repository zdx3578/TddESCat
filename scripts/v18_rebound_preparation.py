"""Independently bind the paired arm of a confounded public omission experiment."""

import json

from tests.bench.v14_computation_process import action_key, response_context
from tests.bench.v14_numeric_process import components


def rebound_ports(candidates, writer, writer_ref, written, consumed, inputs):
    """A bijection between the declared output ports and observed role inputs."""
    ports = []
    for candidate in candidates:
        output = candidate["output_port"]
        if candidate["writer"] != writer or type(output) is not int or not 1 <= output <= len(written):
            return None
        readers = [edge["input_port"] for edge in inputs if edge["usage"] == "observed_input"
                   and edge["kind"] == "role_support" and edge["writer_event"] == writer_ref
                   and all(edge[k] == candidate[k] for k in ("writer", "output_port", "producer", "relation"))]
        if len(readers) != 1 or type(readers[0]) is not int or not 1 <= readers[0] <= len(consumed):
            return None
        source, target = written[output-1], consumed[readers[0]-1]
        if (not source["before"] or not source["after"] or source["after"] != target["before"]
                or not target["after"]):
            return None
        ports.append(dict(output_port=output, input_port=readers[0]))
    if not ports or any(len({p[k] for p in ports}) != len(ports) for k in ("output_port", "input_port")):
        return None
    return ports


def rebound_matches(reference, actual, requested, linked):
    def local(effect):
        return tuple(effect[k] for k in ("family", "before", "after", "values"))
    result = []
    for index in requested:
        matches = [i for i, item in enumerate(actual, 1) if local(item) == local(reference[index-1])]
        result.append(matches[0] if len(matches) == 1 and linked(index, matches[0]) else 0)
    return result


def check_local_pixels(effect, before, after):
    for field, raw in (("before", before), ("after", after)):
        frame = raw["frame"][-1]
        for x, y, color in effect[field]:
            if (not 0 <= y < len(frame) or not 0 <= x < len(frame[y]) or frame[y][x] != color):
                raise ValueError("Rebound port changed the original public pixels")
    if effect["family"] == "translation":
        dx, dy = effect["values"]
        if sorted([x+dx, y+dy, v] for x,y,v in effect["before"]) != sorted(effect["after"]):
            raise ValueError("Rebound translation disagrees with the two observed supports")


def check_rebinding(trial, written, ports, source, prior):
    """The original support and its four-neighbour boundary must be unchanged."""
    before, current = source["frame"][-1], prior["frame"][-1]
    if (len(before) != len(current) or any(len(a) != len(b) for a,b in zip(before, current))
            or set(source["available_actions"]) != set(prior["available_actions"])):
        raise ValueError("Rebound preparation changed the source extent or legal menu")
    protected = set()
    groups = set(components(current))
    for pair in ports:
        original = written[pair["output_port"]-1]
        cells = original["before"]
        if ((cells[0][2], frozenset((x,y) for x,y,_ in cells)) not in groups
                or not all(pixel[2] == cells[0][2] for pixel in cells)):
            raise ValueError("Rebound writer no longer has the same complete input role")
        for x,y,_ in cells + original["after"]:
            protected.update(((x,y), (x-1,y), (x+1,y), (x,y-1), (x,y+1)))
    expected = {(x,y,old,new) for y,(a,b) in enumerate(zip(before,current))
                for x,(old,new) in enumerate(zip(a,b)) if old != new}
    controls = trial["uncontrolled"]
    observed = [(x,y,old,new) for y,start,stop,old,new in controls["pixel_spans"] for x in range(start,stop+1)]
    if (not expected or len(observed) != len(expected) or set(observed) != expected
            or any((x,y) in protected for x,y,_,_ in expected)
            or controls["observed_before"] != trial["source_event"]
            or controls["prepared_before"] != trial["before"]
            or controls["available_added"] or controls["available_removed"]):
        raise ValueError("Rebound preparation lost a confounding difference or changed a protected neighbour")


def visit_key(trial, ports, action, consumer, a, b):
    from scripts.v14_public_validation import semantic_digest
    written = a["evidence"]["effects"]
    consumed = b["evidence"]["effects"]
    values = [semantic_digest([written[p["output_port"]-1]["before"], written[p["output_port"]-1]["after"],
                               consumed[p["input_port"]-1]["after"]]) for p in ports]
    return (a["public_relation_feedback"]["attempt"], tuple(action_key(action)), tuple(action_key(consumer)),
            tuple(sorted(values)))


def rebound_family(attempt, prefix, condition, written, consumed):
    from scripts.v14_public_validation import semantic_digest

    def signature(effect):
        return [effect[k] for k in ("family", "before", "after", "values")]

    bindings = sorted(semantic_digest([signature(written[p["output_port"]-1]),
                                       signature(consumed[p["input_port"]-1])]) for p in condition["ports"])
    return semantic_digest(["rebound-family-v1", attempt, prefix, action_key(condition["producer"]),
                            action_key(condition["consumer"]), bindings])


def rebound_difference(spans):
    points = {}
    for y, start, end, old, new in spans:
        if end < start or old == new:
            raise ValueError("Invalid external pixel span")
        for x in range(start, end+1):
            if (x, y) in points:
                raise ValueError("Repeated external pixel")
            points[x, y] = old, new
    if not points:
        raise ValueError("An unisolated variation needs a nonempty difference")
    return sorted((*point, *colors) for point, colors in points.items())


def rebound_contrast(old, current, single_used):
    """A strict subrelation, or one changed result on the same input."""
    if not current:
        return None
    if set(current) < set(old):
        return "smaller_uncontrolled"
    if single_used:
        return None
    before = {(x, y, a): b for x, y, a, b in old}
    after = {(x, y, a): b for x, y, a, b in current}
    if before.keys() == after.keys() and sum(before[k] != after[k] for k in before) == 1:
        return "single_change"
    return None


def rebound_bindings(condition):
    return [[p["output_port"], p["input_port"]] for p in condition["ports"]]


def matches_by_binding(bindings, ports):
    if len(set(map(tuple, bindings))) != len(bindings):
        raise ValueError("Repeated binding in parent experiment")
    return sorted(key for key, i in zip(bindings, ports, strict=True) if i)


def refinement_query(family, condition, source, event, seen, scopes, access, check_at):
    from scripts.v14_public_validation import semantic_digest
    from scripts.v18_rebound_index import spans

    receipt = access["receipt"]
    cells = rebound_difference(condition["rebound"]["uncontrolled"]["pixel_spans"])
    difference = semantic_digest(cells)
    key = dict(version=1, family=family, difference=difference)
    history = [r for r in seen if r[:2] == ("observation", family)]
    if not history:
        return dict(key, question="initial", parent=None)
    if ("tested", family, difference) in seen:
        return None
    _, _, sequence, raw = max(history, key=lambda r: r[2])
    parent = json.loads(raw)
    if (sequence >= event["sequence"] or parent["outcome"] not in ("rebound_repeated", "rebound_mismatch")
            or parent["first"] != condition["first"] or parent["second"] != condition["second"]
            or sorted(parent["bindings"]) != sorted(rebound_bindings(condition))
            or parent["origin"] == condition["origin"] or parent["origin"] in scopes or parent["context"] in scopes):
        return None
    # Independently reconstruct the parent difference from the original
    # frames. Neither the current candidate nor an event label supplies it.
    terminal, _ = receipt(parent["event"])
    producer, _ = receipt(parent["preparation"])
    _, previous = receipt(parent["before"])
    refs = [parent["preparation"]] if parent["phase"] == "producer" else [parent["preparation"], parent["event"]]
    if any((access["decision_at"](ref).get("public_relation_task") or {}).get("intent") == "test_rebound_omission"
           for ref in refs):
        return None
    if (terminal["sequence"] != sequence or producer["before_ref"] != parent["before"]
            or producer["action"] != condition["producer"] or response_context(previous) != parent["origin"]
            or terminal["action"] != condition[parent["phase"]]
            or parent["phase"] == "consumer" and terminal["before_ref"] != parent["preparation"]
            or [check_at(r)["public_relation_feedback"]["confirmation_group"] for r in refs] != parent["groups"]):
        raise ValueError("Refined experiment detached from the confirmed parent")
    old = rebound_difference(spans(source["frame"][-1], previous["frame"][-1], set()))
    if semantic_digest(old) != parent["difference"]:
        raise ValueError("Parent variation does not match the original frames")
    question = rebound_contrast(old, cells, ("single", family) in seen)
    return dict(key, question=question, parent=parent) if question else None


def rebound_click_matches(action, source, current):
    from scripts.v14_click_binding import click_partition, click_site
    from scripts.v14_public_validation import semantic_digest

    if action["id"] != 6:
        return True
    original = (source.get("click_binding") or {}).get("selected")
    point = [action["x"], action["y"]]
    if not original or original["kind"] != "object" or original["point"] != point:
        return False
    site = click_site(click_partition(current["frame"][-1]), point, semantic_digest)
    return site["kind"] == "object" and all(
        original["component"][k] == site["component"][k] for k in ("template", "relative", "pigment"))


def rebound_goal(offer, event, prior, scopes, access, check_at, seen, *, rebound_refinement_version=0, all_levels=False,
                 boundaries=None):
    """Return an eligible goal solely from an existing, pre-dispatch omission and past observations."""
    from scripts.v14_public_validation import semantic_digest, transition_condition_continuous
    if type(rebound_refinement_version) is not int or rebound_refinement_version not in (0, 1):
        raise ValueError("Unknown rebound refinement protocol")
    receipt = access["receipt"]
    trial = offer["subject"][4]
    if (trial["history_width"] != 1 or trial["history_receipts"] or trial["consumer"] != trial["writer"]+1
            or not all_levels and prior["levels_completed"] or prior["state"] != "NOT_FINISHED"):
        return None
    first, second = trial["writer_event"], trial["consumer_event"]
    source = trial["source_event"]
    earlier, raw = receipt(source)
    writer, prepared = receipt(first)
    user, result = receipt(second)
    action, consumer = writer["action"], user["action"]
    if (action == consumer or any((not all_levels and a["id"] == 6) or a["id"] not in prior["available_actions"]
                                  for a in (action, consumer))
            or consumer != offer["action"] or not earlier["action"]["id"]):
        return None
    origin = response_context(prior)
    if (first != trial["consumer_before"] or user["before_ref"] != first or writer["before_ref"] != source
            or trial["before"] != event["before_ref"] or trial["source_context"] != response_context(raw)
            or trial["comparison_context"] != origin or trial["isolated"] is not False
            or trial["paired_scope"] != "confounded_rebinding"
            or not {source, first, second, trial["before"]} <= set(trial["reads"])
            or any(receipt(ref)[0]["sequence"] >= event["sequence"] for ref in trial["reads"])
            or not earlier["sequence"] < writer["sequence"] < user["sequence"] < event["sequence"]):
        raise ValueError("Rebound experiment changed its unisolated source pair or read a future event")
    if any(c in scopes for c in (origin, trial["source_context"], response_context(prepared))):
        return None
    if any(ref != event["event_id"] and receipt(ref)[0]["action"] == action for ref in access["visits"].get(origin, ())):
        return None
    if any((access["decision_at"](ref).get("public_relation_task") or {}).get("intent") == "test_rebound_omission"
           for ref in (first, second)):
        return None
    a, b = check_at(first), check_at(second)
    if not rebound_click_matches(action, a, prior) or not rebound_click_matches(consumer, b, prior):
        return None
    out, use = a["public_relation_feedback"], b["public_relation_feedback"]
    if (not a["evidence"]["complete"] or not b["evidence"]["complete"]
            or out["confirmation_group"] == use["confirmation_group"]):
        return None
    ref = trial["before"]
    if receipt(ref)[0]["action"] != earlier["action"]:
        raise ValueError("Rebound experiment changed its one-command prefix")
    while True:
        step, reply = receipt(ref)
        if (not step["action"]["id"] or all_levels and step["action"]["id"] == 7 or step["sequence"] < earlier["sequence"]
                or reply["levels_completed"] != prior["levels_completed"] or reply["state"] != "NOT_FINISHED"
                or not transition_condition_continuous(step,receipt(step["before_ref"])[1],reply)):
            return None
        if boundaries is None:
            original = check_at(ref)
            attempt = original["public_relation_feedback"]["attempt"]
            crossed = "object_boundary" in original["evidence"]["public_delta"]
        else:
            attempt, crossed = boundaries[ref]
        if attempt != out["attempt"] or crossed:
            return None
        if ref == source:
            break
        ref = step["before_ref"]
    written, consumed = a["evidence"]["effects"], b["evidence"]["effects"]
    ports = rebound_ports(trial["candidates"],trial["writer"],first,written,consumed,use["fact_flow"]["inputs"])
    if not ports or not rebound_refinement_version and visit_key(trial, ports, action, consumer, a, b) in seen:
        return None
    for p in ports:
        check_local_pixels(written[p["output_port"]-1], raw, prepared)
        check_local_pixels(consumed[p["input_port"]-1], prepared, result)
    check_rebinding(trial, written, ports, raw, prior)
    condition = dict(producer=action, consumer=consumer, origin=origin, prepared=response_context(prepared),
                     expected=response_context(result), baseline=None, first=first, second=second, rebound=trial, ports=ports)
    if rebound_refinement_version:
        family = rebound_family(out["attempt"], action_key(earlier["action"]), condition, written, consumed)
        refinement = refinement_query(family, condition, raw, event, seen, scopes, access, check_at)
        if not refinement:
            return None
        condition["refinement"] = refinement
        reads = list(trial["reads"])
        if parent := refinement["parent"]:
            reads = list(dict.fromkeys(reads + [parent[k] for k in ("before", "preparation", "event")]))
        return dict(condition=condition, reads=reads,
                    definition=semantic_digest(["public-effect-rebound-v2",condition]))
    return dict(condition=condition, reads=trial["reads"],
                definition=semantic_digest(["public-effect-rebound-v1",condition]))


def rebound_outcome(cap, event, prior, response, check, scopes, access, check_at, seen):
    """Resolve only the arm actually dispatched, retaining confounding and unread boundaries."""
    from scripts.v14_public_validation import transition_condition_continuous
    c = cap["goal"]["condition"]
    trial, parent = c["rebound"], cap["previous"]
    preparing = parent is None
    receipt = access["receipt"]
    a, b = check_at(c["first"]), check_at(c["second"])
    row = check["public_relation_feedback"]
    refs = [a, b, check]
    origin, after = response_context(prior), response_context(response)
    if (event["before_ref"] != (trial["before"] if preparing else parent)
            or event["action"] != c["producer" if preparing else "consumer"]
            or event["event_id"] in cap["goal"]["reads"] or row["event"] != event["event_id"]
            or row["context"] != origin or row["after"] != after):
        raise ValueError("Rebound experiment lost its current action, input or response")
    written, consumed = a["evidence"]["effects"], b["evidence"]["effects"]
    if preparing:
        if origin != c["origin"]:
            raise ValueError("Rebound preparation originated in a different scene")
        if "refinement" not in c:
            seen.add(visit_key(trial, c["ports"], c["producer"], c["consumer"], a, b))
    else:
        first, prepared = receipt(parent)
        if (first["action"] != c["producer"] or first["before_ref"] != trial["before"]
                or first["sequence"]+1 != event["sequence"] or response_context(prepared) != origin):
            raise ValueError("Rebound use is detached from the preceding public preparation")
        previous = check_at(parent)
        refs.append(previous)
    groups = [r["public_relation_feedback"] for r in refs]
    if any(r["attempt"] != row["attempt"] for r in groups):
        raise ValueError("Rebound preparation crossed an attempt boundary")
    readable = (response["state"] == "NOT_FINISHED" and transition_condition_continuous(event, prior, response)
                and check["evidence"]["complete"] and origin not in scopes
                and all(r["confirmation_group"] is not None for r in groups)
                and len(set(r["confirmation_group"] for r in groups)) == len(groups))
    if "refinement" in c:
        readable &= ("group", c["refinement"]["family"], row["confirmation_group"]) not in seen
        if ancestor := c["refinement"]["parent"]:
            readable &= ancestor["origin"] not in scopes and ancestor["context"] not in scopes
    if readable and preparing:
        readable = after not in scopes
        for ref in access["visits"].get(after, ()):
            prior_event, outcome = receipt(ref)
            if (outcome["state"] == "GAME_OVER" and prior_event["action"] == c["consumer"]
                    and receipt(prior_event["before_ref"])[0]["action"] == c["producer"]):
                readable = False
                break
    ports = []
    observed = check["evidence"]["effects"]
    outputs = [p["output_port"] for p in c["ports"]]
    if not readable:
        status = "effect_boundary"
    elif preparing:
        def established(_, port):
            # Equal output supports overwrite the earlier live writer.
            for f in reversed(row["fact_flow"]["established"]):
                if f["kind"] == "role_support" and observed[f["output_port"]-1]["after"] == observed[port-1]["after"]:
                    return f["writer_event"] == event["event_id"] and f["output_port"] == port
            return False

        ports = rebound_matches(written, observed, outputs, established)
        same_menu = set(response["available_actions"]) == set(receipt(c["first"])[1]["available_actions"])
        bound = rebound_click_matches(c["consumer"], b, response)
        status = "rebound_prepared" if all(ports) and same_menu and bound else "rebound_mismatch"
    else:
        actual = rebound_matches(written, previous["evidence"]["effects"], outputs, lambda *_: True)
        bindings = {p["input_port"]: port for p, port in zip(c["ports"], actual)}
        established = {(f["writer"], f["output_port"]) for f in
                       previous["public_relation_feedback"]["fact_flow"]["established"]
                       if f["kind"] == "role_support" and f["writer_event"] == parent}

        def used(source, port):
            return any(f["kind"] == "role_support" and f["usage"] == "observed_input"
                       and f["writer_event"] == parent and f["input_port"] == port
                       and f["output_port"] == bindings[source] and (f["writer"], f["output_port"]) in established
                       for f in row["fact_flow"]["inputs"])

        ports = rebound_matches(consumed, observed, list(bindings), used)
        status = "rebound_repeated" if all(ports) else "rebound_mismatch"
    for port in ports:
        if port:
            check_local_pixels(observed[port-1], prior, response)
    result = dict(before=event["before_ref"], context=after, ports=ports, isolated=False)
    if refinement := c.get("refinement"):
        family, difference, question = (refinement[k] for k in ("family", "difference", "question"))
        phase = "producer" if preparing else "consumer"
        ancestor = refinement["parent"]
        origins = [row["confirmation_group"]]
        if preparing:
            seen.add(("tested", family, difference))
            if question == "single_change":
                seen.add(("single", family))
        else:
            origins.insert(0, previous["public_relation_feedback"]["confirmation_group"])
        seen.add(("group", family, row["confirmation_group"]))
        record = dict(first=c["first"], second=c["second"], origin=c["origin"], before=trial["before"],
                      context=origin, preparation=event["event_id"] if preparing else parent,
                      event=event["event_id"], phase=phase, outcome=status, bindings=rebound_bindings(c),
                      ports=ports, groups=origins,
                      difference=difference)
        seen.add(("observation", family, event["sequence"], json.dumps(record, sort_keys=True)))
        if status == "effect_boundary":
            comparison = "unread"
        elif not ancestor:
            comparison = "initial"
        elif phase != ancestor["phase"]:
            comparison = "different_phase"
        elif matches_by_binding(record["bindings"], ports) == matches_by_binding(ancestor["bindings"], ancestor["ports"]):
            comparison = "same_matches"
        else:
            comparison = "changed_matches"
        result["refinement"] = dict(family=family, difference=difference, question=question,
                                     parent=ancestor and ancestor["event"], phase=phase, comparison=comparison)
    return status, result


def check_rebound_contract(decision, check, *, enabled, preparation_version=4):
    arb = decision.get("task_arbitration") or {}
    version = arb.get("effect_preparation_version", 0)
    if type(version) is not int or version != (preparation_version if enabled else 0):
        raise ValueError("Effect proposal changed its rebound protocol")
    if enabled:
        if "effect_route_rejections" not in arb or arb.get("action_comparison_version") != 3:
            raise ValueError("Rebound contract lost the ordinary protected comparison")
        return

    def claimed(goal):
        return isinstance(goal, dict) and "rebound" in (goal.get("condition") or {})

    for row in (decision, check):
        policy = row.get("policy") or {}
        if claimed(policy.get("goal")) or "rebound" in (policy.get("public_goal_feedback") or {}):
            raise ValueError("Rebound policy without ordinary V4 comparison")
    for item in (*arb.get("candidates", ()), *decision.get("question_contracts", ())):
        if claimed((item.get("capability") or {}).get("goal")):
            raise ValueError("Rebound offer without ordinary V4 comparison")
