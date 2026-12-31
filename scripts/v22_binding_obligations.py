"""Independently reconstruct a waiting binding on its original paid prefix."""
from scripts.v22_binding_semantics import fibre_check
from scripts.v22_factor_uses import evaluate, mask_inputs
from scripts.v22_operational import digest, require


def observation(review, key, t, width, job):
    original = review.witnesses[key][t]
    x = original["x"]
    columns = review.generated_columns.get((job, key, t), [])
    count = width-len(columns)-(2*len(x["images"])-3)
    extra = x.get("extra", [])
    require(0 <= count <= len(extra), "missing historical binding ports")
    return dict(original, x=dict(x, extra=extra[:count]+columns))


def occurrences(a, b):
    return [(w["parent"], t) for w in (a, b) for t in w["training"]] + [
        (a["parent"], a["settled"]), (b["parent"], b["settled"])]


def hints_for(review, width, at, index, roots):
    def local(i):
        return i if i <= 1 or i > index else index if i == 2 else i-1
    result = []
    for r in review.published.values():
        program = review.port_programs.get(r["id"])
        if not isinstance(program, dict) or program["width"] != width or r["through"] >= at:
            continue
        if not roots.isdisjoint(r["roots"]):
            continue
        for pair in program["ports"]:
            result.append(dict(id=r["id"], port=list(map(local, pair))))
    return result


def first_separator(operands, core, positions):
    first, second = {}, {}
    (j, i), (k, m) = core
    for used, p in enumerate(positions, 1):
        a, b = operands(j-1, p)[i-1], operands(k-1, p)[m-1]
        for table, x, y in ((first, a, b), (second, b, a)):
            prior, q = table.setdefault(x, (y, p))
            if prior != y:
                return [q, p], used
    return None, len(positions)


def candidate(review, pending, order, prefix):
    job, schema, a, b, width, index, portable = pending["job"]
    reads = order["reads"]
    at = 2*len(reads)
    if max(a["settled"], b["settled"]) >= at:
        return None
    paid = occurrences(a, b)
    rows = [observation(review, key, t, width, job) for key, t in paid]
    n = len(rows[0]["x"]["images"])
    hints = hints_for(review, n, at, index, set(a["roots"]+b["roots"]))
    key = digest([pending["key"], order["build"], order["catalog"], order["anchor"], prefix is not None, hints])
    if pending["blocked"] == key:
        return None
    tables = []
    for row in rows[:-2]:
        source = mask_inputs(row["x"], index)
        extra = [source[j-1] for j in review.binding_ports.get(job, [])]
        inputs = [evaluate(row["x"], index, w["replacement"])[0] for w in (a, b)]
        tables.append((inputs+extra, row["truth"]))
    before = fibre_check(tables)
    require(before["conflicts"], "unrequested new port")

    def freeze(state, port=None, origin=None, scanned=0, columns=None, after=None, sources=None):
        body = dict(id=job, key=key, state=state, at=at, port=port, origin=origin, scanned=scanned,
                    columns=columns or [], before=before, after=after or before, sources=sources or [])
        return dict(body, binding=digest([order["before"], body]))

    if a["ancestor"] is not None or portable is False:
        return freeze("unbound")
    for (_, t), row in zip(paid, rows, strict=True):
        require(0 < t//2 < len(reads) and reads[t//2] in row["roots"] and
                len(row["x"]["images"]) == n, "detached prior frame")
    if prefix is not None:
        require(len(prefix)+1 == len(reads), "prefix frame mismatch")
    limit = 0 if prefix is None else min(t//2 for _, t in paid)-1

    def operand(i, slot):
        x = rows[i]["x"]
        if slot > 0:
            return x["images"][slot-1]
        position = paid[i][1]//2+slot-1
        require(0 <= position < len(prefix), "future frame")
        return [int(prefix[position][k-1]) for k in x["sites"]]

    visited = set()

    def test(port, origin):
        token = tuple(sorted(port))
        if min(port) < -limit or token in visited:
            return None
        visited.add(token)

        def column(i):
            return [x == y for x, y in zip(operand(i, port[0]), operand(i, port[1]), strict=True)]

        cols = [column(i) for i in range(len(tables))]
        after = fibre_check([(v+[c], t) for (v, t), c in zip(tables, cols, strict=True)])
        if after["checked"] <= before["checked"] or all(c in after["conflicts"] for c in before["conflicts"]):
            return None
        cols += [column(len(tables)), column(len(tables)+1)]
        lag = max(0, -min(port))
        events = [e for _, t in paid for e in reads[t//2-lag-1:t//2]] if lag else []
        return freeze("expanded", port, origin, scanned, cols, after, list(dict.fromkeys(events)))

    scanned = 0
    for hint in hints:
        scanned += 1
        result = test(hint["port"], hint["id"])
        if result:
            return result
    positions = [*range(1, n+1), *range(-1, -limit-1, -1)]
    for core in before["conflicts"]:
        port, count = first_separator(operand, core, positions)
        scanned += count
        if port:
            result = test(port, None)
            if result:
                return result
    return freeze("unresolved", scanned=scanned)


def open_read(review, order, prefix):
    for pending in review.waiting_reads:
        result = candidate(review, pending, order, prefix)
        if result:
            return result
    return None


def settle_read(review, issue, payment, out):
    if issue is None:
        return require(payment is None, "spurious read charge")
    pos = next(i for i, req in enumerate(review.waiting_reads) if req["job"][0] == issue["id"])
    req = review.waiting_reads[pos]
    job, schema, a, b, width, index, program = req["job"]
    state = issue["state"]
    expected = dict(id=job, binding=issue["binding"], state=state, schema=None)
    if state == "expanded":
        def move(i):
            return i if i <= 1 or i > index else 2 if i == index else i+1

        for (name, t), column in zip(occurrences(a, b), issue["columns"], strict=True):
            review.generated_columns.setdefault((job, name, t), []).append(column)
        raw = review.witnesses[a["parent"]][a["settled"]]["x"]["images"]
        ports = [] if program is True else program["ports"]
        new = dict(version=1, phase="before", width=len(raw), ports=ports+[list(map(move, issue["port"]))])
        extended = digest(["extended-binding/v1", schema, new])
        expected["schema"] = extended
        review.binding_ports.setdefault(job, []).append(width+1)
        review.bindings.append((job, extended, a, b, width+1, index, new))
        del review.waiting_reads[pos]
    else:
        req["blocked"] = issue["key"]
    require(digest(payment) == digest(expected), "changed expanded port")
    out["factor_binding_read_"+state] += 1
