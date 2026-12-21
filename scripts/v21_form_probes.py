"""Independent matched-shape trials on the public screen after an unchanged click."""
from collections import defaultdict

from tests.bench.v14_numeric_process import components


def ordinary(p):
    return (p["source"] == "intervention" and not p["control"] and p["reason"] == "probe_visible_object"
            and p["action"]["id"] == 6 and not {"slot_probes", "permutation_probe", "pulse_probe"}.intersection(p))


def position(p):
    return p["action"]["x"], p["action"]["y"]


def descriptor(cells):
    xs, ys = zip(*cells)
    x0, y0 = min(xs), min(ys)
    midx, midy = x0 + max(xs), y0 + max(ys)
    center = min(cells, key=lambda p: ((2*p[0]-midx)**2 + (2*p[1]-midy)**2, p))
    return center, frozenset((x-x0, y-y0) for x, y in cells)


def form_probes(history, screen, offers):
    if not history or history[-1][1][0] != 6:
        return {}
    event, (_, u, v), prior, after = history[-1]
    pixels = screen.pixels
    if after.phases is not None or prior.pixels != pixels or after.pixels != pixels:
        return {}
    available = {position(p) for p in offers if ordinary(p)}
    available.difference_update(cmd[1:] for _, cmd, _, _ in history if cmd[0] == 6)
    if len(available) < 3:
        return {}
    groups = {q: (ink, shape, cells) for ink, cells in components(pixels)
              for q, shape in [descriptor(cells)] if q == (u, v) or q in available}
    if (u, v) not in groups:
        return {}
    color, original, _ = groups.pop((u, v))
    source = dict(event=event, point=(u, v), ink=color)
    repeats = {q: dict(source=source, role="repeat") for q, (c, form, _) in groups.items()
               if c == color and form == original}
    if not repeats:
        return {}
    variants = defaultdict(lambda: ([], []))
    for point, (ink, shape, cells) in groups.items():
        if shape == original:
            continue
        rim = {(x+dx, y+dy) for x, y in cells for dx, dy in ((0, 1), (0, -1), (1, 0), (-1, 0))} - cells
        if any(x < 0 or y < 0 or x >= len(pixels[0]) or y >= len(pixels) for x, y in rim):
            continue
        boundary = {pixels[y][x] for x, y in rim}
        if len(boundary) == 1:
            variants[shape, boundary.pop()][int(ink != color)].append(point)
    probes = {}
    for (shape, rim), (same, others) in variants.items():
        if not same or not others:
            continue
        peer = min(others)
        for point in same:
            probes[point] = dict(source=source, role="contrast", peer=peer, color=groups[peer][0],
                                 rim=rim, cells=len(shape))
    return probes | repeats if probes else {}


def form_choice(leaders, tied):
    base = leaders[tied[0]]
    original = base.get("form_probe") or {}
    if original.get("role") != "repeat" or not ordinary(base):
        return None
    domain = set(tied)
    for k in tied:
        candidate = leaders[k]
        test = candidate.get("form_probe") or {}
        if test.get("role") != "contrast" or not ordinary(candidate) or test["source"] != original["source"]:
            continue
        peer = (6, *test["peer"])
        if peer in domain and ordinary(leaders[peer]):
            return k, dict(version=1, without=dict(action=base["action"], question=base["question"]),
                           peer=leaders[peer]["question"], changed_command=True, changed_question=True)
    return None


def bound_trial(arb, action):
    """Bind the selected query, the alternative and its twin to the same offer set."""
    trial = arb["comparison"]["form_experiment"]
    candidates = arb.get("candidates", ())
    choice = arb.get("choice") or {}
    if choice not in candidates or choice["action"] != action or not ordinary(choice):
        return False
    base = trial["without"]
    evidence = choice.get("form_probe") or {}
    if evidence.get("role") != "contrast" or base["action"] == action:
        return False
    for p in candidates:
        if (p["question"] == base["question"] and p["action"] == base["action"]
                and ordinary(p) and p.get("form_probe") == dict(source=evidence["source"], role="repeat")):
            return any(ordinary(q) and q["question"] == trial["peer"]
                       and position(q) == tuple(evidence["peer"]) for q in candidates)
    return False
