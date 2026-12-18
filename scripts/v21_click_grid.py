"""Reconstruct exact public click coordinates without positing a board or a causal role."""

from collections import Counter, defaultdict
from math import gcd

from tests.bench.v14_numeric_process import digest, shape


def coordinate(value):
    return type(value) is int and 0 <= value < 64


def screen_point(origin, unit, offset, denominator, direction="screen_xy"):
    """The only declared basis is x along columns and y along rows."""
    if (len(origin) != 2 or not all(map(coordinate, origin)) or direction != "screen_xy" or type(unit) is not int or not 1 <= unit <= 64
            or type(denominator) is not int or not 1 <= denominator <= 64
            or not isinstance(offset, (list, tuple)) or len(offset) != 2 or not all(map(coordinate, offset))
            or gcd(denominator, *offset) != 1):
        return None
    scaled = [v * unit for v in offset]
    if any(v % denominator for v in scaled):
        return None
    point = [a + b // denominator for a, b in zip(origin, scaled, strict=True)]
    if not all(map(coordinate, point)):
        return None
    # Recover the original reduced local address, never the nearest pixel.
    delta = [p - a for p, a in zip(point, origin, strict=True)]
    common = gcd(unit, *delta)
    if [v // common for v in delta] != list(offset) or unit // common != denominator:
        return None
    return point


def basis(partition, root):
    parts, _, kinds, parents = partition
    color, support = parts[root]
    origin = [min(c) for c in zip(*support)]
    template = shape(color, support)
    unit = 0
    for x, y in support:
        for dx, dy in ((1, 0), (0, 1)):
            if (x - dx, y - dy) in support:
                continue
            width = 1
            while (x + width * dx, y + width * dy) in support:
                width += 1
            unit = gcd(unit, width)
    tiles = sorted({(x // unit, y // unit, c) for x, y, c in template})
    if len(tiles) * unit * unit != len(support):
        unit, tiles = 1, template
    return dict(root=root, origin=origin, cells=len(support), pigment=color,
                template=digest(template), kind=kinds[root], alternatives=parents[root],
                unit=unit, units=[n for n in range(1, unit + 1) if unit % n == 0],
                geometry=digest([(x, y) for x, y, _ in tiles]), appearance=digest(tiles))


def public_grid(before, partition, candidates, action):
    """One address per point with every reader's one-based index in the frozen arbitration."""
    _, owner, kinds, _ = partition
    readers = defaultdict(list)
    sources = []
    for index, proposal in enumerate([*candidates, dict(action=action)], 1):
        a = proposal["action"]
        if a["id"] != 6:
            continue
        if (type(a["id"]) is not int or set(a) != {"id", "x", "y"}
                or not coordinate(a["x"]) or not coordinate(a["y"])):
            raise ValueError("Invalid grid click command")
        indices = readers[a["x"], a["y"]]
        if index <= len(candidates):
            indices.append(index)
            if not (all(type(proposal.get(k)) is str for k in ("question", "source", "reason"))
                    and type(proposal.get("ready")) is bool):
                raise ValueError("Click address lacks its original candidate")
            sources.append(dict(index=index, **{k: proposal[k] for k in ("question", "source", "reason", "ready")}))
    points, bases = [], {}
    for p, indices in sorted(readers.items()):
        root = owner.get(p)
        kind = kinds.get(root, "unread")
        mappings = []
        if root is not None:
            if root not in bases:
                bases[root] = basis(partition, root)
            support = bases[root]
            delta = [x - start for x, start in zip(p, support["origin"], strict=True)]
            for unit in support["units"]:
                divisor = gcd(unit, *delta)
                denominator = unit // divisor
                offset = [v // divisor for v in delta]
                point = screen_point(support["origin"], unit, offset, denominator)
                if point != list(p) or owner.get(tuple(point)) != root or p not in partition[0][root][1]:
                    raise ValueError("Grid inverse missed the original public support")
                mappings.append(dict(unit=unit, offset=offset, denominator=denominator,
                                     remainder=[v * unit % denominator for v in offset],
                                     cell=[v // unit for v in delta]))
        points.append(dict(point=list(p), readers=indices, root=root, kind=kind, mappings=mappings, inverse=kind))
    return dict(version=1, before=before, direction="screen_xy", sources=sources,
                bases=[bases[r] for r in sorted(bases)], points=points)


def check_grid_protocol(session, decision=None):
    key = "click_grid_version"
    if key in session and (type(session[key]) is not int or session[key] != 1
                           or type(session.get("click_binding_version")) is not int
                           or session["click_binding_version"] != 1):
        raise ValueError("Invalid public click mapping protocol")
    if decision is not None and (domain := decision.get("click_binding_domain")) is not None:
        if ("grid_to_screen" in domain) != (key in session):
            raise ValueError("Missing or invented public click grid")


def compact_grid(grid, action):
    from tests.bench.v14_computation_process import digest as wire_hash

    address = None
    if action["id"] == 6:
        selected, = (p for p in grid["points"] if p["point"] == [action["x"], action["y"]])
        basis = next((b for b in grid["bases"] if b["root"] == selected["root"]), None)
        address = dict(selected, basis=basis)
    counts = Counter(p["kind"] for p in grid["points"])
    return dict(version=grid["version"], before=grid["before"], direction=grid["direction"],
                counts={k: counts[k] for k in ("object", "background", "ambiguous", "unread")},
                point_count=len(grid["points"]), reader_count=len(grid["sources"]),
                multi_unit=sum(len(p["mappings"]) > 1 for p in grid["points"]), seal=wire_hash(grid), address=address)


def check_grid(domain, before, partition, decision, action, report, *, expand=False):
    arbitration = decision.get("task_arbitration") or decision.get("query_arbitration") or {}
    candidates = arbitration.get("candidates", ())
    grid = public_grid(before, partition, candidates, action)
    summary = compact_grid(grid, action)
    frozen = "grid_to_screen" in domain
    if frozen and digest(summary) != digest(domain["grid_to_screen"]):
        raise ValueError("Public click grid differs from the original support or reader")
    if report is not None:
        report.update(summary, evidence="frozen" if frozen else "reconstructed")
        if expand:
            report["details"] = grid
    return summary
