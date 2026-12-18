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


def run(refs, receipt):
    from scripts.v14_public_validation import transition_condition_continuous
    require(len(refs) >= 2 and len(set(refs)) == len(refs), "method repeated a receipt")
    rows = [receipt(ref) for ref in refs]
    command = action_key(rows[1][0]["action"])
    menu = sorted(rows[0][1]["available_actions"])
    require(0 < command[0] < 7 and command[0] in menu, "method read an illegal command")
    for ref, (prior, before), (e, after) in zip(refs[1:], rows[:-1], rows[1:], strict=True):
        require(e["before_ref"] == prior["event_id"] and e["sequence"] > prior["sequence"] and e["event_id"] == ref
                and transition_condition_continuous(e, before, after) and after["state"] == "NOT_FINISHED"
                and action_key(e["action"]) == command and menu == sorted(before["available_actions"]),
                "method changed command, scene or public ordering")
    a, b = (unique_roles(row[1]) for row in rows[:2])
    common = sorted(a.keys() & b.keys())
    subject = next((k for k in common if a[k] != b[k]), None)
    reference = next((k for k in common if a[k] == b[k]), None)
    require(subject and reference, "method lacks a unique moving and stationary pair")
    axis = next(i for i in range(2) if a[subject][i] != b[subject][i])
    x, y = (r[subject][axis]-r[reference][axis] for r in (a, b))
    program = dict(op="relative_anchor_threshold", subject=subject, reference=reference, axis=axis+1,
                   threshold=(x+y)//2, lower=y < x)
    values = [x, y, *(offset(program, response) for _, response in rows[2:])]
    require(None not in values, "method assumed a missing or ambiguous input")
    return command, program, values


def checked_method(packet, receipt, *, archived=False):
    sources, targets = packet["sources"], packet["targets"]
    require(len(sources) == 4 and set(sources[1:]).isdisjoint(targets[1:]), "method recycled source actions")
    if not archived:
        require(receipt(sources[-1])[0]["sequence"] <= receipt(targets[0])[0]["sequence"],
                "method uses a later source")
    _, _, (a, b, c, d) = run(sources, receipt)
    operators = {1: "translate", -1: "reflect", 0: "constant"}
    slopes = [k for k in operators if c-b == k*(b-a) and d-c == k*(c-b)]
    require(len(slopes) == 1, "method did not hold on its third receipt")
    slope = slopes[0]
    method = dict(version=1, operator=operators[slope], unit="public_pixel", frame="scene", clock="command",
                  quantity="role_separation", use="experiment")
    command, program, values = run(targets, receipt)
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


def method_feedback(packet, response, matched):
    program = packet["definition"]["program"]
    result = offset(program, response) if matched and response["state"] == "NOT_FINISHED" else None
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
    return method_feedback(packet, response, matched)
