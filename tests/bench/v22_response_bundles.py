"""Independently check time and simultaneous paths, then combine the answers."""
from scripts.v22_operational import require
from tests.bench import v22_member_responses as models
from tests.bench import v22_inverse_reads as inv


def tick(lengths):
    n, total = len(lengths), sum(lengths)
    require(n and all(v in (0, 1) for v in lengths), "invalid cumulative clock")
    options = {lengths[n % k] for k in range(1, n//2+1) if lengths[k:] == lengths[:-k]}
    prefix = [0]
    for item in lengths:
        prefix.append(prefix[-1]+item)
    for d in range(1, 2*n+1):
        lo = max(0, (total*d-d+n)//n)
        for r in range(lo, ((total+1)*d-1)//n+1):
            # Phases satisfying floor((i*r+phase)/d)==prefix[i] form
            # an interval. Only its two endpoints can bound the next count.
            residues = [x*d-i*r for i, x in enumerate(prefix)]
            left, right = max(residues), min(residues)+d-1
            if left <= right:
                options.update(((n+1)*r+p)//d-total for p in (left, right))
            if len(options) > 1:
                return None
    return options.pop() if len(options) == 1 else None


def paths(layers):
    if len(layers) < 3 or not layers[0] or len({len(s) for s in layers}) != 1:
        return None
    lines = []
    for x, y in sorted(layers[0]):
        options = []
        for u, v in layers[1]:
            dx, dy = u-x, v-y
            if (dx or dy) and all((x+i*dx, y+i*dy) in layer for i, layer in enumerate(layers[2:], 2)):
                options.append((dx, dy))
                if len(options) > 1:
                    return None
        if len(options) != 1:
            return None
        lines.append((x, y, *options[0]))
    for i, layer in enumerate(layers):
        if {(x+i*dx, y+i*dy) for x, y, dx, dy in lines} != layer:
            return None
    return lines


def process(rows, full, command, a, b, frame):
    require([r for r in full if r["command"] == command] == rows and full[-1] == rows[-1]
            and all(x["after"] == y["before"] for x, y in zip(full, full[1:]))
            and len({r["event"] for r in full}) == len(full), "lost clock or order")
    events = list(map(occurrence, rows))
    other = {r.after.pixels[r.before.site(bit)-1] for r in events for bit in inv.indices(
        r.before.role(a) & ~(r.after.role(a) | r.after.role(b)))}
    # The exact output is already refuted. Refit only membership of b.
    domain = inv.Distinction(a, b).fit(events).domain
    if len(other) != 1 or not domain:
        return None
    extra, = other
    layers, counts = [], []
    for h in full:
        r = occurrence(h)
        require(r.before.shape == frame.shape == r.after.shape, "changed extent")
        mask = r.before.role(a) & r.after.role(extra)
        counts.append(int(bool(mask)))
        if mask:
            layers.append({(p % frame.stride+1, p//frame.stride+1) for p in inv.indices(mask)})
    routes = paths(layers)
    if not routes:
        return None
    k, ahead, writes = len(layers), tick(counts), set()
    if ahead not in (0, 1):
        return None
    if ahead:
        for x, y, dx, dy in routes:
            u, v = x+k*dx, y+k*dy
            if not (1 <= u <= frame.width and 1 <= v <= frame.height):
                return None
            n = u + (v-1)*frame.width
            if n in writes or frame.pixels[n-1] != a or models.relative(frame, frame.at(n), domain, a, b) != a:
                return None
            writes.add(n)
    return dict(sources=[r["event"] for r in full], extra=extra, reads=inv.offset_list(domain, frame),
                routes=routes, counts=counts, next=ahead, writes=sorted(writes))


def occurrence(r):
    return inv.Occurrence(r["event"], inv.Picture(r["before"]), inv.Picture(r["after"]))


def composed(item, costs):
    rows, full = item["rows"], item["history"]
    command = rows[-1]["command"]
    require(inv.legal(command) and all(r["command"] == command for r in rows)
            and all(inv.legal(r["command"]) for r in full), "unbound public command")
    a, b = item["prior"], item["target"]
    events = list(map(occurrence, rows))
    frame = events[-1].after
    result = models.revise(events, a, b, frame, costs)
    plan = process(rows, full, command, a, b, frame) if full and result["mode"] == "unresolved" else None
    result["plan"] = plan
    if plan:
        domain = sum(1 << (frame.zero + dy*frame.stride + dx) for dx, dy in plan["reads"])
    for values in result["predictions"]:
        n = values[0]
        answer = values[-1] if not plan else plan["extra"] if n in plan["writes"] else models.relative(
            frame, frame.at(n), domain, a, b)
        values.append(answer)
    return result
