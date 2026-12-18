"""Rebuild an experimental role-distance method from original public responses."""

from collections import defaultdict

from scripts.v21_scene_dimensions import require
from tests.bench.v14_computation_process import action_key, canonical
from tests.bench.v14_numeric_process import components, shape


def unique_roles(response):
    roles = defaultdict(list)
    for ink, cells in components(response["frame"][-1]):
        roles[canonical(shape(ink, cells))].append(tuple(map(min, zip(*cells))))
    return {key: anchors[0] for key, anchors in roles.items() if len(anchors) == 1}


def offset(program, response):
    roles = unique_roles(response)
    a, b = roles.get(program["subject"]), roles.get(program["reference"])
    i = program["axis"]-1
    return a[i]-b[i] if a is not None and b is not None else None


def anchor(a, b, c=None):
    common = a.keys() & b.keys()
    reference = min((k for k in common if a[k] == b[k]), default=None)
    require(reference is not None, "method lacks a unique stationary reference")
    require(c is None or reference in c, "method lost its stationary reference")
    preferred = selected = None
    for subject in common:
        for axis in range(2):
            delta = b[subject][axis] - a[subject][axis]
            if not delta:
                continue
            key = subject, axis
            if preferred is None or key < preferred:
                preferred = key
            if c is not None:
                if subject not in c:
                    continue
                change = c[subject][axis] - c[reference][axis] - b[subject][axis] + b[reference][axis]
                if change not in (-delta, 0, delta):
                    continue
            if selected is None or key < selected:
                selected = key
    require(selected is not None, "method lacks a fitting moving role and axis")
    subject, axis = selected
    values = [r[subject][axis]-r[reference][axis] for r in (a, b, c) if r is not None]
    x, y = values[:2]
    program = dict(op="relative_anchor_threshold", subject=subject, reference=reference, axis=axis+1,
                   threshold=(x+y)//2, lower=y < x)
    return program, values, 1 if selected == preferred else 2


def same_extent(before, after):
    origin = before["frame"][-1]
    return all(len(frame) == len(origin) and len(frame[0]) == len(origin[0]) for frame in after["frame"])


def run(refs, receipt, *, source=False):
    from scripts.v14_public_validation import transition_condition_continuous
    require(not source or len(refs) == 4, "method needs two calibration steps and a held-out receipt")
    require(len(refs) >= 2 and len(set(refs)) == len(refs), "method repeated a receipt")
    first = receipt(refs[0])
    require(first[0]["event_id"] == refs[0], "method changed its initial receipt")
    second = receipt(refs[1])
    command = action_key(second[0]["action"])
    menu = sorted(first[1]["available_actions"])
    require(0 < command[0] < 7 and command[0] in menu, "method read an illegal command")

    def transitions():
        prior, before = first
        for i, ref in enumerate(refs[1:]):
            e, after = second if i == 0 else receipt(ref)
            require(e["before_ref"] == prior["event_id"] and e["sequence"] > prior["sequence"] and e["event_id"] == ref
                    and transition_condition_continuous(e, before, after) and after["state"] == "NOT_FINISHED"
                    and action_key(e["action"]) == command and menu == sorted(before["available_actions"])
                    and same_extent(before, after),
                    "method changed command, scene or public ordering")
            yield after
            prior, before = e, after

    rows = transitions()
    # Freeze the source pair on two steps, and the local target on one.
    # Only then request subsequent receipts from the independent reader.
    program, values, version = anchor(unique_roles(first[1]), unique_roles(next(rows)),
                                      unique_roles(next(rows)) if source else None)
    values.extend(offset(program, response) for response in rows)
    require(None not in values, "method assumed a missing or ambiguous input")
    return command, program, values, version


def checked_method(packet, receipt, *, archived=False):
    sources, targets = packet["sources"], packet["targets"]
    require(len(targets) >= 2 and set(sources[1:]).isdisjoint(targets[1:]), "method lost its target or recycled source actions")
    _, _, (a, b, c, d), version = run(sources, receipt, source=True)
    operators = {1: "translate", -1: "reflect", 0: "constant"}
    slopes = [k for k in operators if c-b == k*(b-a)]
    require(len(slopes) == 1 and d-c == slopes[0]*(c-b), "method did not hold on its third receipt")
    if not archived:
        require(receipt(sources[-1])[0]["sequence"] <= receipt(targets[0])[0]["sequence"],
                "method uses a later source")
    slope = slopes[0]
    method = dict(version=version, operator=operators[slope], unit="public_pixel", frame="scene", clock="command",
                  quantity="role_separation", use="experiment")
    command, program, values, _ = run(targets, receipt)
    intercept = values[1]-slope*values[0]
    require(all(y == slope*x+intercept for x, y in zip(values, values[1:])),
            "method ignored a target counterexample")
    predicted = slope*values[-1]+intercept
    cut, lower = program["threshold"], program["lower"]
    answer = (predicted <= cut) == lower
    if slope:
        inverse = dict(kind="threshold", threshold=cut-intercept if slope == 1 else intercept-cut-1,
                       lower=lower if slope == 1 else not lower)
    else:
        inverse = dict(kind="constant", value=answer)
    definition = dict(name="role_separation", role="role_pair", unit="public_pixel", version=1,
                      comparison="refines", program=program, clock="command", frame="scene",
                      phase="before", uses=["experiment", "plan"])
    expected = dict(method=method, sources=sources, targets=targets, command=command, definition=definition,
                    intercept=intercept, input=values[-1], preimage=inverse, answer=answer, expected=predicted)
    require(canonical(packet) == canonical(expected), "method changed a local binding, mapping or purpose")
    return expected


def method_feedback(packet, event, before, response, matched):
    from scripts.v14_public_validation import transition_condition_continuous
    program = packet["definition"]["program"]
    readable = (matched and transition_condition_continuous(event, before, response)
                and 1 <= event["action"]["id"] <= 6 and response["state"] == "NOT_FINISHED"
                and same_extent(before, response))
    result = offset(program, response) if readable else None
    answer = None if result is None else (result <= program["threshold"]) == program["lower"]
    status = "unread" if result is None else "supported" if result == packet["expected"] else "refuted"
    return dict(value=result, answer=answer, status=status)


def checked_method_feedback(note, event, response, receipt, matched):
    packet = checked_method(note["scene_method"], receipt)
    require(packet["targets"][-1] == event["before_ref"] and action_key(event["action"]) == packet["command"]
            and note["command"] == packet["command"] and note["operation"] == "test_control_abstraction"
            and note["phase"] == "intervention" and note["status"] == "experimental"
            and set(packet["sources"]+packet["targets"]) <= set(note["event_reads"]),
            "method changed prefix or used an undeclared event")
    before = receipt(event["before_ref"])[1]
    require(sorted(before["available_actions"]) == sorted(receipt(packet["targets"][0])[1]["available_actions"]),
            "method crossed a menu change before dispatch")
    return method_feedback(packet, event, before, response, matched)
