"""Reconstruct the public click domain and the chosen coordinate's ordered readings."""

from collections import Counter

from tests.bench.v14_numeric_process import components, shape


CLICK_CLASSES = ("object", "background", "ambiguous", "unread")


def click_partition(frame):
    def bounds(points):
        xs, ys = zip(*points)
        return min(xs), min(ys), max(xs), max(ys)

    height, width = len(frame), len(frame[0])
    parts = {min(y * width + x for x, y in points): (color, points) for color, points in components(frame)}
    owner = {(x, y): root for root, (_, points) in parts.items() for x, y in points}
    boxes = {root: bounds(points) for root, (_, points) in parts.items()}
    corners = {owner[x, y] for x in (0, width - 1) for y in (0, height - 1)}
    parents = {root: [] for root in parts}
    for root, (_, points) in sorted(parts.items()):
        left, top, right, bottom = boxes[root]
        w, h = right - left + 1, bottom - top + 1
        if min(w, h) < 3:
            continue
        cx = (left + right) // 2
        opening = next((y for y in range(top, bottom + 1) if (cx, y) not in points), top)
        band = opening - top
        if (not 0 < 2 * band < min(w, h) or len(points) != w * h - (w - 2 * band) * (h - 2 * band)
                or any(min(x - left, right - x, y - top, bottom - y) >= band for x, y in points)):
            continue
        for target, (x0, y0, x1, y1) in boxes.items():
            if left + band <= x0 <= x1 <= right - band and top + band <= y0 <= y1 <= bottom - band:
                parents[target].append(root)
    kinds = {}
    for root, (left, top, right, bottom) in boxes.items():
        boundary = left == 0 or top == 0 or right == width - 1 or bottom == height - 1
        kinds[root] = ("background" if corners == {root} else
                       "ambiguous" if boundary or parents[root] else "object")
    return parts, owner, kinds, parents


def click_site(partition, point, semantic_digest):
    parts, owner, kinds, parents = partition
    root = owner.get(tuple(point))
    if root is None:
        return dict(point=point, kind="unread", component=None, alternatives=[])
    color, points = parts[root]
    template = shape(color, points)
    x0, y0 = min(x for x, _ in points), min(y for _, y in points)
    component = dict(root=root, origin=[x0, y0], cells=len(points), template=semantic_digest(template),
                     relative=[point[0] - x0, point[1] - y0], pigment=color)
    return dict(point=point, kind=kinds[root], component=component, alternatives=parents[root])


def checked_click_binding(decision, check, event, prior, response, *, required=False, grid_report=None, expand_grid=False):
    from scripts.v14_public_validation import receipt_boundary, semantic_digest
    from tests.bench.v14_program_process import public_context

    frozen = decision.get("click_binding_domain")
    reported = check.get("click_binding")
    legal = 6 in prior["available_actions"]
    if not legal or (frozen is None and not required):
        if frozen is not None or reported is not None:
            raise ValueError("Click binding evidence has no declared public domain")
        return None
    if not isinstance(frozen, dict):
        raise ValueError("Missing public click domain")
    action = event["action"]
    frame = prior["frame"][-1]
    height, width = len(frame), len(frame[0])
    partition = click_partition(frame)
    parts, owner, kinds, parents = partition
    rows = [(r, kinds[r], len(parts[r][1]), parents[r]) for r in sorted(parts)]
    totals = Counter()
    for _, kind, cells, _ in rows:
        totals[kind] += cells
    totals["unread"] = 4096 - height * width
    visit_counts = None
    coverage = decision.get("context_coverage")
    if coverage is not None:
        points = {tuple(row["key"][1:]) for row in coverage["previous"] if row["key"][0] == 6}
        tried = Counter(kinds.get(owner.get(point), "unread") for point in points)
        visit_counts = {kind: tried[kind] for kind in CLICK_CLASSES}
    selected = None
    if action["id"] == 6:
        point = [action["x"], action["y"]]
        if not all(type(c) is int and 0 <= c < 64 for c in point) or decision["action"] != action:
            raise ValueError("Click binding changed its full public command")
        selected = click_site(partition, point, semantic_digest)
    expected = dict(before=event["before_ref"], context=public_context(prior), extent=[height, width],
                    partition=semantic_digest(rows), counts={kind: totals[kind] for kind in CLICK_CLASSES},
                    visited=visit_counts, selected=selected)
    if "grid_to_screen" in frozen or grid_report is not None:
        from scripts.v21_click_grid import check_grid
        computed = check_grid(frozen, event["before_ref"], partition, decision, action, grid_report,
                              expand=expand_grid)
        if "grid_to_screen" in frozen:
            expected["grid_to_screen"] = computed
    if expected != frozen or semantic_digest(selected) != semantic_digest(frozen.get("selected")):
        raise ValueError("Click binding differs from the original public coordinate partition")
    if selected is None:
        if reported is not None:
            raise ValueError("Click evidence used a different confirmed command")
        return None
    boundary = receipt_boundary(event, prior, response)
    x, y = selected["point"]
    original = selected["component"]
    phases = []
    for index, following in enumerate(response["frame"]):
        reason = ("unknown_scene_at_phase" if boundary != "continuous" else
                  "changed_global_extent" if (len(following), len(following[0])) != (height, width) else
                  "missing_public_input" if original is None else "observed")
        pigment, pixel, component = None, "unread", "unread"
        if reason == "observed":
            pigment = following[y][x]
            pixel = "held" if pigment == original["pigment"] else "changed"
            if following == frame:
                component = "held"
            else:
                old = parts[original["root"]]
                after, = (group for group in components(following) if (x, y) in group[1])
                component = "held" if after == old else "changed"
        phases.append(dict(phase=index, reason=reason, pigment=pigment, pixel=pixel, component=component))
    trace = dict(event=event["event_id"], before=event["before_ref"], partition=expected["partition"],
                 selected=selected, phases=phases)
    if trace != reported:
        raise ValueError("Click phase reading differs from the original public response")
    relation = check.get("public_relation_feedback")
    binding = (relation or {}).get("binding")
    if relation is not None and (binding is None) != (original is None):
        raise ValueError("Relation feedback lost the visible click input")
    if binding is not None and (binding["point"] != selected["point"] or binding["click_target"] != selected or
            binding["stationary_pointer"] != all(row["component"] == "held" for row in phases)):
        raise ValueError("Relation role continuity inferred an unobserved pointer state")
    return trace
