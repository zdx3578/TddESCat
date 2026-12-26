"""Replay partial view changes using public arrays and an independent overlap calculation."""
from collections import Counter

import numpy as np

from scripts.v21_action_category import require, integer
from scripts.v21_dimension_program import encode
from scripts.v21_ordered import net_edits


def transverse(frame, pose):
    if not pose or pose["mode"] != "step" or not pose["output"]:
        return None
    dx, dy = pose["step"]
    if bool(dx) == bool(dy):
        return None
    coords = np.array(pose["output"])[:, :2] + np.array(pose["origin"]) + (dx, dy)
    if dy:
        frame = frame.T
        coords = coords[:, ::-1]
    distance = dx or dy
    x, y = map(int, coords.min(axis=0))
    u, v = map(int, coords.max(axis=0))
    h, w = frame.shape
    if not (0 < x < u < w-1 and 0 < y < v < h-1 and u-x < abs(distance)
            and 0 <= x-distance <= u-distance < w):
        return None
    clear = frame == pose["background"]
    landing = clear[:, x:u+1].all(axis=1)
    if not landing[y:v+1].all():
        return None
    options = []
    for step, end in ((-1, y), (1, v)):
        row = end+step
        if clear[row, x-distance:u-distance+1].all() or (clear[row, x-1] and clear[row, u+1]):
            continue
        stops = np.flatnonzero(~landing[row::step])
        if len(stops) and stops[0] >= max(abs(distance), v-y+1):
            depth = -step*int(stops[0])
            options.append([depth, 0] if dy else [0, depth])
    return options[0] if len(options) == 1 else None


def overlap(shape, shift):
    h, w = shape
    x, y = shift
    require(all(map(integer, shift)) and abs(x) < w and abs(y) < h, "invalid view")
    src = np.s_[max(0, -y):min(h, h-y), max(0, -x):min(w, w-x)]
    dst = np.s_[max(0, y):min(h, h+y), max(0, x):min(w, w+x)]
    return src, dst


def strongest(first, last):
    """Score only the common rectangle. Keep all ties until the end."""
    best, choices = 0, []
    difference = first != last
    for axis, size in enumerate(first.shape):
        for delta in range(1-size, size):
            if not delta:
                continue
            shift = (0, delta) if axis == 0 else (delta, 0)
            start, stop = overlap(first.shape, shift)
            fixed = int(np.count_nonzero(difference[stop]))
            if fixed < best:
                continue
            gain = fixed - int(np.count_nonzero(first[start] != last[stop]))
            if gain > best:
                best, choices = gain, []
            if gain and gain == best:
                choices.append(shift)
    return choices[0] if len(choices) == 1 else None


def matching_runs(initial, frames, shift):
    spans = []
    cursor = initial
    for k, actual in enumerate(frames, 1):
        s = strongest(cursor, actual)
        if s:
            if spans and spans[-1][1] == k-1 and spans[-1][2] == s:
                spans[-1][1] = k
            else:
                spans.append([k, k, s])
        cursor = actual
    return [dict(start=i, stop=j, shift=list(s)) for i, j, s in spans
            if j > i and [(j-i+1)*a for a in s] == list(shift)]


def composed_runs(initial, frames, shift):
    """Also measure same-direction runs whose instantaneous step varies."""
    if not shift:
        return []
    spans, active = [], []
    first, cursor = 1, initial
    for k, actual in enumerate(frames, 1):
        step = strongest(cursor, actual)
        cursor = actual
        if step and step[0]*shift[0] + step[1]*shift[1] > 0:
            if not active:
                first = k
            active.append(step)
            continue
        if active:
            spans.append((first, active))
            active = []
    if active:
        spans.append((first, active))
    return [dict(start=i, stop=i+len(steps)-1, steps=steps) for i, steps in spans
            if len(steps) >= 2 and tuple(map(sum, zip(*steps, strict=True))) == tuple(shift)]


def motion(initial, frames, shift):
    require(tuple(shift) == strongest(initial, frames[-1]), "unsubstantiated reference")
    matches = matching_runs(initial, frames, shift)
    require(len(matches) == 1, "ambiguous historical motion")
    return matches[0]


def frozen_layer(before, generation):
    mask = np.zeros(before.shape, dtype=bool)
    for sweep in generation["programs"]["sweeps"]:
        x, y, dx, dy, n, _, _ = sweep["axis"]
        for k in range(n):
            u, v = x+k*dx, y+k*dy
            require(0 <= v < mask.shape[0] and 0 <= u < mask.shape[1], "out of bounds view")
            mask[v, u] = True
    return mask


def endpoint_masks(before, ticket):
    """Compute the endpoint partition without seeing the next receipt."""
    proof = ticket["registration"]
    entering = np.ones(before.shape, dtype=bool)
    entering[overlap(before.shape, proof["shift"])[1]] = False
    layer = frozen_layer(before, ticket["generation"])
    opened = proof["mode"] == "visible"
    require(proof["mode"] in ("visible", "rebound") and opened == (proof["source"] is None),
            "unwitnessed reference domain")
    if opened:
        pose = ticket["generation"]["programs"]["heading"]
        x, y = pose["origin"]
        u, v = pose["step"]
        for a, b, _ in pose["output"]:
            i, j = y+v+b, x+u+a
            require(0 <= i < layer.shape[0] and 0 <= j < layer.shape[1], "out of view landing")
            layer[i, j] = True
    exposed = entering & ~layer
    empty = np.zeros(before.shape, dtype=bool)
    return dict(overlap=~entering, independent=entering & layer, rebound=empty if opened else exposed,
                unknown=exposed if opened else empty)


def checked_domain(before, ticket):
    masks = endpoint_masks(before, ticket)
    sizes = {k: int(m.sum()) for k, m in masks.items()}
    require(encode(ticket["registration"].get("domain")) == encode(dict(version=1, **sizes)),
            "wrong pre-action reference domain")
    for phase, x, y, _, _ in ticket["forecast"]["edits"]:
        if phase == 0:
            require(0 <= y < before.shape[0] and 0 <= x < before.shape[1] and not masks["unknown"][y, x],
                    "claim outside the bound endpoint")
    return masks


def endpoint_account(before, ticket, actual):
    masks = checked_domain(before, ticket)
    announced = before.copy()
    for phase, x, y, a, b in ticket["forecast"]["edits"]:
        if phase == 0:
            require(announced[y, x] == before[y, x] == a and 0 <= b <= 255 and a != b, "invalid bound edit")
            announced[y, x] = b
    unknown = masks.pop("unknown")
    masks.update(known=~unknown, whole=np.ones_like(unknown))
    account = {"unknown": dict(cells=int(unknown.sum()), changes=int((before[unknown] != actual[unknown]).sum()))}
    for name, region in masks.items():
        old, pred, new = before[region], announced[region], actual[region]
        account[name] = dict(cells=old.size, changes=int((old != new).sum()), writes=int((pred != old).sum()),
                             hits=int(((new != old) & (pred == new)).sum()),
                             exact=bool(old.size and np.array_equal(pred, new)))
    return account


def registered(a, b, shift, native):
    start, stop = overlap(a.shape, shift)
    same = a[start] == b[stop]
    count = int(same.sum())
    records = 2*a.size - same.size
    chart = dict(common=same.size, equal=count, residual=same.size-count, entered=a.size-same.size,
                 lost=a.size-same.size, classes=2*a.size-count, blocks=(records+15)//16 if native else 0)
    return start, stop, same, chart


def open_view(before, local, pose, mask, proof):
    clean = before.copy()
    x, y = pose["origin"]
    for a, b, c in pose["form"]:
        i, j = y+b, x+a
        require(clean[i, j] == c and not mask[i, j], "changed pose")
        clean[i, j] = pose["background"]
    dx, dy = pose["step"]
    for a, b, c in pose["output"]:
        i, j = y+b+dy, x+a+dx
        require(not mask[i, j] and before[i, j] == pose["background"] and local[i, j] == c,
                "bad landing")
        mask[i, j] = True
    require(np.all(mask | (clean == local)), "unexplained local mechanism")
    start, stop, _, chart = registered(clean, local, proof["shift"], proof["native"])
    expected = local.copy()
    np.copyto(expected[stop], clean[start], where=~mask[stop])
    return expected, [chart], []


def bind_view(before, local, mask, source, frames, proof):
    span = motion(source, frames, proof["shift"])
    require(span == proof["run"], "invalid registration run")
    previous = before
    charts, windows = [], []
    for k, frame in enumerate(frames, 1):
        count = max(0, min(k, span["stop"])-span["start"]+1)
        shift = [count*s for s in span["shift"]]
        start, stop, same, chart = registered(source, frame, shift, proof["native"])
        expected = frame.copy()
        np.copyto(expected[stop], before[start], where=same)
        if np.array_equal(frame[mask], frames[-1][mask]):
            expected[mask] = local[mask]
        else:
            require(np.array_equal(frame[mask], source[mask]), "unexplained fixed layer")
            expected[mask] = before[mask]
        charts.append(chart)
        windows.append([list(e) for e in sorted(net_edits(previous, expected))])
        previous = expected
    return previous, charts, windows


def verify_native(proof, active):
    info = proof["native"]
    require((info is not None) == active, "wrong registration backend")
    if info is None:
        return Counter()
    require(set(info) == {"calls", "queries", "sent", "received"} and all(integer(v) and v > 0
            for v in info.values()) and info["queries"] <= info["calls"] ==
            sum(d["blocks"] for d in proof["visibility"]), "inconsistent visible queries")
    return Counter({"registration_" + k: v for k, v in info.items()})


def original_domain(ticket, before, command, final, history):
    """Invert only the registered edits, then independently derive the entire proposal."""
    proof = ticket["registration"]
    t = ticket["generation"]
    order = t["ordered"]
    special = ("registered", "incomplete_view")
    if proof is None:
        require(order["status"] not in special, "missing view program")
        return final
    require(proof["version"] == 1 and not ticket["forecast"]["expects_empty"] and
            1 <= command[0] <= 6 and history is not None, "unavailable reference")
    verify_native(proof, ticket.get("category") is not None)
    output = before.copy()
    for x, y, u, v in final:
        require(output[y, x] == u and u != v and 0 <= v <= 255, "invalid endpoint")
        output[y, x] = v
    local = output.copy()
    for x, y, a, b in proof["changes"]:
        require(all(map(integer, (x, y, a, b))) and 0 <= x < local.shape[1] and 0 <= y < local.shape[0]
                and 0 <= a <= 255 and a != b and local[y, x] == b, "unbound view change")
        local[y, x] = a
    require(sorted(net_edits(local, output)) == list(map(tuple, proof["changes"])), "noncanonical view change")
    for e in ticket["forecast"]["confirmed"]:
        require(e[0] != 0 or local[e[2], e[1]] == output[e[2], e[1]] == e[4], "displaced confirmation")
    pose = t["programs"]["heading"]
    section = t["programs"]["section"]
    anchor = transverse(before, pose)
    require(not pose or anchor, "no visible stop for the proposed reference")
    require(proof["anchor"] == (pose["source"] if anchor else None)
            and (not anchor or (anchor == proof["shift"] and proof["anchor"] in history
                 and proof["anchor"] in ticket["reads"])), "unobserved transverse displacement")
    mask = frozen_layer(before, t)
    source = proof["source"]
    if ticket.get("version", 0) >= 52:
        require("course" in proof, "missing reference course")
    course = proof.get("course")
    require(course is None or (ticket.get("version", 0) >= 52 and source is None),
            "incompatible reference course")
    if source is None:
        require(anchor and proof["mode"] == "visible" and proof["run"] is None and proof["changes"]
                and (not section or section["mode"] != "replaced"), "missing local displacement")
        expected, charts, windows = open_view(before, local, pose, mask.copy(), proof)
        status, key = "incomplete_view", proof["anchor"]
    else:
        require(section and section["mode"] == "replaced" and section["source"] == source
                and source in history and proof["mode"] == "rebound", "missing settled view")
        cmd, prior, frames = history[source]
        require(tuple(cmd) == tuple(command) and len(frames) > 1 and before.shape == prior.shape
                and np.all(mask | (frames[-1] == local)), "incompatible view")
        expected, charts, windows = bind_view(before, local, mask, prior, frames, proof)
        status, key = "registered", source
    if ticket.get("version", 0) >= 53:
        unknown = checked_domain(before, ticket)["unknown"]
        expected[unknown] = before[unknown]
    else:
        require("domain" not in proof, "unversioned view commitment")
    sources = [key]
    if course is not None:
        from scripts.v21_reference_course import verify_course
        chart, sources = verify_course(before, local, expected, command, pose, mask, proof, history, ticket["reads"])
        charts.append(chart)
    require(key in history and key in ticket["reads"] and np.array_equal(expected, output)
            and charts == proof["visibility"], "unjustified view")
    disputed = []
    for event, (cmd, start, frames) in history.items():
        if tuple(cmd) == tuple(command) and np.array_equal(start, before):
            require(np.array_equal(frames[-1], output), "prior endpoint conflict")
            if windows and (len(frames) != len(windows) or any(
                    sorted(net_edits(x, y)) != list(map(tuple, claimed))
                    for x, y, claimed in zip((start, *frames[:-1]), frames, windows, strict=True))):
                disputed.append(event)
    if order["status"] != "process" and not (ticket["transport"] or {}).get("extra"):
        duration = course["duration"] if course else len(windows) or None
        if disputed:
            status = "ambiguous"
            if any(len(history[d][2]) != duration for d in disputed):
                duration = None
            windows = []
        require(order["status"] == status and order["sources"] == sources and order["windows"] == windows
                and order["count"] == duration and order["counterexamples"] == disputed,
                "invalid trajectory expansion")
    return net_edits(before, local)


def verify_settlement(ticket, settled, aligned, width, endpoint, *, prior=None, frames=None):
    if not ticket or ticket.get("version", 0) < 49:
        return
    proof = ticket["registration"]
    result = None
    if proof is not None:
        result = dict(status="boundary")
        if aligned:
            hits = Counter("original" if endpoint[y*width+x] == a else
                           "revised" if endpoint[y*width+x] == b else "unresolved"
                           for x, y, a, b in proof["changes"])
            result = dict(status="settled", original=hits["original"], revised=hits["revised"],
                          unresolved=hits["unresolved"])
            if ticket.get("version", 0) >= 53:
                require(prior is not None and len(prior) == len(endpoint), "missing pre-action image")
                before = np.frombuffer(prior, np.uint8).reshape(-1, width)
                actual = np.frombuffer(endpoint, np.uint8).reshape(before.shape)
                result["domain"] = endpoint_account(before, ticket, actual)
            if proof.get("course") is not None:
                from scripts.v21_reference_course import recount
                require(prior is not None and frames and frames[-1] == endpoint, "missing ordered registration")
                image = np.frombuffer(prior, np.uint8).reshape(-1, width)
                actual = [np.frombuffer(f, np.uint8).reshape(image.shape) for f in frames]
                t = ticket["generation"]
                result["course"] = recount(image, actual, t["programs"]["heading"], frozen_layer(image, t),
                                           proof["course"])
    require(settled and "registration" in settled and encode(settled["registration"]) == encode(result),
            "wrong registration settlement")


def audit_prefix(ticket, views, slot, before, width, command):
    from scripts.v21_transport_audit import original_domain as pre_transfer

    require("registration" in ticket, "missing registration field")
    if ticket["registration"] is None:
        require(ticket["generation"]["ordered"]["status"] not in ("registered", "incomplete_view"),
                "unauthorized view scope")
        return

    def image(buf):
        return np.frombuffer(buf, np.uint8).reshape(-1, width)

    histories = {key: (source[5], image(source[3]), list(map(image, frames)))
                 for key, (source, frames) in views.items()
                 if source[:3] == slot[:3] and len(source[3]) == len(before)}
    final = {tuple(e[1:]) for e in ticket["forecast"]["edits"] if not e[0]}
    original_domain(ticket, image(before), command, pre_transfer(ticket, final), histories)
