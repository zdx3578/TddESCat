"""Independently reconstruct the observed quotients of a paid command.

A diagram is a compact dispatch-local dictionary. No admission is derived
from its labels. Every numerical check below uses the earlier public frames.
"""
from collections import defaultdict
from functools import lru_cache
from math import gcd
from scripts.v21_scoped_claims import digest


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def at(rows, i):
    require(type(i) is int and 0 < i <= len(rows), "Unbound quotient index")
    return rows[i-1]


def unique(row, fields):
    require(type(row) is dict and row.keys() == set(fields.split()), "Wrong diagram fields")


def unpack(group, reads):
    diagram = group["diagram"]
    unique(diagram, "rows paths readers templates factors")
    pairs = diagram["rows"]
    require(pairs and all(len(pair) == 2 and set(pair) <= reads for pair in pairs)
            and len({e for _, e in pairs}) == len(pairs), "Unbound quotient evidence")
    base = digest([group["port"], group["targets"], pairs])
    factors, paths = diagram["factors"], diagram["paths"]
    hashes = list(map(digest, paths))
    projections = list(map(digest, factors))
    inputs, visited = [], set()
    for i, alias, value in diagram["readers"]:
        path = at(paths, i)
        visited.add(i)
        end = path["arrows"][-1][1] if path["arrows"] else 1
        inputs.append((at(at(path["nodes"], end), alias), value, at(hashes, i)))
    require(len(visited) == len(paths), "Unused quotient graph")
    templates = diagram["templates"]
    seen = [set(), set(), set()]
    for use in group["active"]:
        unique(use, "template inputs factor")
        template = at(templates, use["template"])
        unique(template, "scope reference answer")
        selected = [at(inputs, j) for j in use["inputs"]]
        version = digest([template["scope"], template["reference"], [r[0] for r in selected],
                          [r[1] for r in selected], template["answer"]])
        seen[0].add(use["template"])
        seen[1].update(use["inputs"])
        seen[2].add(use["factor"])
        yield version, [base, [r[2] for r in selected], at(projections, use["factor"]), version]
    require([len(s) for s in seen] == list(map(len, (templates, inputs, factors))),
            "Unused quotient reader, factor or template")


def labels(rows):
    ids = {}
    return tuple(ids.setdefault(row, len(ids) + 1) for row in rows)


def command(event):
    action = event["action"]
    return action["id"], action.get("x", -1), action.get("y", -1)


def change(a, b):
    require(len(a) == len(b) and len(a[0]) == len(b[0]), "Unaligned quotient response")
    return tuple((x, y, a[y][x], b[y][x]) for x in range(len(a[0])) for y in range(len(a))
                 if a[y][x] != b[y][x])


def inputs(event, receipt):
    before = event["before_ref"]
    p, frame = receipt(before)
    require(p["event_id"] == before and p["sequence"] < event["sequence"]
            and p["completion"] == "confirmed" and 1 <= command(p)[0] <= 6, "Invalid quotient predecessor")
    old, previous = receipt(p["before_ref"])
    require(old["event_id"] == p["before_ref"] and old["sequence"] < p["sequence"],
            "Lost quotient predecessor frame")
    end = frame["frame"][-1]
    edits = change(previous["frame"][-1], end)
    center = tuple((min(z) + max(z))//2 for z in zip(*(t[:2] for t in edits))) if edits else (-1, -1)
    now, prior = command(event), command(p)
    scope = [bool(edits), prior[0] == 6, now[0] == 6]
    values = dict(current_kind=now[0], previous_kind=prior[0], edit_count=len(edits),
                  window_count=len(frame["frame"]))
    if edits:
        values["location"] = center
    if prior[0] == 6:
        values["previous_click"] = prior[1:]
    if now[0] == 6:
        values["click"] = now[1:]
        if prior[0] == 6:
            values["displacement"] = (now[1]-prior[1], now[2]-prior[2])
        if edits:
            values["from_effect"] = (now[1]-center[0], now[2]-center[1])
    return dict(scope=scope, frame=end, edits=edits, values=values)


def origin(x, ref):
    if ref == "screen":
        return 0, 0
    field = {"member": "location", "click": "click"}.get(ref)
    require(field in x["values"], "Unbound quotient origin")
    return x["values"][field]


def raw(x, root):
    field, op, arg = root
    values, frame = x["values"], x["frame"]
    if field == "public_cell":
        require(op == "at" and type(arg) is int and arg > 0, "Bad absolute reading")
        col, row = divmod(arg-1, len(frame))
    elif field == "relative_cell":
        col, row = origin(x, op)
        col, row = col + arg[0], row + arg[1]
    else:
        require(field in values and op == "identity" and arg is None, "Unknown root reading")
        return values[field]
    require(0 <= row < len(frame) and 0 <= col < len(frame[0]), "Unknown cell at dispatch")
    return frame[row][col]


def sites(x, port):
    require(len(port) == 4 and port[0] == x["scope"], "Wrong member context")
    if port[1] == "point":
        require(port[2:] == [-1, -1], "Bad point projection")
        points = [origin(x, "click")]
    else:
        require(port[1] == "port", "Unrecognized quotient port")
        points = [(c, r) for c, r, a, b in x["edits"] if [a, b] == port[2:]]
    require(points, "Missing member sites")
    return points


def outputs(x, final, ref, port):
    if port is None:
        u, v = origin(x, ref)
        return tuple((c-u, r-v, a, b) for c, r, a, b in change(x["frame"], final))
    require(ref == "port", "Different member reference")
    points = sites(x, port)
    observed = {x["frame"][r][c] for c, r in points}
    after = {final[r][c] for c, r in points}
    require(len(observed) == 1, "Mixed member preimage")
    value = 256 if observed == after else next(iter(after)) if len(after) == 1 else -1
    return ((0, 0, port[3], value),)


def targets(x, template, port):
    answer = template["answer"]
    if port is None:
        u, v = origin(x, template["reference"])
        return [[a+u, b+v, old, value] for a, b, old, value in answer]
    require(len(answer) == 1 and answer[0][:3] == [0, 0, port[3]], "Unbound uniform prediction")
    value = answer[0][3]
    require(0 <= value <= 256, "Unresolved member prediction")
    return [[c, r, x["frame"][r][c], x["frame"][r][c] if value == 256 else value]
            for c, r in sites(x, port)]

def color_key(value):
    return list(value) if isinstance(value, tuple) else value


def coordinate(op, value):
    x, y = value
    n = gcd(x, y)
    if op == "column":
        return x
    if op == "row":
        return y
    if op == "size":
        return n
    if op == "side":
        return (x > 0)-(x < 0), (y > 0)-(y < 0)
    require(op == "direction", "Unknown coordinate program")
    return x//max(1, n), y//max(1, n)


def proper(fine, coarse):
    return len(set(fine)) > len(set(coarse)) and len(set(zip(fine, coarse))) == len(set(fine))


def purposes(outputs, unresolved):
    answer = labels(outputs)
    if unresolved:
        answer = labels(0 if i in unresolved else a for i, a in enumerate(answer, 1))
    return (answer, labels(map(len, outputs)),
            labels(tuple(sorted({e[3] for e in row})) for row in outputs),
            labels(not row for row in outputs))


def check_path(path, samples, current, questions):
    """Induce all maps in this root family, then check the complete lower interval."""
    unique(path, "nodes arrows")
    nodes, arrows = path["nodes"], path["arrows"]
    require(nodes and len(nodes[0]) == 1, "Missing or substituted quotient root")
    root, = nodes[0]
    require(len(root) == 3, "Already transformed root")
    data = [raw(x, root) for x in samples]
    live = raw(current, root)
    seed = labels(data)
    if not arrows:
        require(len(nodes) == 1, "Missing parent map")
        return [(tuple(data), live)], 0
    definitions = {seed: [(root, data, live)]}
    width = max(seed)
    if isinstance(data[0], tuple):
        for op in ("column", "row", "direction", "size", "side"):
            values = [coordinate(op, v) for v in data]
            code = labels(values)
            if 1 < max(code) < width:
                definitions.setdefault(code, []).append(([root[0], op, None], values, coordinate(op, live)))
    seen = set()
    for q in questions:
        bundles = [set() for _ in range(width)]
        for a, b in zip(seed, q):
            bundles[a-1].add(b)
        classes = labels(map(frozenset, bundles))
        if not 1 < max(classes) < width or classes in seen:
            continue
        seen.add(classes)
        values = [classes[a-1] for a in seed]
        table = dict(zip(data, values))
        pairs = [[color_key(k), v] for k, v in sorted(table.items())]
        name = root+[pairs] if root[0] in ("public_cell", "relative_cell") else [root[0], "class", pairs]
        definitions.setdefault(labels(values), []).append((name, values, table.get(live)))
    lookup = {digest([d[0] for d in entries]): col for col, entries in definitions.items()}
    cols = [lookup.get(digest(node)) for node in nodes]
    require(None not in cols and len(set(cols)) == len(cols), "Lost quotient alias or unrelated root")
    end = at(cols, arrows[-1][1])
    # Compute the covering relation independently on the finite observations.
    required = {p for p in definitions if p == end or proper(p, end)}
    require(required == set(cols), "Missing or superfluous intermediate quotient")
    edges = {(p, q) for p in required for q in required if proper(p, q)
             and not any(proper(p, v) and proper(v, q) for v in required)}
    depth = {seed: 0}
    for i, j, table in arrows:
        p, q = at(cols, i), at(cols, j)
        require((p, q) in edges and p in depth, "Repeated, incomparable or skipped projection")
        edges.remove((p, q))
        require(len(table) == max(p) and all(type(a) is int for a in table) and
                tuple(table[k-1] for k in p) == q, "False quotient witness")
        depth[q] = max(depth.get(q, 0), depth[p] + 1)
    require(not edges, "Missing direct parent")
    return [(tuple(values), value) for _, values, value in definitions[end]], depth[end]


def factor_for(columns, outputs, question):
    # A row with contradictory outputs stays visible as an unresolved class.
    n = len(outputs)
    key = labels(zip(*columns)) if columns else (1,) * n
    fibres = defaultdict(set)
    for i, k in enumerate(key):
        fibres[k].add(outputs[i])
    unresolved = [i for i, k in enumerate(key, 1) if len(fibres[k]) > 1]
    require(question["unresolved"] == unresolved, "Changed unresolved quotient rows")
    answers = purposes(outputs, set(unresolved))[0]
    table = dict(zip(key, answers))
    require(all(table[k] == target for k, target in zip(key, answers)), "Multivalued joint answer")
    expected = dict(classes=list(key), table=[table[k] for k in range(1, max(key)+1)], unresolved=unresolved)
    require(digest(expected) == digest(question), "Incorrect joint factor")
    return key


def verify(groups, event, receipt):
    """Read only the predecessors and training receipts, even during settlement."""
    require(callable(receipt), "Missing public reader for quotient evidence")
    current = inputs(event, receipt)
    now, before = event["sequence"], event["before_ref"]
    memo = dict()

    def previous(pair):
        base, ref = pair
        require(type(ref) is str and ref and "/" not in ref and ref not in (".", "..") and
                ref != event["event_id"], "Invalid quotient source reference")
        if ref not in memo:
            source, response = receipt(ref)
            require(source["event_id"] == ref and source["completion"] == "confirmed" and
                    1 <= command(source)[0] <= 6 and source["sequence"] < now,
                    "Future or unconfirmed quotient sample")
            memo[ref] = (source, inputs(source, receipt), response["frame"][-1])
        source, x, final = memo[ref]
        require(source["before_ref"] == base and x["scope"] == current["scope"],
                "Quotient crossed an action or scope")
        return source["sequence"], x, final

    total = dict(event=event["event_id"], before=before, graphs=0, arrows=0, depth=0, applications=0,
                 derived=0, absolute=0, relative=0, factors=0, member=0)
    for group in groups:
        diagram = group["diagram"]
        rows = [previous(pair) for pair in diagram["rows"]]
        require(rows and all(a[0] < b[0] for a, b in zip(rows, rows[1:])), "Changed quotient row order")
        samples = [r[1] for r in rows]
        port = group["port"]
        require((port is None) == (group["kind"] == "endpoint"), "Wrong paid quotient kind")
        total["graphs"] += len(diagram["paths"])
        total["arrows"] += sum(len(x["arrows"]) for x in diagram["paths"])
        total["factors"] += len(diagram["factors"])
        total["applications"] += len(group["active"])
        results = {}
        for template in diagram["templates"]:
            ref = template["reference"]
            require(digest(template["scope"]) == digest(current["scope"]) and
                    digest(group["targets"]) == digest(targets(current, template, port)),
                    "Wrong template, position or answer")
            if ref not in results:
                results[ref] = [outputs(x, final, ref, port) for _, x, final in rows]

        @lru_cache(None)
        def projection(ref, factor, index):
            f = at(diagram["factors"], factor)
            return check_path(at(diagram["paths"], index), samples, current,
                              purposes(results[ref], set(f["unresolved"])))

        @lru_cache(None)
        def evaluate(ref, factor, index):
            pid, alias, value = at(diagram["readers"], index)
            path = at(diagram["paths"], pid)
            terminal, depth = projection(ref, factor, pid)
            total["depth"] = max(total["depth"], depth)
            values, observed = at(terminal, alias)
            require(observed is not None and digest(observed) == digest(value), "Unobserved or false program reading")
            return values, observed, depth, path["nodes"][0][0][0]

        checked = set()
        for use in group["active"]:
            template = at(diagram["templates"], use["template"])
            ref, factor = template["reference"], use["factor"]
            f = at(diagram["factors"], factor)
            readings = [evaluate(ref, factor, index) for index in use["inputs"]]
            total["derived"] += int(any(r[2] for r in readings))
            total["absolute"] += int(any(r[3] == "public_cell" for r in readings))
            total["relative"] += int(any(r[3] == "relative_cell" for r in readings))
            total["member"] += int(port is not None)
            raw_values = [r[0] for r in readings]
            observed = tuple(r[1] for r in readings)
            images = tuple(labels(col) for col in raw_values)
            matches = tuple(i for i in range(len(rows)) if all(r[0][i] == r[1] for r in readings))
            key = (use["template"], factor, images, matches)
            if key in checked:
                continue
            checked.add(key)
            answers = results[ref]
            factor_for(images, answers, f)
            require(len(matches) >= 2 and all(i+1 not in f["unresolved"] for i in matches) and
                    any(samples[i]["values"]["current_kind"] == command(event)[0] for i in matches) and
                    all(digest(answers[i]) == digest(template["answer"]) for i in matches),
                    "Unsupported quotient answer at this position")
            # No selected axis can be omitted without a counterexample on
            # the observed (including unresolved) answer labels.
            purpose = purposes(answers, set(f["unresolved"]))[0]
            for j in range(len(observed)):
                reduced = images[:j] + images[j+1:]
                other = labels(zip(*reduced)) if reduced else (1,) * len(rows)
                require(len(set(zip(other, purpose))) > len(set(other)), "Redundant quotient reader")
        evaluate.cache_clear()
        projection.cache_clear()
    return total
