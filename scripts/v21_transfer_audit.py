"""Independently reconstruct a transferred member permutation and its residual."""
from collections import Counter
from itertools import accumulate
from math import floor

from scripts.v21_common_actions import require


def positions(points, before):
    height, width = before.shape
    seq = tuple(map(tuple, points))
    require(seq and len(set(seq)) == len(seq) and all(type(x) is type(y) is int
            and 0 <= x < width and 0 <= y < height for x, y in seq), "invalid control members")
    return seq


def difference(p, q):
    return p[0]-q[0], p[1]-q[1]


def offsets(group):
    return tuple(difference(p, group[0]) for p in group)


def permutation(raw, size):
    require(len(raw) == size and all(type(i) is int for i in raw)
            and set(raw) == set(range(1, size+1)), "invalid control permutation")
    return [i-1 for i in raw]


def recover_motion(record, before, region, history):
    mode = record["mode"]
    rule = record["rule"]
    if mode == "inactive":
        require(rule is None and not record["groups"] and not record["move"], "moving inactive control")
        if history is not None:
            for key in record["sources"]:
                action, a, b = history[key]
                require(action[0] == 6 and (a == b).all(), "inactive example had an effect")
        return {}
    require(mode in ("direct", "translated", "reverse", "paired_reverse") and rule
            and rule["sources"] and set(rule["sources"]) <= set(record["sources"]), "unsupported control transfer")
    groups = [positions(g, before) for g in record["groups"]]
    base = [positions(g, before) for g in rule["members"]]
    require(1 < len(base) <= len(groups) and set(groups) <= set(region)
            and len(set(groups)) == len(groups), "transfer lost a member")
    shift = difference(groups[0][0], base[0][0])
    require((shift != (0, 0)) == (mode == "translated")
            and all(len(a) == len(b) and all(difference(p, q) == shift for p, q in zip(a, b))
                    for a, b in zip(groups, base)), "inconsistent transfer offset")
    old = permutation(rule["move"], len(base))
    move = permutation(record["move"], len(groups))
    forward = move
    if mode in ("reverse", "paired_reverse"):
        forward = [0]*len(move)
        for i, j in enumerate(move):
            forward[j] = i
    # Suppressing the new sites must exactly recover every edge of
    # the original action. Every insertion uses a recurring measured step.
    deltas = Counter(difference(base[j][0], base[i][0]) for i, j in enumerate(old))
    visited = set()
    for i, j in enumerate(old):
        k = forward[i]
        step = difference(groups[k][0], groups[i][0])
        while k >= len(base):
            require(k not in visited and deltas[step] > 1, "invented step or duplicate site")
            visited.add(k)
            require(difference(groups[forward[k]][0], groups[k][0]) == step, "irregular inserted motion")
            k = forward[k]
        require(k == j, "transfer contradicts original permutation")
    require(len(visited) == len(groups)-len(base), "unexplained additional cycle")
    result = {}
    for i, j in enumerate(move):
        require(offsets(groups[i]) == offsets(groups[j]), "unaligned sites")
        for (x, y), target in zip(groups[i], groups[j]):
            result[target] = int(before[y, x])
    if history is not None:
        for key in rule["sources"]:
            action, start, end = history[key]
            require(action[0] == 6 and any(start[y, x] != end[y, x] for g in base for x, y in g)
                    and all(start[y, x] == end[v, u] for i, j in enumerate(old)
                            for (x, y), (u, v) in zip(base[i], base[j], strict=True)), "missing source response")
    return result


def next_count(counts):
    line = list(accumulate(counts, initial=0))
    low, high = 0, float("inf")
    for j in range(1, len(line)):
        for i in range(j):
            delta = line[j]-line[i]
            low = max(low, (delta-1)/(j-i))
            high = min(high, (delta+1)/(j-i))
            if low >= high:
                return None
    slope = (low+high)/2
    residual = [v-k*slope for k, v in enumerate(line)]
    phase = (max(residual)+min(residual)+1)/2
    return floor(phase+len(line)*slope)-line[-1]


def side_effect(record, before, covered, history):
    series = record["series"]
    ids = series["indices"]
    require(ids and len(ids) == len(set(ids)) and set(ids) <= set(record["reads"]), "unbound series")
    if series["mode"] == "hold":
        require(record["side"] == "hold", "moving fixed exterior")
        return {}
    direction = series["direction"]
    axis = series["axis"]-1
    counts = series["counts"]
    require(axis in (0, 1) and series["mode"] == "advance" and direction in (-1, 1)
            and len(counts) == len(ids) and all(type(n) is int and n >= 0 for n in counts)
            and sum(counts) >= 2 and series["value"] != series["prior"], "invalid external sweep")

    def position(k):
        pair = (series["next"]+k*direction, series["fixed"])
        return pair if axis == 0 else pair[::-1]

    if history is not None:
        start = -sum(counts)
        for ref, n in zip(ids, counts):
            _, a, b = history[ref]
            rows, cols = (a != b).nonzero()
            outside = set(zip(cols, rows))-covered
            require({position(k) for k in range(start, start+n)} == outside
                    and all(a[y, x] == series["prior"] and b[y, x] == series["value"] for x, y in outside),
                    "external advance lacks prior evidence")
            start += n
    n = 0 if record["mode"] == "inactive" else next_count(counts)
    height, width = before.shape
    output = {}
    if n is not None:
        for k in range(n):
            x, y = position(k)
            if ((x, y) in covered or not (0 <= x < width and 0 <= y < height)
                    or before[y, x] != series["prior"]):
                n = None
                output.clear()
                break
            output[x, y] = series["value"]
    require(record["side"] == ("unknown" if n is None else "advance" if n else "hold"),
            "incorrect external outcome")
    return output


def check_common_transfer(record, before, command, final, available, history=None):
    trigger = positions(record["trigger"], before)
    reads = set(record["reads"])
    require(command[0] == 6 and tuple(command) == tuple(record["command"]) and tuple(command[1:]) in trigger
            and all(before[y, x] == record["pigment"] for x, y in trigger)
            and len(reads) == len(record["reads"]) and reads <= available and record["sources"]
            and set(record["sources"]) <= reads and len(set(record["sources"])) == len(record["sources"])
            and (history is None or reads <= history.keys()), "unbound transfer input")
    region = [positions(g, before) for g in record["region"]]
    covered = {p for g in region for p in g}
    require(covered and len(covered) == sum(map(len, region)), "overlapping control sites")
    moving = recover_motion(record, before, region, history)
    predicted = {**moving, **side_effect(record, before, covered, history)}
    changes = {(0, x, y, int(before[y, x]), c) for (x, y), c in predicted.items() if before[y, x] != c}
    require(changes == set(map(tuple, record["edits"])) and len(changes) == len(record["edits"]),
            "incorrect motion concretization")
    claims = {(x, y): b for _, x, y, _, b in changes}
    prior = {tuple(e[:2]): tuple(e) for e in record["prior"]}
    height, width = before.shape
    require(len(prior) == len(record["prior"]) and all(0 <= x < width and 0 <= y < height
            and before[y, x] == old and old != new for x, y, old, new in prior.values()), "invalid transfer prior")
    require(len(record["held"]) == len(record["anchors"]) == len(record["witnesses"]), "lost hold evidence")
    for row, start, source in zip(record["held"], record["anchors"], record["witnesses"]):
        phase, x, y, a, b = row
        point = x, y
        anchor = positions([start], before)[0]
        require(phase == 0 and point in prior and source in reads and point not in claims
                and prior[point][2] == a == b == predicted.get(point, a), "invalid transfer hold")
        if point not in covered:
            series = record["series"]
            require(series["mode"] == "advance" and record["side"] != "unknown", "hold outside action")
            axis = series["axis"]-1
            require(point[1-axis] == series["fixed"] and a == series["prior"] and prior[point][3] == series["value"]
                    and (point[axis]-series["next"])*series["direction"] >= 0, "invalid held advance")
        if anchor != point:
            group = next((g for g in region if point in g), None)
            peer = next((g for g in region if anchor in g), None)
            require(group and peer and offsets(group) == offsets(peer)
                    and group.index(point) == peer.index(anchor), "incompatible hold witness")
        if history is not None:
            _, left, right = history[source]
            u, v = anchor
            require(left[v, u] == right[v, u] == a, "missing held reading")
        claims[point] = b
    require(claims, "empty transfer")
    shared = prior.keys() & claims.keys()
    opposed = {prior[p] for p in shared if prior[p][3] != claims[p]}
    eq = record["reconciliation"]
    require(eq["overlap"] == len(shared) and eq["agreed"] == len(shared)-len(opposed)
            and len(eq["opposed"]) == len(opposed) == len(record["removals"])
            and set(map(tuple, eq["opposed"])) == {tuple(r["edit"]) for r in record["removals"]} == opposed,
            "wrong transfer equalizer")
    for removal in record["removals"]:
        p = tuple(removal["edit"][:2])
        require(removal["reason"] == ("different_source" if p in moving
                else "outside_motion" if p in covered else "residual"), "incorrect transfer removal")
    require(final == (set(prior.values())-opposed) | {e[1:] for e in changes}, "lost transfer consequence")


def issued_prefixes(path, *, holds=None):
    """Reconstruct both history scopes, stopping before reading each command's result."""
    import numpy as np

    from tests.bench.v21_unseen_protocol import Issue, events
    from scripts.v21_transport_audit import TransportAudit

    segment, level, orders = {}, {}, {}
    transport = TransportAudit()
    previous = None
    before, status = None, None
    for event in events(path):
        if isinstance(event, Issue):
            command = event.command
            if command[0]:
                yield event.step, command, before, segment, level, orders, transport, previous
            continue
        frames = np.frombuffer(event.pixels, np.uint8).reshape(-1, event.height, event.width)
        if command[0]:
            transport.observe(command, str(previous.step), str(event.step), previous.image, event.aligned)
            if holds is not None and event.aligned:
                holds.observe(str(event.step), previous.image, previous.width, previous.menu, command,
                              tuple(f.tobytes() for f in frames))
        else:
            transport.previous = None
        previous = event
        if command[0] and event.aligned:
            key = str(event.step)
            level[key] = segment[key] = (command, before, frames[-1])
            orders[key] = (command, before, list(frames))
        else:
            segment.clear()
            if holds is not None:
                holds.restart(clear=status != event.current[1] or (before is not None and before.shape != frames[-1].shape))
            if status != event.current[1] or (before is not None and before.shape != frames[-1].shape):
                level.clear()
                orders.clear()
        before, status = frames[-1], event.current[1]


def audit_matrix(path, *, public=()):
    """Replay consecutive pre-action rows, keeping histories separate for each capture."""
    import gzip
    import json

    import numpy as np

    from scripts.v21_action_category import verify_category
    from tests.bench.v21_common_online import check_generation

    counts = Counter()
    from scripts.v21_hold_audit import HoldAudit
    streams, captures, holds = {}, {}, {}
    paths = {p.name.split(".")[0]: p for p in public}
    with gzip.open(path, "rt") as source:
        for raw in source:
            row = json.loads(raw)
            index, command, ticket = row["number"], row["command"], row["ticket"]
            before = np.frombuffer(bytes.fromhex(row["screen"]), np.uint8).reshape(row["shape"], order="F")
            history, previous = streams.setdefault(row["game"], ({}, None))
            require(index == len(history)+1+(previous is not None), "missing or duplicate matrix step")
            if previous is not None:
                history[str(index-1)] = (*previous, before)
            # Zero denotes the opening observation. Only actual actions enter history.
            require(set(ticket["reads"])-{"0"} <= history.keys(), "non-prefix matrix reading")
            if ticket["version"] >= 45:
                require("category" in ticket, "missing matrix category commitment")
                if ticket["category"] is not None:
                    counts.update(verify_category(ticket["category"]))
            if paths:
                name = row["game"]
                require(name in paths, "missing public matrix capture")
                if name not in captures:
                    holds[name] = HoldAudit()
                    captures[name] = issued_prefixes(paths[name], holds=holds[name])
                expected = next(captures[name], None)
                require(expected is not None and (index, tuple(command)) == expected[:2]
                        and np.array_equal(before, expected[2]), "matrix prefix differs from public capture")
                verifier, prior = expected[6:]
                verifier.prepare(ticket, name, str(prior.step), prior.image, prior.width, prior.menu, tuple(command))
                holds[name].prepare(ticket, prior.image, prior.width, prior.menu, tuple(command))
                counts["induced_holds"] += int(ticket.get("holding") is not None)
                if ticket.get("transport") is not None:
                    counts["rebound_claims"] += len(ticket["transport"]["items"])
                    counts["rebound_writes"] += len(ticket["transport"]["extra"])
                check_generation(ticket, before, command, history=expected[3],
                                 clock_history=expected[4], order_history=expected[5])
            else:
                require(ticket["version"] < 44, "section audit needs original public captures")
                check_generation(ticket, before, command, history=history)
            action = ticket["generation"]["programs"].get("transfer")
            if action:
                counts[action["mode"]] += 1
                counts["writes"] += len(action["edits"])
                counts["holds"] += len(action["held"])
            counts["checked"] += 1
            streams[row["game"]] = (history, (command, before))
    require(counts["checked"], "empty matrix")
    require(all(next(stream, None) is None for stream in captures.values()), "truncated public matrix")
    return dict(counts)


if __name__ == "__main__":
    import argparse
    import json

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix")
    from pathlib import Path

    parser.add_argument("--public", type=Path, help="directory of original public .jsonl.gz captures")
    args = parser.parse_args()
    print(json.dumps(audit_matrix(args.matrix, public=args.public.glob("*.jsonl.gz") if args.public else ()),
                     sort_keys=True))
