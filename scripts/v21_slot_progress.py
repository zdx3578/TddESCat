"""Replay progress hypotheses using the command's original input windows only."""
from collections import Counter, defaultdict

from scripts.v20_target_audit import require
from scripts.v21_queries import continuous
from tests.bench.v14_numeric_process import components, digest, rectangles


def _view(raw, command):
    groups = components(raw["frame"][-1])
    role = None
    if command["id"] == 6:
        ink, support = next((c, g) for c, g in groups if (command["x"], command["y"]) in g)
        role = digest(sorted([x, y, ink] for x, y in support))
    return role, rectangles(groups)


def _fields(views):
    layouts = defaultdict(list)
    for box in views[0]:
        left, t, r, b = box
        layouts[r - left + 1, b - t + 1].append(box)
    fields = []
    for size in sorted(layouts):
        boxes = sorted(layouts[size])
        if len(boxes) < 2 or any(not view.keys() >= set(boxes) for view in views):
            continue
        states = [tuple(v[b] for b in boxes) for v in views]
        source, target = list(zip(*states[:-1])), list(zip(*states[1:]))
        if len(set(states)) == 1 or Counter(source) != Counter(target):
            continue
        start = len(fields)
        by_source = defaultdict(list)
        for j, history in enumerate(source, start+1):
            by_source[history].append(j)
        fields.extend(dict(box=list(b), color=states[-1][i], negative=sorted(set(source[i])),
                           sources=by_source[target[i]])
                      for i, b in enumerate(boxes))
    return fields


def slot_material(event, receipt):
    from scripts.v14_public_prefix import receipt_boundary

    action = event["action"]
    ref = event["event_id"]
    previous = event["before_ref"]
    current, reply = receipt(ref)
    row, before = receipt(previous)
    require(current == event and event["completion"] == "confirmed"
            and action["id"] in range(1, 7) and action["id"] in before["available_actions"]
            and receipt_boundary(event, before, reply) in ("continuous", "level_boundary")
            and (reply["levels_completed"] > before["levels_completed"] or reply["state"] == "WIN"),
            "Slot progress lacks a confirmed public advancement")
    role, boxes = _view(before, action)
    refs, views = [ref, previous], [boxes]
    raw = before
    while row["action"] == action and row["before_ref"] is not None:
        older = row["before_ref"]
        prior, scene = receipt(older)
        require(older not in refs and row["completion"] == "confirmed" and prior["event_id"] == older,
                "Broken slot progress prefix")
        if not continuous(row, scene, raw) or sorted(scene["available_actions"]) != sorted(before["available_actions"]):
            break
        old_role, boxes = _view(scene, action)
        if old_role != role:
            break
        refs.append(older)
        views.append(boxes)
        row, raw = prior, scene
    require(len(views) >= 2, "No same-command negative")
    refs.reverse()
    views.reverse()
    fields = _fields(views)
    require(fields, "No comparable permutation of public slots")
    material = dict(version=1, game=before["game_id"], level=before["levels_completed"], action=action,
                    role=role, shape=[len(before["frame"][-1]), len(before["frame"][-1][0])],
                    window="final", refs=refs, fields=fields)
    clauses = [{i for i, f in enumerate(fields, 1) if v[tuple(f["box"])] != f["color"]} for v in views[:-1]]
    return material, clauses


def verify_slot_progress(proof, event, receipt):
    from scripts.v14_public_validation import minimal_distinction_cover
    from tests.bench.v14_construction_process import check_factored_guard_subsets

    material, clauses = slot_material(event, receipt)
    negative = material["refs"][1:-1]
    basis = minimal_distinction_cover(clauses, negative)
    require(digest({k: proof[k] for k in material}) == digest(material) == proof["id"]
            and proof["basis"] == basis, "Changed slot progress sources or exclusion columns")
    family = proof["factored"]
    deletions = []
    if family is not None:
        check_factored_guard_subsets(dict(family, literals=material["fields"]), clauses)
        for at, cover in enumerate(family["covers"], 1):
            selected = {family["factors"][i - 1][0] for i in cover}
            for factor in cover:
                column = family["factors"][factor - 1][0]
                witness = next(ref for ref, c in zip(negative, clauses, strict=True) if c & selected == {column})
                deletions.append(dict(at=at, factor=factor, event=witness))
    status = "unseparated" if basis["status"] != "covered" else "partial" if family is None else "hypothesis"
    require(proof["status"] == status and proof["deletions"] == deletions, "Missing slot progress deletion witness")


def slot_choice(material, raw):
    fields = material["fields"]
    action = material["action"]
    if (raw["levels_completed"] != material["level"] or raw["game_id"] != material["game"]
            or action["id"] not in raw["available_actions"] or raw["state"] != "NOT_FINISHED"
            or [len(raw["frame"][-1]), len(raw["frame"][-1][0])] != material["shape"]):
        return None
    role, boxes = _view(raw, action)
    if role != material["role"] or any(tuple(f["box"]) not in boxes for f in fields):
        return None
    values = [boxes[tuple(f["box"])] for f in fields]
    target = [f["color"] for f in fields]
    def inventory(colors):
        return Counter((r-left, b-t, value) for (left, t, r, b), value in zip(
            (f["box"] for f in fields), colors, strict=True))
    if inventory(values) != inventory(target):
        return None
    indices = [i for i, f in enumerate(fields) if f["color"] not in f["negative"]]
    if len(indices) < 2:
        return None

    def separate(inputs):
        if any(inputs[i] in fields[i]["negative"] for i in indices):
            return next((i+1 for i in indices if inputs[i] == fields[i]["color"]), None)

    live = separate(values)
    if live is not None or any(len(fields[i]["sources"]) != 1 for i in indices):
        return live
    forecast = [values[f["sources"][0]-1] if len(f["sources"]) == 1 else None for f in fields]
    if all(len(f["sources"]) == 1 for f in fields) and (values == target or forecast == target):
        anchors = [i+1 for i in indices if target.count(target[i]) == 1]
        if len(anchors) == 1:
            return anchors[0]
    target = separate(forecast)
    return target if target and forecast[target-1] != values[target-1] else None


def verify_slot_goal(goal, trial, prior, receipt):
    material, _ = slot_material(trial, receipt)
    column = slot_choice(material, prior)
    require(column and goal["reads"] == material["refs"], "No current slot discrimination")
    field = material["fields"][column-1]
    expected = dict(kind="solid_rectangle", box=field["box"], color=field["color"],
                    slot_progress=dict(id=digest(material), column=column))
    require(digest(expected) == digest(goal["preparation"]), "Changed slot progress hypothesis")
