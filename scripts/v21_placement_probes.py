"""Check equal-cost landing comparisons with observed shifts in the issued trace."""
from scripts.v21_form_probes import ordinary, position
from scripts.v21_placement_effects import center, learn, placement, point_status, read_status
from scripts.v21_response_clocks import predict_clocks, trace


def placement_probes(history, current, offers):
    if len(history) < 3:
        return {}
    _, (aid, x, y), before, after = history[-1]
    if (aid != 6 or after.pixels != current.pixels
            or read_status(before.pixels, after.pixels, x, y) != "readable"):
        return {}
    ink = before.pixels[y][x]
    pixels = current.pixels
    if pixels[y][x] == ink:
        return {}
    available = {position(p) for p in offers if ordinary(p)}
    available.difference_update(k[1:] for _, k, _, _ in history if k[0] == 6)
    available = {(u, v) for u, v in available if point_status(pixels, u, v) == "readable" and pixels[v][u] == ink}
    if len(available) < 2 or not (model := learn(history, ink)):
        return {}
    box, _, sources, _ = model
    if center(box) != (x, y) or box not in current.boxes:
        return {}
    by_event = {event: command[1:] for event, command, _, _ in history}
    steps = {(by_event[b][0]-by_event[a][0], by_event[b][1]-by_event[a][1]) for a, b in zip(sources, sources[1:])}
    dx, dy = next(iter(steps))
    if any(dx*j != dy*i or dx*i+dy*j <= 0 for i, j in steps):
        return {}
    for _, _, left, right in history:
        if right.ticks is None:
            right.ticks = trace(left, right)
    clocks = predict_clocks(history, current, integral=True, rank_duration=True)
    result = {}
    for u, v in available:
        delta = (u-x, v-y)
        if delta not in steps and (x-u, y-v) not in steps:
            continue
        parts = list(clocks)
        if not placement(parts, history, current, (6, u, v), model=model):
            continue
        sites = [write[:2] for p in parts for write in p["writes"]]
        if len(sites) != len(set(sites)):
            continue
        extent = abs(u-x)+abs(v-y)
        result[u, v] = dict(origin=(x, y), delta=delta, span=extent if delta in steps else -extent, sources=sources)
    return result if len(result) >= 2 and any(p["span"] > 0 for p in result.values()) else {}


def placement_choice(leaders, tied):
    base = leaders[tied[0]]
    if not (reference := base.get("placement_probe")) or not ordinary(base):
        return None
    candidates = []
    for k in tied:
        row = leaders[k]
        m = row.get("placement_probe")
        if (m and ordinary(row) and m["origin"] == reference["origin"] and m["sources"] == reference["sources"]
                and m["span"] > max(0, reference["span"])):
            candidates.append(k)
    if candidates:
        best = max(candidates, key=lambda k: leaders[k]["placement_probe"]["span"])
        return best, dict(version=1, without=dict(action=base["action"], question=base["question"]),
                          changed_command=True, changed_question=True)


def bound_placement(arb, action):
    trial = arb["comparison"]["placement_experiment"]
    base = trial["without"]
    choice = arb.get("choice")
    candidates = arb.get("candidates") or []
    if not choice or choice not in candidates or choice["action"] != action or base["action"] == action:
        return False
    for p in candidates:
        if p["question"] == base["question"] and p["action"] == base["action"]:
            proposal = placement_choice({0: p, 1: choice}, [0, 1])
            return proposal is not None and proposal[1] == trial
    return False
