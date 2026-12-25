"""Recompute an aggregate and its finite member translation from the issue alone."""

from collections import Counter

from scripts.v21_common_actions import require


def centre(name, sites):
    def axis(index):
        values = sorted(p[index] for p in sites)
        n = len(values)
        if name == "bounds_centre":
            return (values[0] + values[-1]) // 2
        if name == "median_site":
            return values[(n - 1) // 2]
        q, r = divmod(sum(values), n)
        if name == "lower_mean":
            return q
        if name == "upper_mean":
            return q + int(r > 0)
        require(name == "nearest_mean", "unknown aggregate")
        return q + int(2 * r > n or 2 * r == n and q % 2 == 1)

    require(sites, "empty member projection")
    return axis(0), axis(1)


def check_family(version, claim, exterior, command, before):
    """Verify a shared reader, not the hidden identity of an object."""
    require(version >= 43 and command[0] == 6 and claim["status"] == "issued"
            and claim.get("motion") is None and claim.get("members") is None, "wrong family protocol")
    support = set(claim["support"])
    counter = set(claim["counterexamples"])
    require(len(support) == len(claim["support"]) >= 2 and counter <= support <= set(claim["reads"])
            and claim["support"] == exterior["sources"], "unbound family instances")
    p = exterior["family"]
    h, w = before.shape
    require(type(p["version"]) is int and p["version"] == 1 and p["size"] == [h, w]
            and all(type(v) is int for v in p["size"] + p["observed"])
            and p["observed"] == [len(support), len(counter)], "wrong family footprint")
    tags = p["tags"]
    anchors = [tuple(t) for t in p["anchors"]]
    require(len(anchors) == len(set(anchors)) == len(tags)
            and all(type(x) is int and type(y) is int and 0 <= x < w and 0 <= y < h for x, y in anchors)
            and all(type(v) is int and 0 <= v <= 255 for v in [*tags, p["interior"]])
            and all(n > 1 for n in Counter(tags).values()), "invalid family members")
    i, j = p["selected"], p["updated"]
    require(all(type(v) is int and 1 <= v <= len(anchors) for v in (i, j)), "invalid selector")
    body, hubs = p["points"], p["hubs"]
    for form in (body, hubs):
        require(form and len(set(map(tuple, form))) == len(form) and [0, 0] not in form
                and all(type(x) is int and type(y) is int and -w < x < w and -h < y < h
                        for x, y in form), "duplicate or invalid footprint")
    xs, ys = zip(*body, strict=True)
    x, y = command[1:]
    require(type(x) is type(y) is int and 0 <= x < w and 0 <= y < h, "click outside current image")
    hits = [k for k, (a, b) in enumerate(anchors, 1) if min(xs) <= x - a <= max(xs)
            and min(ys) <= y - b <= max(ys)]
    conditions = p["conditions"]
    require(len({(role, v) for role, v, _ in conditions}) == len(conditions)
            and all(role in ("point", "hub", "interior") and type(v) is int and 0 <= v <= 255
                    and source in support for role, v, source in conditions), "unknown contact condition")
    mode = exterior["mode"]
    expected = ("hold" if hits[0] == i else "switch") if hits else ("hold" if conditions else "move")
    require(mode == expected and j == (hits[0] if hits else i), "inconsistent selection or ungrounded hold")
    active = tags[i - 1]
    sites = {a for a, k in zip(anchors, tags, strict=True) if k == active}
    result = (sites - {anchors[i - 1]}) | {(x, y)} if mode == "move" else sites
    previous, after = tuple(p["previous"]), tuple(p["result"])
    require(all(type(v) is int for v in previous + after)
            and len(set(p["programs"])) == len(p["programs"]) > 0
            and all(centre(op, sites) == previous and centre(op, result) == after
                                  for op in p["programs"]), "aggregate or substitution differs")
    links = set()
    if mode == "move":
        for dx, dy in [*hubs, (0, 0)]:
            a, b = previous[0] + dx, previous[1] + dy
            u, v = after[0] + dx, after[1] + dy
            require(0 <= a < w and 0 <= b < h and 0 <= u < w and 0 <= v < h,
                    "member leaves the image")
            links.add((a, b, u, v, active if dx or dy else p["interior"]))
    require(len(p["links"]) == len(links) and all(type(v) is int for row in p["links"] for v in row)
            and set(map(tuple, p["links"])) == links,
            "incomplete generated relation")
    if mode == "hold":
        require(not claim["edits"], "hold contradicts a generated write")
