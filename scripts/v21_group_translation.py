"""Verify complete associations of public sets without assigning individual identities."""
from collections import defaultdict


def operation(term, output):
    if output == term["fill_color"]:
        return ["constant", 0, 0]
    return ["copy", -term["dx"], -term["dy"]]


def verify_translation_syntax(parts):
    head = parts[0][2][0]
    if (not parts or head["writes"] != [p[:2] for p in parts]
            or any(selectors != [dict(head, pair=[old, new])] or total
                   or op != operation(head, new)
                   for old, new, selectors, op, total in parts)):
        raise ValueError("Partial or reordered group translation")


def translated_partition(term, frame, old, new, op, forms, digest):
    if (term["pair"] != [old, new] or op != operation(term, new)
            or type(term["dx"]) is not int or type(term["dy"]) is not int
            or (term["dx"], term["dy"]) == (0, 0)):
        raise ValueError("Group translation changed its output or read")
    roles = term["roles"]
    ids = [r["template"] for r in roles]
    if (ids != sorted(set(ids)) or not any(len(r["offsets"]) > 1 for r in roles)
            or any(r["color"] == term["fill_color"] for r in roles)):
        raise ValueError("Malformed moving set")
    classes = {(r["color"], r["area"]) for r in roles}
    table = defaultdict(list)
    for color, cells, _, shape in forms:
        if (color, len(cells)) in classes:
            table[digest(shape)].append((color, cells))
    if any(len(table[r["template"]]) != len(r["offsets"]) or not r["offsets"] for r in roles):
        return set()
    pixels = {}
    anchors = {}
    for r in roles:
        at = []
        for c, cells in table[r["template"]]:
            if c != r["color"] or len(cells) != r["area"]:
                return set()
            xs, ys = zip(*cells)
            at.append((min(xs), min(ys)))
            pixels.update(dict.fromkeys(cells, c))
        anchors[r["template"]] = at
    xs, ys = zip(*pixels)
    left, top = min(xs), min(ys)
    for r in roles:
        offsets = sorted([x-left, y-top] for x, y in anchors[r["template"]])
        if offsets != r["offsets"]:
            return set()
    targets = {(x+term["dx"], y+term["dy"]): c for (x, y), c in pixels.items()}
    outputs = defaultdict(set)
    for x, y in pixels.keys() | targets.keys():
        if not (0 <= y < len(frame) and 0 <= x < len(frame[y])):
            return set()
        prior = frame[y][x]
        if (x, y) not in pixels and prior != term["fill_color"]:
            return set()
        color = targets.get((x, y), term["fill_color"])
        outputs[prior, color].add((x, y))
    if term["writes"] != sorted(map(list, outputs)):
        return set()
    if (old, new) not in outputs:
        raise ValueError("Group translation output escaped its domain")
    return outputs[old, new]
