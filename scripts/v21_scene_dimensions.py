"""Reconstruct directional public-role predicates from the original resolved comparison."""

from scripts.v21_contact_boundary import read_frame
from tests.bench.v14_computation_process import action_key, canonical
from tests.bench.v14_numeric_process import components, shape


def require(ok, message):
    if not ok:
        raise ValueError("Scene dimension " + message)


def derive(source):
    feature = source["separator"]
    left, right = source["comparisons"]
    require(source["status"] == "resolved" and source.get("successor") is not None
            and source["verdicts"] == ["compatible", "counterexample"] and feature["kind"] == "role_anchors"
            and all(left[k] == right[k] for k in ("history", "source_actions", "source_shape")),
            "has no observed comparison")
    a, b = left["public_roles"], right["public_roles"]
    shared = sorted(r for r in a.keys() & b.keys() if len(a[r]) == len(b[r]) == 1)
    moved = [r for r in shared if a[r] != b[r]]
    require(moved, "lost its displaced role")
    subject = feature["role"] if feature["role"] in moved else moved[0]
    for reference in shared:
        if reference == subject:
            continue
        for axis in (0, 1):
            x, y = (r[subject][0][axis] - r[reference][0][axis] for r in (a, b))
            if x == y:
                continue
            program = dict(op="relative_anchor_threshold", subject=subject, reference=reference,
                           axis=axis+1, threshold=(x+y)//2, lower=x < y)
            return dict(name="role_separation", role="role_pair", unit="public_pixel", version=1,
                        comparison="refines", program=program, clock="command", frame="scene",
                        phase="before", uses=["experiment", "plan"])
    raise ValueError("Scene dimension has no separating reference")


def value(program, frame):
    roles = {program["subject"]: [], program["reference"]: []}
    axis = program["axis"]-1
    for ink, cells in components(frame):
        role = canonical(shape(ink, cells))
        if role in roles:
            roles[role].append(min(point[axis] for point in cells))
    subject, reference = roles.values()
    if not subject or not reference:
        return None
    if max(subject) - min(reference) <= program["threshold"]:
        return program["lower"]
    if min(subject) - max(reference) > program["threshold"]:
        return not program["lower"]
    return None


def checked_scene_search(row, definition, prior):
    gap = row["gap"]
    packet = gap["query"]["scene_dimension"]
    require(packet["version"] == 1 and canonical(packet["definition"]) == canonical(definition)
            and packet["event"] in row["reads"], "changed definition or source")
    groups = packet["positive"], packet["negative"], packet["unread"]
    all_ids = [i for group in groups for i in group]
    require(sorted(all_ids) == list(range(1, len(all_ids)+1)) and all(sorted(group) == group for group in groups)
            and groups[0] and groups[1] and (packet["index"] is None if groups[2]
                                            else type(packet["index"]) is int and packet["index"] > 0),
            "lost a possible reading or fabricated a complete column")
    declared = {i: answer for group, answer in zip(groups, (True, False, None), strict=True) for i in group}
    witness = packet["witness"]
    ids = gap["state"], gap["other"]
    views = witness["views"]
    require(ids[0] < ids[1] and {v["frame"] for v in views} == witness["pixels"].keys(), "lost witness frames")
    measured = {}
    for view in views:
        key = view["id"]
        frame = read_frame(view, witness["pixels"])
        if key == 1:
            require(frame == prior["frame"][-1], "changed original frame")
        result = value(definition["program"], frame)
        require(key not in measured and key in declared and result is declared[key], "wrong projected role reading")
        measured[key] = result
    required = set(ids)
    if witness["kind"] == "preimage":
        require([e["state"] for e in witness["edges"]] == list(ids), "changed preimage inputs")
        verdicts = []
        for edge in witness["edges"]:
            targets = edge["targets"]
            require(targets and targets == sorted(set(targets)) and set(targets) <= measured.keys(),
                    "missing preimage targets")
            required.update(targets)
            answers = {measured[t] for t in targets}
            verdicts.append(False if False in answers else None if None in answers else True)
    else:
        require(witness["kind"] == "state" and not witness["edges"], "changed query kind")
        verdicts = [measured.get(i) for i in ids]
    require(required == measured.keys() and set(verdicts) == {False, True}, "did not separate the two inputs")
    if witness["kind"] == "preimage" and all(
            len({measured[i] for i in edge["targets"]}) == 1 for edge in witness["edges"]):
        return verdicts
    return None


def scene_feedback(marker, response, matched):
    expected = marker["expected"]
    require(len(expected) == 2 and all(type(x) is bool for x in expected) and expected[0] != expected[1],
            "did not distinguish both hypotheses")
    observed = (value(marker["definition"]["program"], response["frame"][-1])
                if matched and response["state"] == "NOT_FINISHED" else None)
    status = "unread" if observed is None else "supported" if observed is expected[0] else "refuted"
    return dict(source=marker["source"], identity=marker["scene_definition"], expected=expected,
                value=observed, status=status)


def checked_scene_dimensions(decision, prediction, event, prior, receipt, effect_check_at):
    cache = {}

    def read(ref):
        if ref not in cache:
            source, response = receipt(ref)
            require(source["sequence"] < event["sequence"] and ref in prediction["event_reads"],
                    "uses an absent or future source")
            row = effect_check_at(ref)["abstraction_feedback"]
            require(row["event"] == ref and row["game"] == response["game_id"] == prior["game_id"]
                    and row["level"] == response["levels_completed"] == prior["levels_completed"]
                    and row["command"] == action_key(source["action"]), "changed comparison domain")
            definition = derive(row)
            before = receipt(source["before_ref"])[1]["frame"][-1]
            require(value(definition["program"], before) is True, "lost the original observed role bindings")
            cache[ref] = row["command"], definition
        return cache[ref]

    bound = {}
    for obligation in decision.get("abstract_query_obligations") or ():
        packet = obligation["gap"]["query"].get("scene_dimension")
        if packet is None:
            continue
        command, definition = read(packet["event"])
        require(command == packet["command"], "changed preimage command")
        result = checked_scene_search(obligation, definition, prior)
        gap = obligation["gap"]
        if result is not None:
            bound[packet["event"], obligation["goal"], gap["state"], gap["other"]] = result
    note = decision.get("policy") or {}
    marker = note.get("scene_distinction")
    if marker:
        command, definition = read(marker["source"])
        require(note["operation"] == "test_control_abstraction" and marker["source"] in note["event_reads"]
                and command == note["command"] and canonical(definition) == marker["scene_definition"]
                and canonical(marker["definition"]) == marker["scene_definition"],
                "changed distinction source")
        if "preparation_origin" not in note:
            key = marker["source"], note["goal"]["definition"], note["witness_state"], note["competing_state"]
            require(bound.get(key) == marker["expected"], "lost the preimage for a dispatched question")
