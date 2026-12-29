"""Independent receipt-level audit. This reads the public directory only."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from scripts.v14_public_prefix import ordered_event_paths, public_blob, read_public_check, receipt_boundary
from scripts.v21_common_actions import binding, require, verify_selection
from scripts.v21_inverse_actions import verify_relation_windows
from scripts.v21_operator_monitor import check_common_admission, reset_primitive_schedule
from tests.bench.v21_common_replay import check_motion, edits, grade
from tests.bench.v21_common_sdk import evaluate, initial


def section_span(section, history, before, available):
    """Rebuild the full band, including adjacent lines participating in each crossing."""
    axis = section["axis"] - 1
    extent = before.shape[1-axis]
    value = section["value"]
    spans = []
    sources = []
    for ref, (_, prior, result) in history.items():
        if prior.shape != before.shape or result.shape != before.shape:
            continue
        changes = prior != result
        if changes.sum() <= min(before.shape):
            continue
        net = int((result == value).sum())-int((prior == value).sum())
        if net < min(before.shape):
            continue
        changed = np.count_nonzero(changes, axis=1-axis)
        added = np.count_nonzero(changes & (result == value), axis=1-axis)
        lines = np.flatnonzero(added > 1)
        if len(lines) < 2:
            continue
        lo, hi = int(lines[0]), int(lines[-1])
        if 2*net < (hi-lo+1)*extent:
            continue
        while lo and 4*changed[lo-1] >= extent:
            lo -= 1
        while hi+1 < len(added) and 4*changed[hi+1] >= extent:
            hi += 1
        spans.append((lo, hi))
        sources.append(ref)
    require(sources == section["sources"] and len(sources) >= 2 and set(sources) <= available,
            "incomplete section history")
    return min(x for x, _ in spans), max(y for _, y in spans)


def check_surround(section, history, available, before, command, mask):
    """Recompute the historical nearest source, reference distance and transfer eligibility."""
    require(history is not None and "surround" in section, "missing section witness")
    lo, hi = section_span(section, history, before, available)
    free = np.ones(before.shape, dtype=bool)
    for x, y in mask:
        free[y, x] = False
    outside = free.copy()
    np.swapaxes(outside, 0, section["axis"]-1)[lo:hi+1] = False
    candidates = {}
    closest = before.size+1
    selected = None
    for ref, (key, prior, result) in history.items():
        if tuple(key) != tuple(command) or prior.shape != before.shape or result.shape != before.shape:
            continue
        change = prior != result
        changed = int(change.sum())
        if changed <= before.size//6:
            continue
        candidates[ref] = prior, result
        # A source carrying a rare pigment must bind it at the input.
        counts = np.bincount(prior.ravel(), minlength=256)
        rare = (counts > 0) & (counts**2 <= min(before.shape))
        mismatch = prior != before
        anchors = change & free & rare[prior]
        if (not anchors.any() or (free & mismatch & rare[before]).any()
                or 2*int((mismatch & anchors).sum()) > int(anchors.sum())):
            continue
        distance = int((mismatch & outside).sum())
        if 2*distance < changed and distance < closest:
            closest, selected = distance, ref
    witness = None
    if selected is not None:
        prior, result = candidates[selected]
        support = [selected]
        result_cost = int(((before != result) & outside).sum())
        groups = len(set(zip(before[outside].tolist(), prior[outside].tolist(), result[outside].tolist())))
        if closest == 0:
            status = "same"
        elif result_cost <= closest:
            status = "near_result"
        else:
            for ref, (a, b) in candidates.items():
                if (ref != selected and not (((a != prior) | (b != result)) & outside).any()):
                    support.append(ref)
                    break
            status = "repeated" if len(support) > 1 else "unconfirmed"
        witness = dict(version=1, status=status, support=support, band=[lo, hi],
                       size=int(outside.sum()), groups=groups, origin=closest, result=result_cost)
    allowed = witness is not None and witness["status"] in ("same", "repeated")
    require(set(candidates) <= available and section["surround"] == witness
            and (section["mode"] == "replaced") == allowed
            and (not allowed or section["source"] == selected), "incorrect section transfer witness")


def check_section(section, sweeps, available, before, command, *, history=None, version=0):
    clock = {}
    h, w = before.shape
    for definition in sweeps:
        x, y, dx, dy, length, old, new = definition["axis"]
        q, delta = definition["q"], definition["delta"]
        require(abs(dx)+abs(dy) == 1 and 0 <= q <= q+delta <= length and old != new, "invalid clock")
        for k in range(length):
            u, v = x+k*dx, y+k*dy
            require(0 <= u < w and 0 <= v < h and before[v, u] == (new if k < q else old),
                    "unbound clock input")
            target = new if k < q+delta else old
            clock[u, v] = target if clock.get((u, v), target) == target else -1
    mask = {p for p, value in clock.items() if value >= 0}
    value = section["value"]
    count = int((before == value).sum())-sum(int(before[y, x] == value) for x, y in mask)
    require(mask and section["axis"] in (1, 2) and count == section["occupancy"], "invalid section read")
    phase = section["phase"]
    require(phase["period"] >= 1 and 0 <= phase["phase"] < phase["period"]
            and phase["onset"] >= 1 and phase["age"] >= 1
            and phase["active"] == (phase["tick"] % phase["period"] == phase["phase"]),
            "invalid section phase")
    advance = command[0] in section["commands"] and phase["active"] and (
        count > section["base"] or phase["age"] == phase["onset"])
    support = set(section["sources"])
    require(len(support) >= 2 and support <= available and set(phase["exceptions"]) <= support
            and section["advance"] == advance, "unbound section")
    source, mode = section["source"], section["mode"]
    require(mode in ("bound", "waiting", "unknown", "replaced", "retained", "unresolved")
            and ((source in available if mode in ("bound", "replaced", "retained") else source is None))
            and (mode != "bound" or (source in support and advance))
            and (mode == "bound" or section["offset"] == 0)
            and (mode != "waiting" or not advance) and (mode != "unknown" or advance),
            "invalid section placement")
    if version >= 44:
        check_surround(section, history, available, before, command, mask)
    else:
        require("surround" not in section, "unversioned section witness")


def check_block(block, available, before, programs):
    sources = set(block["sources"])
    require(len(sources) >= 2 and sources <= available and block["source"] in sources,
            "unbound block support")
    require(programs["sweeps"] and not programs["projected"] and programs["exterior"] is None
            and programs["section"] is None, "overlapping block model")
    w, h = block["w"], block["h"]
    dx, dy = block["dx"], block["dy"]
    mode, location = block["mode"], block["location"]
    require(w > 0 and h > 0 and w*h > 1 and (abs(dx), abs(dy)) in ((w, 0), (0, h))
            and 0 <= block["new"] <= 255 and 0 <= block["old"] <= 255 and block["new"] != block["old"],
            "invalid block stride")
    require(mode in ("step", "edge", "barrier", "stopped") and (location is None) == (mode == "edge"),
            "invalid block outcome")
    require(block["counterexample"] in available if mode == "stopped" else block["counterexample"] is None,
            "invalid block stop")
    if location is not None:
        x, y = location
        for i, j, colour in ((x, y, block["old"]), (x-dx, y-dy, block["new"])):
            require(0 <= i <= before.shape[1]-w and 0 <= j <= before.shape[0]-h and
                    int((before[j:j+h, i:i+w] == colour).sum())*2 > w*h, "incorrect block input")
        region = before[y:y+h, x:x+w] == block["old"]
        require((not region.any(axis=1 if dx == 0 else 0).all()) == (mode == "barrier"),
                "incorrect block barrier")


def check_dwell(sweep, available, before, command):
    proof = sweep["dwell"]
    levels, stride, q = proof["durations"], sweep["stride"], sweep["q"]
    x, y, dx, dy, length, old, new = sweep["axis"]
    require(stride > 0 and q == stride * (len(levels) - 1) and len(levels) >= 4
            and q < length and abs(dx) + abs(dy) == 1 and old != new, "bad dwell phase")
    require(all(0 <= y + k*dy < before.shape[0] and 0 <= x + k*dx < before.shape[1]
                and before[y + k*dy, x + k*dx] == (new if k < q else old)
                for k in range(length)), "wrong visible frontier")
    active, idle = set(proof["active"]), set(proof["idle"])
    sources = set(proof["sources"])
    require(len(active) >= 2 and idle and not active & idle and len(sources) >= sum(bool(n) for n in levels)
            and sources <= available and len(sources) == len(proof["sources"])
            and sweep["active"] >= len(sources), "unbound dwell sample")
    past = levels[:-1]
    cost = min(past)
    require(cost >= 2 and max(past) <= cost + 1 and levels[-1] >= 0, "invalid durations")
    if past.count(cost + 1) >= 2:
        # Independently enumerate cumulative crossings under the two adjacent rates.
        for den in range(1, len(levels)):
            num = min(den * sum(past[:k]) // k for k in range(1, len(levels)))
            if all(-(-k * num // den) == sum(past[:k]) for k in range(1, len(levels))):
                cost = -(-len(levels) * num // den) - sum(past)
                break
        else:
            raise ValueError("incompatible crossing rate")
    cost = levels[-1] or cost
    paid = proof["paid"]
    require(proof["cost"] == cost and 0 <= paid <= sweep["observations"] - sum(levels)
            and sweep["delta"] == (min(stride, length - q) if command[0] in active and paid + 1 >= cost else 0),
            "invalid dwell advance")


def check_interval(sweep, available, before):
    proof = sweep["interval"]
    series, phase = proof["advances"], proof["phase"]
    sources = proof["sources"]
    x, y, dx, dy, length, old, new = sweep["axis"]
    stride, q, delta = sweep["stride"], sweep["q"], sweep["delta"]
    require(abs(dx)+abs(dy) == 1 and stride > 0 and 0 <= q < length and old != new
            and not (q % stride or length % stride or delta % stride)
            and type(phase) is int and 0 <= phase <= len(series) and all(type(k) is int and k >= 0 for k in series)
            and 0 in series and 0 < sum(series) <= length//stride
            and len(series) == len(sources) == len(set(sources)) <= sweep["observations"]
            and set(sources) <= available and 2 <= sweep["distinct"] <= sweep["active"] <= sweep["observations"]
            and sum(v > 0 for v in series) <= sweep["active"], "invalid interval evidence")
    total = sum(series)
    height, width = before.shape
    for k in range(length):
        i, j = x+k*dx, y+k*dy
        require(0 <= i < width and 0 <= j < height and before[j, i] == (new if k < q else old),
                "incorrect interval binding")
    extent = length // stride
    bound = 2*extent*next(i for i, v in enumerate(series, 1) if v)

    def position(k, ticks):
        whole, rest = divmod(k*extent, ticks)
        return whole + int(rest*2 >= ticks)

    # Restrict the domain before comparing all individual observations.
    possible = [d for d in range(len(series), bound+1) if position(phase, d)*stride == q
                and position(len(series), d) == total]
    fits = [d for d in possible if all(position(i+1, d)-position(i, d) == v for i, v in enumerate(series))]
    lo, hi = proof["lo"], proof["hi"]
    require(type(lo) is int and type(hi) is int and 0 < lo <= hi <= bound and fits == list(range(lo, hi+1))
            and {position(phase+1, d)*stride-q for d in fits} == {delta}, "ambiguous interval projection")


def check_endpoint(sweep, available, before):
    data = sweep["endpoint"]
    x, y, dx, dy, length, old, new = sweep["axis"]
    sources, series = data["sources"], data["advances"]
    q, stride, phase = sweep["q"], sweep["stride"], data["phase"]
    require(stride > 0 and length > 0 and length % stride == 0 and 0 <= q < length and old != new
            and abs(dx)+abs(dy) == 1 and len(set(sources)) == len(sources) == len(series)
            and set(sources) <= available and len(series) <= sweep["active"] <= sweep["observations"]
            and len(set(series)) > 1 and 0 <= phase <= len(series) and all(type(k) is int and k > 0 for k in series),
            "invalid finite clock evidence")
    rows, cols = before.shape
    for k in range(length):
        i, j = x+k*dx, y+k*dy
        require(0 <= i < cols and 0 <= j < rows and before[j, i] == (new if k < q else old),
                "incorrect finite clock binding")
    # Independent finite search, using division with remainder instead
    # of the integer interval intersection used by the generator.
    extent = length // stride

    def position(k, duration):
        value, remaining = divmod(k*extent, duration)
        return value + int(2*remaining >= duration)

    fits = [d for d in range(len(series), extent+1)
            if all(position(k+1, d)-position(k, d) == v for k, v in enumerate(series))]
    require(fits == [data["ticks"]] and q == stride*position(phase, data["ticks"])
            and q+sweep["delta"] == stride*position(phase+1, data["ticks"]), "invalid finite clock inverse")


def check_footprint(programs, available, before, command, final):
    model = programs["footprint"]
    support = set(model["support"])
    require(command[0] in range(1, 6) and len(support) >= 2 and support <= available
            and model["source"] in support and programs["sweeps"] and programs["section"] is None
            and programs["block"] is None and programs["exterior"] is None, "invalid footprint support")
    x, y, w, h, ink, bg, dx, dy = (model[k] for k in ("x", "y", "w", "h", "ink", "bg", "dx", "dy"))
    rows, cols = before.shape
    require(0 < w <= cols and 0 < h <= rows and w*h > 1 and 0 <= x <= cols-w and 0 <= y <= rows-h
            and ink != bg and np.count_nonzero(before == ink) == w*h
            and (before[y:y+h, x:x+w] == ink).all() and ((dx == 0) != (dy == 0)), "invalid footprint")
    u, v = x+dx, y+dy
    inside = 0 <= u <= cols-w and 0 <= v <= rows-h
    denial = model["counterexample"]
    require(denial is None or denial in available - support, "unknown stop witness")
    mode = "edge" if not inside else "stopped" if denial is not None else "step"
    require(model["mode"] == mode, "incorrect footprint stop")
    after = before.copy()
    if mode == "step":
        after[y:y+h, x:x+w] = bg
        require((after[v:v+h, u:u+w] == bg).all(), "obstructed landing")
        after[v:v+h, u:u+w] = ink
    clock = set()
    for sweep in programs["sweeps"]:
        a, b, sx, sy, length = sweep["axis"][:5]
        clock.update((a+i*sx, b+i*sy) for i in range(length))
    expected = {(i, j, before[j, i], after[j, i]) for j, i in zip(*np.nonzero(before != after))}
    require({e for e in expected if e[:2] not in clock} == {e for e in final if e[:2] not in clock},
            "incorrect footprint edits")


def check_contact(programs, available, before, command, final):
    contact = programs["contact"]
    rows, cols = before.shape
    x, y = contact["src"]
    u, v = contact["dst"]
    w, h, ink = contact["w"], contact["h"], contact["ink"]
    i, j = contact["offset"]
    _, a, b = command
    sources, near = set(contact["sources"]), set(contact["near"])
    require(command[0] == 6 and len(sources) >= 2 and (sources | near) <= available
            and programs["sweeps"] and all(programs[name] is None for name in (
                "section", "block", "exterior", "footprint")), "invalid contact source")
    require(w*h > 1 and 0 <= i < w and 0 <= j < h and 0 <= a < cols and 0 <= b < rows
            and 0 <= x <= cols-w and 0 <= y <= rows-h and (before[y:y+h, x:x+w] == ink).all()
            and (u, v) == (min(cols-w, max(0, a-i)), min(rows-h, max(0, b-j))), "invalid contact offset")
    clock = set()
    for sweep in programs["sweeps"]:
        cx, cy, dx, dy, length = sweep["axis"][:5]
        clock.update((cx+k*dx, cy+k*dy) for k in range(length))
    d, n, threshold = contact["maxpos"], contact["negative"], contact["threshold"]
    witness = contact["failure"]
    require(d >= 0 and ((n is None and witness is None) or
            (n is not None and n > d and witness in available - sources)), "invalid contact refusal")
    expected = w*h*d if n is None else min(w*h*d, d - (d-n)//(w*h))
    require(threshold == expected, "bad contact distance")
    mode = contact["mode"]
    if mode == "idle":
        require(not final and (near or (a, b) in clock), "missing pause evidence")
    else:
        distance = (x+i-a)**2 + (y+j-b)**2
        require(mode == ("far" if distance > threshold else "placed"), "bad contact mode")
        if mode == "far":
            require(all(e[:2] in clock for e in final), "out-of-range edit")
        else:
            writes = {(i, j): value for i, j, old, value in final}
            require(all((i, j) in clock or writes.get((i, j), before[j, i]) == ink
                        for i in range(u, u+w) for j in range(v, v+h)), "missing contact member")


def check_pair(programs, available, before, command, final):
    proof = programs["pair"]
    support = set(proof["support"])
    require(command[0] in range(1, 6) and proof["source"] in support and support <= available
            and programs["sweeps"] and all(programs.get(k) is None for k in
            ("section", "block", "footprint", "exterior", "contact", "orient")), "invalid pair evidence")
    a, b, swap = proof["direction"]
    require(a in (-1, 1) and b in (-1, 1) and type(swap) is bool, "invalid paired axes")

    def transform(x, y):
        return (a*y, b*x) if swap else (a*x, b*y)

    origins, src, dst, shifts, forms = (proof[k] for k in ("origins", "before", "positions", "shift", "forms"))
    require(all(len(v) == 2 for v in (origins, src, dst, shifts, forms)), "incomplete pair")
    first, second = shifts
    require(tuple(second) == transform(*first) and first != [0, 0], "inconsistent pair motion")
    for points in (src, dst):
        delta = [(x-u, y-v) for (x, y), (u, v) in zip(points, origins)]
        require(delta[1] == transform(*delta[0]), "inconsistent paired positions")
    require(all((u-x, v-y) == tuple(step) for (x, y), (u, v), step in zip(src, dst, shifts)),
            "incorrect pair shift")
    height, width = before.shape
    clock = independent_mask(programs)
    paint = [{}, {}]
    for points, layers in zip((src, dst), paint):
        for (x, y), form in zip(points, forms):
            require(len(form) > 1 and len(form) == len({(i, j) for i, j, z in form})
                    and min(i for i, j, z in form) == min(j for i, j, z in form) == 0, "invalid pair form")
            for i, j, value in form:
                layers.setdefault((x+i, y+j), set()).add(value)

    def interior(p):
        return 0 <= p[0] < width and 0 <= p[1] < height

    old, new = paint
    require(all(map(interior, old)), "paired input outside frame")
    step = all(interior(p) and p not in clock for p in new)
    require(proof["mode"] == ("step" if step else "held"), "incorrect pair stop")
    pause = proof["pause"]
    require(pause is None or not step and pause in available - support and not final, "unknown pair rejection")
    members = old.keys() | new.keys() if step else set(old)
    rows = proof["layers"]
    require(len(rows) == len(members) and {(x, y) for x, y, bg, v in rows} == members, "missing pair layers")
    after = before.copy()
    for x, y, bg, value in rows:
        require(before[y, x] in old.get((x, y), set()) | {bg} and
                (value in new.get((x, y), set()) | {bg} if step else value == before[y, x]),
                "incorrect pair composition")
        after[y, x] = value
    check_object_writes(programs, before, after, final)


def check_group_claim(claim, version):
    minimum = {"track": 17, "contact": 19, "transfer": 21, "extension": 22, "facing": 24, "widget": 25, "occlusion": 26, "transit": 30, "transit_panel": 31, "alignment": 35, "route": 37, "marker": 38, "foreground": 40, "exchange": 41}
    kind = claim["kind"]
    require(kind in minimum and version >= minimum[kind], "unknown group binding")
    if kind in ("widget", "occlusion", "alignment", "route", "marker", "foreground", "exchange"):
        require(claim["support"] and set(claim["support"]) <= set(claim["reads"])
                and len(set(claim["support"])) == len(claim["support"]), "unbound group evidence")
    if kind == "marker" and claim["status"] == "ambiguous":
        require(not claim["edits"] and not claim["held"] and claim["counterexamples"]
                and set(claim["counterexamples"]) <= set(claim["reads"]) and claim.get("motion") is None,
                "ambiguous marker needs two read bindings and no effect")
        return
    if kind in ("route", "marker"):
        require(claim.get("motion") is None, "unexpected group direction")
    if kind == "alignment" and claim["status"] == "ambiguous":
        require(not claim["edits"] and not claim["held"] and not claim["counterexamples"]
                and claim.get("motion") is None, "ambiguous alignment cannot write")
        return
    if kind == "occlusion" and claim["status"] == "unconfirmed":
        require(not claim["edits"] and not claim["held"] and not claim["counterexamples"]
                and claim.get("motion") is None, "unconfirmed cover cannot write")
        return
    if claim["status"] == "counterexample":
        require(kind in ("contact", "transfer", "extension", "facing", "widget", "occlusion", "transit", "transit_panel", "alignment", "route", "marker", "foreground", "exchange")
                and (kind in ("widget", "occlusion", "alignment", "route", "marker", "foreground", "exchange") or not claim["support"]) and not claim["held"]
                and not claim["edits"] and claim["counterexamples"]
                and set(claim["counterexamples"]) <= set(claim["reads"]), "invalid group refusal")
        return
    if kind == "exchange":
        require(not claim["held"] and claim.get("motion") is None and len(claim["edits"]) > 1, "invalid exchange")
    elif kind == "foreground":
        motion = claim.get("motion")
        require(isinstance(motion, list) and len(motion) == 3 and all(type(v) is int for v in motion)
                and 0 <= motion[0] < 4 and len(claim["support"]) >= 2, "invalid foreground binding")
    elif kind in ("facing", "occlusion"):
        motion = claim.get("motion")
        require(motion is not None and len(motion) == 2 and all(type(v) is int for v in motion)
                and set(claim["support"]) <= set(claim["reads"]), "unbound direction")
    elif kind in ("transit", "transit_panel"):
        motion = claim.get("motion")
        require(isinstance(motion, list) and motion
                and all(isinstance(pair, list) and len(pair) == 2 and all(type(v) is int for v in pair)
                        for pair in motion)
                and set(claim["support"]) <= set(claim["reads"]), "unbound transit")
    elif kind not in ("widget", "alignment", "route", "marker", "foreground", "exchange"):
        require(claim["reads"] == claim["support"], "incomplete group reading")
    require(claim["status"] in ("issued", "conflict") and claim["support"]
            and len(set(claim["support"])) == len(claim["support"])
            and not claim["counterexamples"]
            and (claim["edits"] or claim["held"]), "invalid group evidence")


def independent_mask(programs):
    result = set()
    for sweep in programs["sweeps"]:
        x, y, dx, dy, count = sweep["axis"][:5]
        result.update((x+k*dx, y+k*dy) for k in range(count))
    return result


def check_object_writes(programs, before, after, final):
    mask = independent_mask(programs)
    expected = {(x, y, before[y, x], after[y, x]) for y, x in zip(*np.nonzero(before != after))}
    require({e for e in expected if e[:2] not in mask} == {e for e in final if e[:2] not in mask},
            "incorrect generated object edits")


def check_orient(programs, available, before, command, final):
    proof = programs["orient"]
    support = set(proof["support"])
    require(command[0] in range(1, 6) and proof["source"] in available and support and support <= available
            and programs["sweeps"] and all(programs.get(k) is None for k in
            ("section", "block", "footprint", "exterior", "contact")), "invalid orientation support")
    dx, dy = proof["direction"]
    x, y = proof["origin"]
    w, h = proof["extent"]
    height, width = before.shape
    require(abs(dx)+abs(dy) == 1 and 0 < w <= width and 0 < h <= height
            and 0 <= x <= width-w and 0 <= y <= height-h, "invalid pose")
    reading = proof["reading"]
    after = before.copy()
    if reading is None:
        require(proof["mode"] == "held", "missing orientation reading")
        check_object_writes(programs, before, after, final)
        return
    a, b, swap = reading["transform"]
    require(proof["mode"] == "step" and reading["event"] in support and a in (-1, 1)
            and b in (-1, 1) and type(swap) is bool and type(reading["inverse"]) is bool,
            "invalid orientation reading")
    bg = reading["background"]
    u, v = reading["offset"]

    def transform(p, q):
        return (a*q, b*p) if swap else (a*p, b*q)

    def reading_map(key, off_x=0, off_y=0):
        cells = reading[key]
        result = {transform(i+off_x, j+off_y): ink for i, j, ink in cells}
        require(cells and len(cells) == len(result) and bg not in result.values()
                and min(i for i, j, z in cells) == min(j for i, j, z in cells) == 0,
                "invalid pose members")
        return result

    start, end = reading_map("input"), reading_map("output", u, v)
    require(len(start) != len(end) and set(start.values()) == set(end.values()), "invalid orientation colours")
    left, top = (min(p[k] for p in start) for k in range(2))
    require(max(i for i, j in start)-left+1 == w and max(j for i, j in start)-top+1 == h, "invalid extent")
    ox, oy = x-left, y-top
    for (i, j), ink in start.items():
        require(before[oy+j, ox+i] == ink, "invalid orientation input")
        after[oy+j, ox+i] = bg
    for (i, j), ink in end.items():
        require(0 <= ox+i < width and 0 <= oy+j < height and after[oy+j, ox+i] == bg,
                "invalid orientation landing")
        after[oy+j, ox+i] = ink
    vx, vy = (min(p[k] for p in end) + max(p[k] for p in end) - min(p[k] for p in start)
              - max(p[k] for p in start) for k in range(2))
    require((abs(vx) > abs(vy) and dx*vx > 0 or abs(vy) > abs(vx) and dy*vy > 0),
            "invalid orientation direction")
    check_object_writes(programs, before, after, final)


def check_heading(programs, available, before, command, final):
    p = programs["heading"]
    support, bg = p["support"], p["background"]
    require(command[0] in range(1, 6) and p["source"] in support and set(support) <= available
            and len(set(support)) == len(support) and programs["sweeps"]
            and all(programs.get(k) is None for k in ("block", "footprint", "exterior", "contact", "orient", "pair")),
            "invalid heading evidence")
    x, y = p["origin"]
    dx, dy = p["step"]
    require((dx == 0) != (dy == 0) and 0 <= bg <= 255, "invalid heading axis")
    old = {(i, j): v for i, j, v in p["form"]}
    new = {(i, j): v for i, j, v in p["output"]}
    require(len(old) == len(p["form"]) == len(p["output"]) > 1 and old.keys() == new.keys()
            and Counter(old.values()) == Counter(new.values()) and len(set(old.values())) > 1
            and bg not in old.values() and min(i for i, j in old) == min(j for i, j in old) == 0,
            "invalid pose correspondence")
    h, w = before.shape
    a, b = max(i for i, j in old)+1, max(j for i, j in old)+1
    require(all(0 <= x+i < w and 0 <= y+j < h and before[y+j, x+i] == v
                for (i, j), v in old.items()), "unread pose member")
    x2, y2 = x+dx, y+dy
    free = all(0 <= x2+i < w and 0 <= y2+j < h and before[y2+j, x2+i] == bg for i, j in old)
    gap_x = range(a) if not dx else range(min(0, dx)+a, max(0, dx))
    gap_y = range(b) if not dy else range(min(0, dy)+b, max(0, dy))
    domain = [(i, j) for i in gap_x for j in gap_y]
    passages = p["paths"]
    require(passages and all([(i, j) for i, j, v in path] == domain
                             and all(0 <= v <= 255 for i, j, v in path) for path in passages),
            "incorrect connector domain")
    passage = [[i, j, int(before[y+j, x+i])] for i, j in domain] if free else []
    move = free and passage in passages
    require(p["passage"] == passage and p["mode"] == ("step" if move else "held"), "wrong connector decision")
    expected = before.copy()
    if move:
        for i, j in old:
            expected[y+j, x+i] = bg
        for (i, j), v in new.items():
            expected[y2+j, x2+i] = v
    band = p.get("front")
    section = programs.get("section")
    vertical = bool(dx)
    start = y if vertical else x
    low, high = start, start+(b if vertical else a)-1
    kept = set()
    if band is not None:
        limit = h if vertical else w
        anchor = band["anchor"]
        u, v = anchor+band["before"], anchor+band["after"]
        require(section and section["mode"] == "bound" and section["axis"] == (1 if vertical else 2)
                and 0 <= u <= anchor <= v < limit and v-u+1 == len(band["binds"]) == len(band["lines"])
                and set(band["binds"]) <= set(section["sources"]) <= available
                and all(0 <= i < limit for i in band["lines"]), "unbound advancing section")
        kept = {tuple(k) for k in band["kept"]}
        require(len(kept) == len(band["kept"]) and all(0 <= i < w and 0 <= j < h
                and u <= (j if vertical else i) < anchor and expected[j, i] != bg for i, j in kept),
                "bad transparent cells")
    result = {(i, j): value for i, j, prior, value in final}
    mask = independent_mask(programs)
    # Whole motion lines are claimed. An advancing front supersedes the
    # provisional pose inside its support, except on witnessed transparent cells.
    for j in range(h):
        for i in range(w):
            line = j if vertical else i
            if (i, j) in mask:
                continue
            if band is None:
                if not low <= line <= high:
                    continue
            elif u <= line <= v and (i, j) not in kept:
                continue
            require(result.get((i, j), before[j, i]) == expected[j, i], "inconsistent heading output")

def check_generation(ticket, before, command, *, history=None, clock_history=None,
                     order_history=None, phase_predictions=None, common_underlay=None):
    forecast = ticket["forecast"]
    trace = ticket["generation"]
    available = set(ticket["reads"])
    require(tuple(forecast["command"]) == tuple(command), "incorrect generated command")
    require(trace["version"] == 2, "unknown generation format")
    programs = trace["programs"]
    for sweep in programs["sweeps"]:
        if sweep.get("mode") == "interval" or "interval" in sweep:
            require(ticket.get("version", 0) >= 29 and sweep.get("mode") == "interval"
                    and "interval" in sweep, "incorrect interval protocol")
            check_interval(sweep, available, before)
        if sweep.get("mode") == "endpoint" or "endpoint" in sweep:
            require(ticket.get("version", 0) >= 23 and sweep.get("mode") == "endpoint"
                    and "endpoint" in sweep, "invalid endpoint protocol")
            check_endpoint(sweep, available, before)
        if sweep.get("mode") == "dwell" or "dwell" in sweep:
            require(ticket.get("version", 0) >= 12 and sweep.get("mode") == "dwell"
                    and "dwell" in sweep, "invalid dwell protocol")
            check_dwell(sweep, available, before, command)
    if ticket.get("version", 0) >= 9:
        require("section" in programs, "missing section trace")
    section = programs.get("section")
    if section is not None:
        check_section(section, programs["sweeps"], available, before, command,
                      history=history if clock_history is None else clock_history,
                      version=ticket.get("version", 0))
    if ticket.get("version", 0) >= 11:
        require("block" in programs, "missing block trace")
    block = programs.get("block")
    if block is not None:
        check_block(block, available, before, programs)
    height, width = before.shape

    def domain(rows):
        writes = set()
        for phase, x, y, old, new in rows:
            require(phase == 0 and 0 <= x < width and 0 <= y < height and old == before[y, x]
                    and old != new and 0 <= new <= 255, "invalid generated site")
            writes.add((x, y, old, new))
        require(len({e[:2] for e in writes}) == len(rows), "repeated generated site")
        return writes

    final = domain([e for e in forecast["edits"] if e[0] == 0])
    if ticket.get("version", 0) >= 42:
        from scripts.v21_ordered import check_order
        require("ordered" in trace, "missing ordered commitment")
        require((trace["ordered"]["status"] == "induced_hold") ==
                (ticket.get("version", 0) >= 50 and ticket.get("holding") is not None), "unsigned hold")
        if trace["ordered"]["status"] == "process":
            info = ticket.get("information")
            require(ticket["version"] >= 46 and info and info["mode"] == "repeated" and info["applied"]
                    and info["support"] == trace["ordered"]["sources"], "unverified process")
        result = check_order(trace["ordered"], before, final, forecast["expects_empty"],
                             available, command, order_history)
        if phase_predictions is not None:
            phase_predictions.extend(result)
    if ticket.get("version", 0) >= 48:
        # ProcessAudit checks the additional operator against the raw
        # predecessor. Verify every underlying stage on its own output.
        from scripts.v21_transport_audit import original_domain
        final = original_domain(ticket, final)
    if ticket.get("version", 0) >= 49:
        from scripts.v21_viewport_audit import original_domain as before_registration
        require("registration" in ticket, "missing registration field")
        final = before_registration(ticket, before, command, final, order_history)
    elif ticket.get("version", 0) >= 42:
        require(trace["ordered"]["status"] not in ("registered", "incomplete_view"),
                "unversioned view")
    if ticket.get("version", 0) >= 56:
        from scripts.v22_commitment import original_domain as before_operational
        final = before_operational(ticket, final)
        if common_underlay is not None:
            require(final == common_underlay, "changed input before operational composition")
        elif (trace.get("operational") or {}).get("version", 1) >= 2:
            from scripts.v22_commitment import comparison_ticket
            other = comparison_ticket(ticket)
            if other is not None:
                check_generation(other, before, command, history=history, clock_history=clock_history,
                                 order_history=order_history, common_underlay=final)
    if ticket.get("version", 0) >= 34:
        require("transfer" in programs, "missing common transfer trace")
    if programs.get("transfer") is not None:
        from scripts.v21_transfer_audit import check_common_transfer
        require(ticket.get("version", 0) >= 34 and not any(programs.get(k) for k in
                ("exterior", "section", "block", "footprint", "contact", "orient", "pair", "heading")),
                "incompatible common transfer")
        check_common_transfer(programs["transfer"], before, command, final, available, history)
    if ticket.get("version", 0) >= 27:
        require("heading" in programs, "missing heading trace")
    if programs.get("heading") is not None:
        require(ticket.get("version", 0) >= 27, "incorrect heading protocol")
        check_heading(programs, available, before, command, final)
    if ticket.get("version", 0) >= 20:
        require("pair" in programs, "missing pair trace")
    if programs.get("pair") is not None:
        require(ticket.get("version", 0) >= 20, "incorrect pair protocol")
        check_pair(programs, available, before, command, final)
    if ticket.get("version", 0) >= 18:
        require("orient" in programs, "missing orientation trace")
    if programs.get("orient") is not None:
        require(ticket.get("version", 0) >= 18, "incorrect orientation protocol")
        check_orient(programs, available, before, command, final)
    if ticket.get("version", 0) >= 16:
        require("contact" in programs, "missing contact trace")
    if programs.get("contact") is not None:
        require(ticket.get("version", 0) >= 16, "incorrect contact protocol")
        check_contact(programs, available, before, command, final)
    if ticket.get("version", 0) >= 14:
        require("footprint" in programs, "missing footprint trace")
    if programs.get("footprint") is not None:
        require(ticket.get("version", 0) >= 14, "incorrect footprint protocol")
        check_footprint(programs, available, before, command, final)
    added, removed = domain(trace["proposed"]), domain(trace["removed"])
    certified = domain(forecast["confirmed"])
    require(added <= final and not removed & final, "broken generation delta")
    require(certified <= final - added and len(certified) == forecast["proven"], "unproven generated write")
    prior = (final - added) | removed
    if any(s.get("mode") == "quantized" or "quantized" in s for s in programs["sweeps"]):
        from scripts.v21_quantized_sweeps import check_quantized
        require(ticket.get("version", 0) >= 39, "unexpected quantized clock")
        check_quantized(programs["sweeps"], available, before, command, prior, final,
                        history if clock_history is None else clock_history, bindings=programs["bindings"],
                        version=ticket["version"])
    require(len({e[:2] for e in prior}) == len(prior), "ambiguous prior forecast")
    require(set(programs["projected"]) <= available, "unbound projection")
    require(not programs["projected"] or programs["sweeps"] and not programs["bindings"],
            "projection without independent sweep")
    issued, retained = set(), set()
    linked = False
    family = None
    for claim in programs["bindings"]:
        for name in ("support", "reads", "counterexamples"):
            require(set(claim[name]) <= available, "unbound member claim")
        proposals = domain(claim["edits"])
        if claim.get("kind") == "family":
            from scripts.v21_family_audit import check_family
            require(family is None and len(programs["bindings"]) == 1
                    and programs.get("exterior") and programs["exterior"].get("family")
                    and not programs.get("projected"), "ambiguous family proposal")
            family = claim
            check_family(ticket.get("version", 0), claim, programs["exterior"], command, before)
        if claim.get("kind") == "exchange":
            from scripts.v21_panel_exchange import check_exchange
            check_exchange(claim, programs["sweeps"], before, command, history if clock_history is None else clock_history)
        if claim.get("kind") in ("track", "contact", "transfer", "extension", "facing", "widget", "occlusion", "transit", "transit_panel", "alignment", "route", "marker", "foreground", "exchange"):
            check_group_claim(claim, ticket.get("version", 0))
        if claim.get("kind") == "indexed":
            require(ticket.get("version", 0) >= 15
                    and claim["status"] in ("issued", "unconfirmed", "counterexample", "conflict")
                    and (set(claim["support"]) | set(claim["counterexamples"])) <= set(claim["reads"])
                    and not set(claim["support"]) & set(claim["counterexamples"])
                    and (claim["status"] == "counterexample") == bool(claim["counterexamples"]),
                    "invalid indexed patch")
        if claim.get("kind") == "rigid":
            motion = claim.get("motion")
            require(ticket.get("version", 0) >= 13 and set(claim["support"]) <= set(claim["reads"])
                    and not set(claim["counterexamples"]) & set(claim["support"]), "unbound rigid support")
            require(motion is None or len(motion) == 3 and all(type(n) is int for n in motion)
                    and 0 <= motion[0] < 4, "invalid rigid motion")
        if claim["status"] == "issued":
            require(claim["support"], "member without support")
            issued.update(proposals)
            linked |= claim.get("kind") == "linked"
            for phase, x, y, old, new in claim.get("held", []):
                require(phase == 0 and 0 <= x < width and 0 <= y < height and old == before[y, x] == new
                        and claim["kind"] in ("family", "linked", "convergence", "rigid", "indexed", "track", "contact", "transfer", "extension", "facing", "widget", "occlusion", "transit", "transit_panel", "alignment", "route", "marker", "foreground", "exchange"),
                        "invalid held member")
                if claim["kind"] == "convergence":
                    require(ticket.get("version", 10) >= 10 and len(set(claim["support"])) >= 2,
                            "unbound convergent hold")
                retained.add((x, y))
    outside = programs.get("exterior")
    if outside is not None:
        support = set(outside["sources"])
        require((family is not None) == ("family" in outside)
                and (linked or family is not None) and len(support) >= 2 and support <= available,
                "unbound exterior")
        if family is not None:
            require(issued <= final and not retained & {e[:2] for e in final},
                    "family decision lost in the final commitment")
    require(not retained & {e[:2] for e in issued}, "held member changed")
    require(len({e[:2] for e in issued}) == len(issued), "conflicting issued groups")
    proof = programs["reconciliation"]
    require(bool(issued or retained) == (proof is not None), "missing member reconciliation")
    if proof is not None:
        positions = {e[:2] for e in issued} | retained
        shared = {e for e in prior if e[:2] in positions}
        require(len(shared) == proof["overlap"] and len(shared & issued) == proof["agreed"]
                and shared - issued == set(map(tuple, proof["opposed"])), "wrong member intersection")
    return dict(member_proposals=len(issued), member_holds=len(retained), closed=int(outside is not None),
                blocks=int(block is not None), footprints=int(programs.get("footprint") is not None),
                contacts=int(programs.get("contact") is not None),
                sections=int(section is not None), displaced=int(bool(section and section["offset"])),
                projected=int(bool(programs["projected"])),
                generated_added=len(added), generated_removed=len(removed))


def classify(prior, event, response):
    status = receipt_boundary(event, prior, response)
    if status == "continuous":
        if event["action"]["id"] == 7:
            return "isolated"
        if response["state"] != "NOT_FINISHED":
            return "terminal"
        if any(np.shape(x) != np.shape(prior["frame"][-1]) for x in response["frame"]):
            return "frame_domain_changed"
    return status


def image(raw):
    return np.asarray(raw, dtype=np.uint8)


def role_rows(group):
    domain = set(map(tuple, group))
    require(len(domain) == len(group) > 0, "invalid membership")
    for x, y in group:
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            if (x+dx, y+dy) in domain:
                yield (x, y), (x+dx, y+dy), (dx, dy)


def check_basis(rule):
    occupied = set()
    templates = {}
    rows = 0
    for role, group in zip(rule["sites"], rule["members"], strict=True):
        require(role == group[0] and not occupied.intersection(map(tuple, group)), "duplicate or lost member")
        occupied.update(map(tuple, group))
        x, y = role
        offsets = tuple((a-x, b-y) for a, b in group)
        count = sum(1 for _ in role_rows(group))
        templates[offsets] = count
        rows += count
    require(rule["structure"] == dict(version=1, roles=len(rule["sites"]), vertices=len(occupied),
                                      templates=len(templates), rows=rows, template_rows=sum(templates.values()),
                                      generators=4, status="commutes" if rows else "no_edges",
                                      bindings="unique" if int(rule["alternatives"]) == 1 else "ambiguous",
                                      first_conflict=None), "invalid transport certificate")
    if rule["move"]:
        require(sorted(rule["move"]) == list(range(1, len(rule["sites"])+1)), "non-bijective transport")
        for b in rule["blocks"]:
            targets = set(b["targets"])
            require(all(rule["move"][i-1] in targets for i in b["sources"]), "invalid role transport")


def check_edges(groups, frame, read):
    rows = broken = 0
    first = None
    split = []
    for i, group in enumerate(groups, 1):
        start = broken
        for p, q, d in role_rows(group):
            rows += 1
            a, b = int(frame[p[1], p[0]]), int(frame[q[1], q[0]])
            if a != b:
                broken += 1
                first = first or dict(role=i, p=list(p), q=list(q), d=list(d), a=a, b=b)
        if start != broken:
            split.append(i)
    status = "no_edges" if not rows else "split" if broken else "preserved"
    require(read == dict(status=status, rows=rows, broken=broken, split=split, first_conflict=first),
            "lost internal relation or counterexample")


def evaluate_prefix(plan, i, ctrl, result, frames, goal_index):
    current = ctrl["current"]
    expected = initial(plan)
    source = list(range(1, len(plan["members"])+1))
    for key, step in zip(plan["path"][:i], plan["steps"][:i], strict=True):
        require(plan["bindings"][key-1] == step["command"], "wrong concrete binding")
        move = plan["moves"][key-1]
        moved = [None] * len(source)
        for j, destination in enumerate(move):
            moved[destination-1] = source[j]
        source = moved
        require(step["source"] == source, "reassigned content in a frozen prefix")
        for x, y, old, new in step["writes"]:
            require(expected[y, x] == old and old != new, "stale prefix prediction")
            expected[y, x] = new
    step = plan["steps"][i-1]
    require(ctrl["issued"] == step["command"] == current["command"]
            and ctrl["id"] == result["id"] == plan["id"] and current["origin"] == plan["origin"]
            and i == result["step"] and current["values"] == step["values"]
            and current["positions"] == plan["trace"][i-1]
            and current["members"] == plan["members"] and current["question"] == plan["question"]
            and expected.ravel(order="F").tolist() == current["expected"], "replanned prefix counted as original")
    require(result["index"] == goal_index + 1 and len(result["windows"]) == len(frames),
            "switched grading endpoint")
    for frame, outcome in zip(frames, result["windows"], strict=True):
        if frame.shape != expected.shape:
            require(outcome["status"] == "incomparable", "incomparable board counted")
        else:
            if "structure" in outcome:
                check_edges(plan["members"], frame, outcome["structure"])
            measured = evaluate(frame, expected, plan, step, current["positions"])
            require(measured["members"] == outcome["missed"] and measured["goal"] == outcome["goal"]
                    and all(measured[k] == outcome[k] for k in ("projected", "complete", "references", "screen",
                                                              "covered", "outside", "observed")), "wrong prefix result")
    verdict = result["windows"][goal_index]
    if verdict["status"] == "compared":
        require(result["reached"] is verdict["goal"], "control claim does not match content")
    return verdict


def check_structure(claim, frames, actual, before, version):
    support = {tuple(p) for group in claim["rule"]["members"] for p in group}
    writes = {tuple(row) for row in claim["writes"]}
    unknown = {tuple(p) for p in claim["suppressed"]}
    if version >= 3 or "structure" in claim["rule"]:
        check_basis(claim["rule"])
    require(actual["members"] == len(support) and len(actual["frames"]) == len(frames),
            "missing membership checks")
    for frame, read in zip(frames, actual["frames"], strict=True):
        if frame.shape != before.shape:
            require(read["status"] == "incomparable", "wrong window domain")
            continue
        if version >= 3 or "structure" in read:
            check_edges(claim["rule"]["members"], frame, read["structure"])
        delta = edits(before, frame)
        changed = {r for r in delta if r[:2] in support - unknown}
        touched = {r[:2] for r in writes}
        require(len(writes & delta) == read["correct"] and len(writes-delta) == read["wrong"]
                and len(unknown) == read["unknown"]
                and sum(e[:2] not in touched for e in changed) == read["missed"]
                and sum(e[:2] not in support for e in delta) == read["outside"], "wrong motion coverage")


def grade_prefix(plans, active, control, actual, frames, initial_frame, boundary, steps, totals):
    if control is None:
        totals["no_service"] += 1
        return
    require(actual["command"] == control["issued"], "another action used for control")
    if control["status"] != "offered":
        totals["service_" + control["status"]] += 1
        require(actual["status"] == control["status"], "false dispatch")
        if active:
            plans[active]["abort"] = control["status"]
        return
    totals["offered"] += 1
    totals["adopted"] += control["adopted"]
    totals["worker_ns"] += control["backend"]["elapsed_ns"]
    totals["worker_bytes"] += control["backend"]["input_bytes"] + control["backend"]["result_bytes"]
    totals["worker_known_pairs"] += sum(control["backend"]["result"]["separated"])
    totals["worker_unknown"] += sum(control["backend"]["result"]["unknown"])
    proposed = control["id"]
    plan = control["plan"]
    if active and active != proposed:
        plans[active]["abort"] = (control.get("interrupted") or {}).get("reason", "superseded")
    if plan:
        require(proposed not in plans and np.array_equal(initial(plan), initial_frame), "stale or duplicate origin")
        plans[proposed] = dict(length=len(plan["path"]), seen=0, exact=True, member_exact=True,
                               origin=plan["origin"], abort=None, plan=plan)
    if not control["adopted"]:
        require(actual["status"] == "not_dispatched" and "windows" not in actual, "credit to a replacement")
        totals["unissued"] += 1
        if proposed in plans:
            plans[proposed]["abort"] = "not_dispatched"
        return
    if not control["current"]:
        require(actual["status"] == "measured", "probe counted as proof")
        totals["measurements"] += 1
        return
    require(actual["status"] == "checked" and proposed in plans, "missing original multi-step prediction")
    state = plans[proposed]
    step = control["step"]
    require(state["seen"]+1 == step and (step == 1 or active == proposed), "nonconsecutive plan")
    graded = evaluate_prefix(state["plan"], step, control, actual, frames,
                             0 if boundary == "level_boundary" else len(frames)-1)
    if "purpose" in state["plan"]:
        purpose = state["plan"]["purpose"]
        verify_relation_windows(state["plan"], step, control, actual, frames, totals)
        if step == 1:
            totals["inverse_" + purpose["method"]] += 1
            totals["stable_plans"] += purpose["stable"] is not None
            totals["stable_first"] += purpose["changed_first"]
            totals["stable_order"] += purpose["changed_order"]
        if purpose["changed_order"] and purpose["baseline"][step-1] != state["plan"]["path"][step-1]:
            totals["different_from_baseline"] += 1
    state["seen"] += 1
    stat = steps[step]
    stat["issued"] += 1
    if graded["status"] == "compared":
        member = graded["missed"] == 0
        exact = graded["covered"] and graded["screen"] == 0
        state["member_exact"] &= member
        state["exact"] &= exact
        stat["members"] += member
        stat["exact"] += exact
        stat["prefix_exact"] += state["exact"]
        stat["boundaries"] += boundary != "continuous"
        stat["multi_frame"] += len(frames) > 1
        stat["all_windows"] += all(w["status"] == "compared" and w["covered"] and w["screen"] == 0
                                    for w in actual["windows"])
        stat["goal"] += graded["goal"]
        stat["advanced"] += actual["advanced"]
    else:
        state["member_exact"] = state["exact"] = False
        stat["incomparable"] += 1
    totals[actual["relation"]] += 1
    if actual["continuation"]:
        require(step < state["length"] and boundary == "continuous" and not actual["reached"]
                and not graded.get("missed", True), "unjustified continuation")
        return proposed
    if step != state["length"]:
        state["abort"] = actual["relation"] if boundary == "continuous" else boundary


def audit(public, *, partial=False, on_receipt=None, event_limit=None, revision_headers=False):
    require(event_limit is None or partial is True and type(event_limit) is int and event_limit > 0,
            "a bounded audit is always partial")
    prior = active = None
    history = {}
    clock_history = {}
    order_history = {}
    seen = set()
    plans = {}
    totals = Counter()
    by_action = defaultdict(Counter)
    steps = defaultdict(Counter)
    examples = []
    rows = []
    worker_calls = set()
    deadlines = {}
    digest = sha256()
    peak = 0
    session = json.loads((public/"learning/session.json").read_bytes())
    version = session.get("common_action_version")
    require(version in range(2, 58), "not a common control run")
    from scripts.v21_process_audit import ProcessAudit
    process_audit = ProcessAudit()
    from scripts.v22_operational import OperationalAudit
    operational = OperationalAudit()
    category_versions = None
    paths = ordered_event_paths(public)
    if event_limit is not None:
        paths = paths[:event_limit]
    for path in paths:
        event = json.loads(path.read_bytes())
        key = event["event_id"]
        operational.blobs[key] = event["response_blob"]
        require(key not in seen and path.stem == key and event["completion"] == "confirmed", "invalid receipt")
        data = json.loads(public_blob(public, event["response_blob"]))
        command = binding(event["action"])
        if prior is not None and prior["levels_completed"] != data["levels_completed"] and not command[0]:
            clock_history.clear()
            order_history.clear()
        if not command[0]:
            reset_primitive_schedule(deadlines, prior, data)
            process_audit.reset()
            operational.reset(prior, data)
            if on_receipt is not None:
                on_receipt(event, None, None, prior, data)
            peak = max(peak, data["levels_completed"])
            if active:
                plans[active]["abort"] = "reset"
            active = None
            prior = data
            history.clear()
            totals["reset"] += 1
            seen.add(key)
            continue
        name = event["command_ref"]+".json"
        if partial and not (public/"checks"/name).exists():
            break
        peak = max(peak, data["levels_completed"])
        decision_bytes = (public/"decisions"/name).read_bytes()
        require(sha256(decision_bytes).hexdigest() == event["dispatch"]["decision_sha256"], "unsealed dispatch")
        digest.update(bytes.fromhex(event["dispatch"]["decision_sha256"]))
        decision = json.loads(decision_bytes)
        check = read_public_check(public, name, revision_headers=revision_headers)
        check_common_admission(decision, prior, deadlines)
        schedule = (check.get("intervention_feedback") or {}).get("schedule")
        if schedule:
            deadlines[prior["levels_completed"], command[0]] = (schedule["repeats"], schedule["eligible_at"])
        header = data["action_input"]
        require(header["id"] == command[0] and command[0] in prior["available_actions"] and
                (command[0] != 6 or [header["data"]["x"], header["data"]["y"]] == command[1:]),
                "wrong public echo")
        totals["actions"] += 1
        totals["ordinary_1_to_6"] += 1 <= command[0] <= 6
        totals["action7"] += command[0] == 7
        for action in prior["available_actions"]:
            by_action[action]["available"] += 1
        stats = by_action[command[0]]
        stats["issued"] += 1
        ticket = decision.get("adjacent_effect")
        if version >= 56:
            from scripts.v22_commitment import audit_unsent
            totals["withdrawn_tickets"] += audit_unsent(public, decision, event, operational.roots)
            same = classify(prior, event, data) == "continuous"
            suppliers = operational.verify(decision, prior, event, data, same, check)
            totals["operational_suppliers"] += len(suppliers)
            domain = decision.get("operational_domain") or {}
            totals["operational_admissions"] += sum(x["admitted"] for x in domain.get("offers", ()))
            proof = (ticket or {}).get("operational") or {}
            totals["operational_retries"] += len(proof.get("attempts", ()))
            for row in (check.get("adjacent_effect") or {}).get("operational", ()):
                totals["operational_paid"] += 1
                totals["operational_changed"] += int(row["changed"])
                totals["operational_hits"] += row["hit"] is True
                totals["operational_unknown"] += row["hit"] is None
        if version >= 46:
            gain = process_audit.verify(event, prior, data, ticket, check.get("adjacent_effect"),
                                        arbitration=decision.get("task_arbitration"))
            if gain:
                totals["process_" + gain[4]] += 1
        if not ticket:
            require(command[0] == 7 or decision.get("isolated_probe") is not None, "missing receipt commitment")
            if on_receipt is not None:
                on_receipt(event, decision, check, prior, data)
            history.clear()
            prior = data
            totals["isolated_unbound"] += 1
            if active:
                plans[active]["abort"] = "isolated"
            active = None
            seen.add(key)
            continue
        settled = check["adjacent_effect"]
        require(ticket["version"] == version, "mixed dispatch protocol")
        from scripts.v21_action_category import verify_ticket
        totals.update(verify_ticket(ticket, session))
        if ticket.get("category") is not None:
            seen_versions = ticket["category"]["versions"]
            if category_versions is None:
                category_versions = seen_versions
            require(category_versions == seen_versions, "changed native package versions")
        require(ticket["before"] == event["before_ref"] and set(ticket["reads"]) <= seen, "future dependency")
        verify_selection(decision, event, history=history)
        before = image(prior["frame"][-1])
        predictions = []
        if version >= 7:
            totals.update(check_generation(ticket, before, command, history=history, clock_history=clock_history,
                                           order_history=order_history, phase_predictions=predictions))
        frames = list(map(image, data["frame"]))
        boundary = classify(prior, event, data)
        if version >= 42:
            from scripts.v21_ordered import settle_order
            issued = ticket["generation"]["ordered"]
            score = settle_order(issued, before, predictions, frames, boundary == "continuous")
            require(settled.get("ordered") == score, "ordered differences disagree with receipt")
            if boundary == "continuous":
                totals["ordered_windows"] += score["actual"]
                totals["ordered_known"] += int(score["status"] == "scored")
                totals["ordered_exact"] += int(score.get("exact", False))
                totals["ordered_matching"] += score.get("matched", 0)
                order_history[key] = (command, before, frames)
            elif prior["levels_completed"] != data["levels_completed"]:
                order_history.clear()
        evidence = settled["evidence"]
        require(evidence["event"] == key and boundary == evidence["boundary"]
                and evidence["progress"] == [prior["levels_completed"], data["levels_completed"]], "wrong boundary")
        cursor = before
        counts = []
        touched = set()
        for frame in frames:
            if cursor.shape != frame.shape or (not counts and boundary in ("reset", "different_game", "different_session")):
                counts.append(None)
            else:
                delta = edits(cursor, frame)
                counts.append(len(delta))
                touched.update(row[:2] for row in delta)
            cursor = frame
        require(evidence["counts"] == counts, "incomplete windows")
        totals["windows"] += len(counts)
        totals["incomparable"] += counts.count(None)
        if None not in counts:
            delta = edits(before, frames[-1])
            require(evidence["net"] == len(delta) and evidence["restored"] == len(touched)-len(delta)
                    and evidence["held"] == before.size-len(touched), "lost hold or restoration")
        if boundary == "continuous":
            forecast = ticket["forecast"]
            score, _ = grade(forecast["edits"], forecast["expects_empty"], before, delta)
            require(all(settled[k] == v for k, v in score.items()), "score differs from issued commitment")
            for target in (stats, totals):
                target.update(score)
                target["nonempty"] += bool(delta)
                target["nonempty_exact"] += score["exact"] and bool(delta)
                target["empty"] += not delta
                target["abstain"] += not score["covered"]
        totals[boundary] += 1
        claim = ticket["common"]
        if claim:
            check_motion(claim, history, before, command)
            check_structure(claim, frames, settled["motion"], before, version)
            frame = settled["motion"]["frames"][0 if boundary == "level_boundary" else -1]
            for target in (stats, totals):
                target["motion"] += 1
                target["conditional"] += claim["rule"]["condition"] is not None
                target["motion_validated"] += claim["validation"] is not None
                target["motion_uncertain"] += bool(claim["suppressed"])
                if frame["status"] == "compared":
                    if "structure" in frame:
                        structure = frame["structure"]
                        target["structure_"+structure["status"]] += 1
                        target["directed_rows"] += structure["rows"]
                        target["broken_rows"] += structure["broken"]
                    target["motion_wrong"] += frame["wrong"] > 0 or frame["missed"] > 0
                    target["motion_correct"] += not claim["suppressed"] and not (frame["wrong"] or frame["missed"])
                    target["member_pixels"] += settled["motion"]["members"]
                    target["unknown_pixels"] += len(claim["suppressed"])
        else:
            stats["uncovered_motion"] += 1
        ctrl = ticket.get("control")
        actual = settled.get("control")
        if ctrl:
            if version >= 3 and ctrl.get("adopted") and ctrl.get("current"):
                require(all(w["status"] == "incomparable" or "structure" in w for w in actual["windows"]),
                        "missing control structure check")
            require(actual["event"] == key and actual["progress"] == evidence["progress"]
                    and actual["advanced"] == (data["levels_completed"] > prior["levels_completed"]),
                    "detached progress claim")
            totals["julia_plan_ns"] += ctrl["elapsed_ns"]
        active = grade_prefix(plans, active, ctrl, actual, frames, before, boundary, steps, totals)
        route = (decision.get("task_arbitration") or {}).get("common_route")
        if route:
            totals["compared"] += 1
            totals["changed_command"] += route["changed_command"]
        if ctrl and ctrl["status"] == "offered":
            ref = (ctrl["backend"]["generation"], ctrl["backend"]["scope"]["request_id"])
            require(ref not in worker_calls, "worker result reused across decisions")
            worker_calls.add(ref)
            examples.append(dict(event=key, id=ctrl["id"], action=command, proposed=ctrl["command"],
                                 step=ctrl["step"], purpose=ctrl["purpose"], result=actual["status"],
                                 relation=actual.get("relation"), adopted=ctrl["adopted"],
                                 changed=None if not route else route["changed_command"]))
        if boundary == "continuous":
            history[key] = (command, before, frames[-1])
            if version >= 39 and command[0] != 7:
                clock_history[key] = history[key]
        else:
            history.clear()
            if prior["levels_completed"] != data["levels_completed"]:
                clock_history.clear()
        rows.append(dict(event=key, command=command, level=data["levels_completed"], boundary=boundary,
                         members=settled["motion"]["members"] if claim else 0, combination=ticket["combination"]))
        if on_receipt is not None:
            on_receipt(event, decision, check, prior, data)
        seen.add(key)
        prior = data
    require(event_limit is None or len(seen) == event_limit, "missing receipt within requested prefix")
    lengths = defaultdict(Counter)
    for uid, row in plans.items():
        row.pop("plan")
        if active == uid:
            row["abort"] = "open" if partial else "end_of_capture"
        amount = lengths[row["length"]]
        amount["proposed"] += 1
        amount["started"] += row["seen"] > 0
        amount["unissued"] += row["seen"] == 0
        amount["open"] += row["abort"] == "open"
        amount["interrupted"] += 0 < row["seen"] < row["length"] and row["abort"] != "open"
        complete = row["seen"] == row["length"]
        amount["completed"] += complete
        amount["exact"] += complete and row["exact"]
        amount["members"] += complete and row["member_exact"]
    return dict(game=prior["game_id"], version=version, through=len(seen), peak=peak, totals=totals, partial=partial,
                by_action=by_action, distances=steps, lengths=lengths, plans=plans, interventions=examples,
                commitment_sha256=digest.hexdigest(), events=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("public", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--partial", action="store_true")
    args = parser.parse_args()
    result = audit(args.public, partial=args.partial)
    args.output.write_text(json.dumps(result, indent=2)+"\n")
    print(json.dumps({k: result[k] for k in ("game", "peak", "totals", "lengths")}))
