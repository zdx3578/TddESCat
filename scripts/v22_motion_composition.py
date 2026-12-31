"""Replay the image made by translating, recolouring and joining an exterior."""
from hashlib import sha256

import numpy as np

from scripts import v22_residual_processes as residual
from scripts.v22_operational import digest, require


def rule(rows, keys, output, query):
    from scripts.v22_motion_revisions import project

    values = list(dict.fromkeys(tuple(r[output]) for r in rows))
    index = {v: i for i, v in enumerate(values, 1)}
    proof = project([tuple(tuple(r[k]) for k in keys) for r in rows],
                    [index[tuple(r[output])] for r in rows], query)
    answer = proof["answer"]
    return dict(proof, slots=[r["slot"] for r in rows], values=values, value=values[answer - 1] if answer else None)


def resolve(rows, body, command):
    same = [r for r in rows if r["command"] == command]
    if not same or same[-1]["step"] is None:
        return None
    result = dict(base=same[-1], status="lost", missing=next((r["slot"] for r in rows if r["step"] is None), None),
                  movement=None, palette=None, source=None)
    if result["missing"] is not None:
        return result
    paint = tuple(body["paint"])
    result["movement"] = movement = rule(same, ("origin", "prior"), "step", (body["origin"], paint))
    if movement["value"] is None:
        result["status"] = "motion_" + movement["status"]
        return result
    result["palette"] = palette = rule(rows, ("step", "prior"), "paint", (movement["value"], paint))
    result["source"] = next(r for r in reversed(same) if r["step"] == movement["value"])
    result["status"] = "paint_" + palette["status"] if palette["value"] is None else "defined"
    return result


def translated(samples, frame, body, step, paint, source):
    w = frame.shape[1]
    require(source["step"] == step and len(body["offsets"]) == len(paint), "unbound translation")
    x, y = body["origin"]
    h, v = step
    target = (x + h, y + v)
    coords = [(x + h + i, y + v + j) for i, j in body["offsets"]]
    if any(not (0 <= i < w and 0 <= j < frame.shape[0]) for i, j in coords):
        return None
    sites = [j * w + i + 1 for i, j in coords]
    writes = dict(zip(sites, paint, strict=True))
    x0, y0 = source["origin"]
    previous = samples[source["slot"] - 1].windows[-1].reshape(frame.shape)
    fill = []
    for i, j in body["offsets"]:
        site = (y + j) * w + x + i + 1
        if site not in writes:
            writes[site] = int(previous[y0 + j, x0 + i])
            fill.append((site, writes[site]))
    edits = [(0, (s - 1) % w, (s - 1) // w, int(frame.flat[s - 1]), writes[s])
             for s in sorted(writes) if frame.flat[s - 1] != writes[s]]
    return dict(target=target, sites=sites, paint=list(paint), fill=fill, slot=source["slot"],
                claimed=sorted(writes), edits=edits)


def join(frame, body, other, invalid):
    if body is None or not residual.protect(other, body["claimed"], invalid=invalid, frame=frame):
        return None
    edits = body["edits"].copy()
    w = frame.shape[1]
    for site, value in other["writes"]:
        require(1 <= site <= frame.size and frame.flat[site - 1] != value, "bad external edit")
        edits.append((0, (site - 1) % w, (site - 1) // w, int(frame.flat[site - 1]), value))
    require(len({(x, y) for _, x, y, _, _ in edits}) == len(edits), "duplicate edit")
    return sorted(edits, key=lambda r: (r[2], r[1]))


def extend(calls, samples, frame, model_id, model, rows, body, roots, invalid, mode, clock, rebuild):
    if (not calls or model["seed"]["kind"] != "union" or
            mode in ("no_failure", "no_discovery", "no_retention")):
        return
    start = next((r for r in roots if model["origins"][r]["method"] == "minimal"), None)
    if start is None:
        return
    active = [r for r in rows if r["slot"] >= start]
    other = None
    for call in calls:
        p = resolve(active, body, call["command"])
        if not p:
            continue
        if other is None:
            other = residual.propose(samples, frame, model["seed"]["colors"], start, invalid, clock, rebuild=rebuild)
        base = p["base"]
        initial = translated(samples, frame, body, base["step"], base["paint"], base)
        status = stage = p["status"]
        fixed = joined = None
        if stage == "defined":
            fixed = translated(samples, frame, body, p["movement"]["value"], p["palette"]["value"], p["source"])
            joined = join(frame, fixed, other, invalid)
            if fixed is None:
                status = "outside_frame"
            elif other["status"] != "defined":
                status = "external_" + other["status"]
            elif joined is None:
                status = "protected"
        elif stage.endswith("_disagreement"):
            status = "disagreement"
        refs = [model["origins"][start]["ref"], other["method"], other["binding"], other["ref"]]
        if any(k in invalid for k in refs):
            status = "withdrawn"
        commitment = dict(id=model_id, command=call["command"], birth=start, stage=stage, missing=p["missing"],
                          movement=p["movement"], palette=p["palette"], baseline=initial, corrected=fixed,
                          old_joined=join(frame, initial, other, invalid), external=other, refs=refs,
                          sources=other["sources"], status=status, forecast=joined if status == "defined" else [])
        commitment["ref"] = digest(commitment)
        if commitment["ref"] not in invalid:
            call["composition"] = commitment


def score(plan, before, after):
    require(plan["ref"] == digest({k: v for k, v in plan.items() if k != "ref"}) and
            before.shape == after.shape == tuple(plan["external"]["extent"]) and
            sha256(before.tobytes()).hexdigest() == plan["external"]["prior"], "unbound endpoint")
    actual = [(0, int(x), int(y), int(before[y, x]), int(after[y, x]))
              for y, x in zip(*np.nonzero(before != after), strict=True)]
    colors = plan["external"]["group"]
    present = (np.flatnonzero(np.isin(after, colors)) + 1).tolist()
    values = [int(after.flat[i - 1]) for i in present]

    def exact(edits):
        return None if edits is None else list(map(tuple, edits)) == actual

    def local(p):
        if p is None:
            return None
        return dict(local_match=bool(present and present == p["sites"] and values == p["paint"]),
                    holes=[i for i, v in p["fill"] if after.flat[i - 1] != v], complete=exact(p["edits"]))

    claimed = plan["corrected"]["claimed"] if plan["corrected"] else []
    return dict(ref=plan["ref"], status=plan["status"], baseline=local(plan["baseline"]),
                corrected=local(plan["corrected"]), old_joined=exact(plan["old_joined"]),
                outside=residual.measure(plan["external"], colors, before, after, claimed=claimed),
                complete=exact(plan["forecast"]) if plan["status"] == "defined" else None)


def decomposition(plan):
    p = plan["corrected"]
    e = plan["external"]
    base = plan["baseline"]
    old = None if base is None else dict(claimed=base["claimed"], edits=base["edits"])
    body = dict(version=1, prior=e["prior"], extent=e["extent"], colors=e["group"],
                step=plan["movement"]["value"], target=p["sites"], claimed=p["claimed"], old=old)
    return dict(body, seal=digest([plan["id"], plan["ref"], plan["sources"], body]))


def endpoint_map(frame, edits):
    writes = {}
    h, w = frame.shape
    for phase, x, y, a, b in edits:
        require(phase == 0 and 0 <= x < w and 0 <= y < h and frame[y, x] == a and
                a != b and 0 <= b <= 255, "invalid frozen endpoint")
        i = x + y*w + 1
        require(i not in writes, "duplicate frozen endpoint")
        writes[i] = b
    return writes


def repairs(matches):
    if matches["complete"]:
        return []
    result = []
    if matches["old_joined"]:
        result.append(["conditional"])
    if matches["local_only"]:
        result.append(["external"])
    if not result and matches["baseline"]:
        result.append(["conditional", "external"])
    return result


def diagnose_path(witness, before, after, prior, predicted, actual, left, right):
    from scripts import v22_motion_revisions as motion

    m = witness["decomposition"]
    raw = {k: v for k, v in m.items() if k != "seal"}
    colors = m["colors"]
    require(m["version"] == 1 and tuple(m["extent"]) == before.shape and m["prior"] == prior and
            m["seal"] == digest([witness["id"], witness["ref"], witness["sources"], raw]),
            "unbound decomposition")
    h, w = before.shape
    src = motion.footprint(before, left, colors)
    require(src, "missing support")
    source = [int(p) + 1 for p in np.flatnonzero(np.isin(before, colors))]
    dx, dy = m["step"]
    cells = [((p-1) % w + dx, (p-1) // w + dy) for p in source]
    require(all(0 <= x < w and 0 <= y < h for x, y in cells), "moved outside")
    expected = [x + y*w + 1 for x, y in cells]
    owned = set(source).union(expected)
    require(expected == m["target"] and sorted(owned) == m["claimed"] and
            all(predicted.get(i, int(before.flat[i-1])) in colors for i in expected), "disconnected support")
    external = {i: v for i, v in predicted.items() if i not in owned}
    internal = {i: v for i, v in predicted.items() if i in owned}
    target = motion.footprint(after, right, colors)
    shape = target is not None and src["offsets"] == target["offsets"]
    position = shape and target["origin"] == motion.plus(src["origin"], (dx, dy))
    paint = (all(predicted.get(i, int(before.flat[i-1])) == int(after.flat[i-1]) for i in expected)
             if position else None)
    parts = tuple(motion.displacement(left, right, color) for color in colors)
    split = None if shape else motion.split_problem(dict(colors=colors), parts)
    failure = {i for i in predicted.keys() | actual.keys() if predicted.get(i) != actual.get(i)}
    occupied = {i for i in failure if int(after.flat[i-1]) in colors}
    vacant = sorted((failure & set(source)) - set(expected) - occupied)
    other = sorted(failure - owned - occupied)
    occluded = sorted(occupied - set(expected))
    needs = []
    if not shape:
        needs.append("support")
    elif not position:
        needs.append("movement")
    elif not paint:
        needs.append("palette")
    if vacant:
        needs.append("fill")
    if other:
        needs.append("external")
    require(bool(needs) == bool(failure), "unattributed image error")
    baseline = old_joined = None
    if m["old"] is not None:
        old = endpoint_map(before, m["old"]["edits"])
        allowed = set(m["old"]["claimed"])
        require(set(old) <= allowed, "invalid baseline")
        baseline = old == actual
        if allowed.isdisjoint(external):
            old_joined = (old | external) == actual
    matches = dict(baseline=baseline, local_only=internal == actual,
                   old_joined=old_joined, complete=predicted == actual)
    return dict(id=witness["id"], ref=witness["ref"], seal=m["seal"], same_shape=shape,
                position=position, paint=paint, split=split, parts=parts, vacant=vacant,
                other=other, occluded=occluded, needs=needs, matches=matches, repairs=repairs(matches))


def diagnosis(use, before, after):
    from scripts.v22_motion_revisions import sites

    require(before.ndim == 2 and before.shape == after.shape, "changed extent")
    prior = sha256(before.tobytes()).hexdigest()
    predicted = endpoint_map(before, use["forecast"])
    actual = {int(i)+1: int(after.flat[i]) for i in np.flatnonzero(before != after)}
    left, right = sites(before), sites(after)
    paths = [diagnose_path(w, before, after, prior, predicted, actual, left, right)
             for w in use["witnesses"] if "decomposition" in w]
    require(paths, "missing boundary")
    return dict(version=1, authority=False, paths=paths)
