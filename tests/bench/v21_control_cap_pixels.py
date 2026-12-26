"""Recover empirical correspondences and exterior changes from public pixels only."""

from collections import Counter, defaultdict
from itertools import accumulate
from math import factorial, floor, prod

from tests.bench.v21_unseen_protocol import require


def locations(group, event):
    h, w = event.height, event.width
    require(group and all(0 <= x < w and 0 <= y < h for x, y in group), "out-of-bounds member")
    return [x+y*w for x, y in group]


def shape(group):
    x, y = group[0]
    return tuple((a-x, b-y) for a, b in group)


def component(event, start):
    w, h, data = event.width, event.height, event.image
    value = data[start[0]+w*start[1]]
    queue = [tuple(start)]
    seen = set(queue)
    for x, y in queue:
        for u, v in ((x+1, y), (x-1, y), (x, y-1), (x, y+1)):
            if 0 <= u < w and 0 <= v < h and (u, v) not in seen and data[u+w*v] == value:
                queue.append((u, v))
                seen.add((u, v))
    return sorted(map(list, queue))


def uniform(groups, event):
    colours = []
    values = event.image
    for cells in groups:
        x = values[cells[0]]
        require(all(values[i] == x for i in cells), "non-uniform member")
        colours.append(x)
    return colours


def delta(before, after):
    require(len(before.image) == len(after.image), "epoch extent changed")
    return {i for i, (x, y) in enumerate(zip(before.image, after.image, strict=True)) if x != y}


def labels(columns):
    seen = {}
    return [[seen.setdefault(v, len(seen)+1) for v in side] for side in columns]


def support(aliases, button, archive, epoch, current, changes):
    require(aliases == sorted(settuple(aliases)), "repeated or unsorted aliases")
    found = []
    endpoint = archive[current][1]
    if button:
        require(component(endpoint, button[0]) == button, "split trigger")
        points = set(locations(button, endpoint))
        require(all(points.isdisjoint(changes[i]) for i in range(epoch, current+1)), "trigger moved")
        xs, ys = map(set, zip(*button, strict=True))
    else:
        require(len(aliases) == 1, "unjustified alias")
    for i in range(epoch, current+1):
        event = archive[i][0]
        cmd = event["command"]
        if (cmd[0] == 6 and cmd[1] in xs and cmd[2] in ys) if button else cmd == aliases[0]:
            require(bool(changes[i]), "pooled command has a negative")
            if button:
                w = endpoint.width
                pos = cmd[1]+cmd[2]*w
                require(all(pos not in changes[j] for j in range(epoch, current+1)),
                        "active coordinate used as control")
            found.append(i)
    require(len(found) >= 2 and aliases == sorted(settuple(archive[i][0]["command"] for i in found)),
            "unobserved alias")
    return found


def settuple(rows):
    return [list(item) for item in {tuple(row) for row in rows}]


def squares(g, h):
    return sum((x-y)**2 for x, y in zip(g[0], h[0], strict=True))


def preference(groups, signatures, raw, price):
    """Difference costs to the selected matching. A tie gives a zero cycle.

    A strictly positive weight for every nonempty alternating cycle is
    necessary and sufficient for unique minimum total squared translation.
    """
    ids = [i-1 for i in raw]
    require(sorted(ids) == list(range(len(groups))), "non-permutation of measured members")
    chosen = [groups[i] for i in ids]
    costs = [squares(g, h) for g, h in zip(groups, chosen, strict=True)]
    require(sum(costs) == price, "wrong displacement cost")
    blocks = defaultdict(list)
    for i, key in enumerate(signatures[0]):
        require(signatures[1][ids[i]] == key, "chosen matching changes a past reading")
        blocks[key].append(i)
    for items in blocks.values():
        if len(items) < 2:
            continue
        distances = {(i, j): squares(groups[i], chosen[j])-costs[i] if i != j else float("inf")
                     for i in items for j in items}
        for k in items:
            for i in items:
                for j in items:
                    distances[i, j] = min(distances[i, j], distances[i, k]+distances[k, j])
        require(all(distances[i, i] > 0 for i in items), "nonunique or nonminimal displacement")
    return prod(factorial(len(v)) for v in blocks.values())


def extension(op, groups, archive, current):
    """Any inserted sites must subdivide an observed edge by a repeated increment."""
    n, m = len(op["raw"]), len(groups)
    ids = op["bindings"]
    expected = [ids.index(op["move"][i-1]) for i in ids]
    require(sorted(expected) == list(range(m)), "foreign destination")
    centres = [g[0] for g in groups]
    offsets = [(centres[dest-1][0]-centres[i][0], centres[dest-1][1]-centres[i][1])
               for i, dest in enumerate(op["raw"])]
    observed = Counter(offsets)
    reached = set(range(n))
    for i, dest in enumerate(op["raw"]):
        j = expected[i]
        if j >= n:
            d = tuple(b-a for a, b in zip(centres[i], centres[j], strict=True))
            require(op["button"] and observed[d] > 1 and d != (0, 0), "unsupported subdivision")
            dx, dy = d
            while j >= n:
                require(j not in reached, "inserted cycle")
                reached.add(j)
                for t in [current, *(k-1 for k in op["sources"])]:
                    require(component(archive[t][1], centres[j]) == groups[j], "unreadable inserted site")
                x, y = centres[j]
                j = expected[j]
                require([x+dx, y+dy] == centres[j], "irregular subdivision")
        require(j == dest-1, "changed measured edge")
    require(len(reached) == m, "unjustified inserted sites")


def check_operator(op, cells, colours, archive, current, epoch, changes):
    event = archive[current][1]
    groups = [locations(g, event) for g in cells]
    n = len(cells)
    move = op["move"]
    ids = op["bindings"]
    require(sorted(move) == list(range(1, n+1)) and len(ids) == len(set(ids)) and
            1 <= min(ids) <= max(ids) <= n, "invalid slot map")
    require(all(t == i or i in ids for i, t in enumerate(move, 1)), "out-of-scope movement")
    require(all(shape(cells[i]) == shape(cells[j-1]) for i, j in enumerate(move)), "changed footprint")
    require(op["command"][0] in event.menu and 0 < op["command"][0] < 7 and
            op["command"] == op["aliases"][0], "inadmissible action")
    times = support(op["aliases"], op["button"], archive, epoch, current, changes)
    require(op["sources"] == times and op["windows"] ==
            [len(archive[i][1].pixels)//len(event.image) for i in times], "missing support")
    if op["button"]:
        require(set(locations(op["button"], event)).isdisjoint(i for g in groups for i in g),
                "control inside predicted region")
    for t in times:
        for index in (t-1, t):
            if index not in colours:
                colours[index] = uniform(groups, archive[index][1])
        prior, actual = colours[t-1], colours[t]
        require(prior != actual and prior == [actual[j-1] for j in move], "failed full member replay")
    a, b = labels([[tuple(colours[t+d][i-1] for t in times) for i in ids] for d in (-1, 0)])
    active = [cells[i-1] for i in ids]
    raw = op["raw"]
    r = len(raw)
    require(1 < r <= len(ids), "empty historical operator")
    alternatives = preference(active[:r], (a[:r], b[:r]), raw, op["cost"])
    require(op["raw_alternatives"] == str(alternatives)
            and op["preference"] == ("unique" if alternatives == 1 else "minimum"), "unjustified preference")
    extension(op, active, archive, current)
    def by(side, key):
        return [i for i, v in zip(ids, side, strict=True) if v == key]
    expected = [dict(sources=by(a, key), targets=by(b, key)) for key in dict.fromkeys(a)]
    require(op["blocks"] == expected and Counter(a) == Counter(b), "wrong history classes")
    count = prod(factorial(n) for n in Counter(a).values())
    require(str(count) == op["alternatives"], "wrong historical multiplicity")
    return dict(left=a, right=b, move=[1+ids.index(move[i-1]) for i in ids])


def check_goal(query, cells, colours, image, changes, epoch, index):
    colour = query["color"]
    positions = [i for i, value in enumerate(colours, 1) if value == colour]
    targets = query["targets"]
    require(positions == query["start"] and len(positions) == len(targets) and
            targets == sorted(set(targets)) and targets == [r["site"] for r in query["refs"]],
            "wrong question coverage")
    require(query["overlap"] == len(set(targets).intersection(positions)) and
            query["rare"] == (len(positions) == min(Counter(colours).values())), "wrong rarity or overlap")
    labels_used = query["relations"]
    require(labels_used and labels_used[0] == query["relation"], "missing query source")
    moving = {v for g in cells for v in locations(g, image)}
    for ref in query["refs"]:
        site = cells[ref["site"]-1]
        pixels = ref["pixels"]
        address = locations(pixels, image)
        pig = ref.get("color", colour)
        require(all(image.image[p] == pig for p in address) and moving.isdisjoint(address)
                and all(changes[t].isdisjoint(address) for t in range(epoch, index+1)), "unstable reference")
        axes = [sum(p[k] for p in site)*len(pixels) == sum(p[k] for p in pixels)*len(site) for k in range(2)]
        touch = any(abs(x-u)+abs(y-v) == 1 for x, y in site for u, v in pixels)
        for relation in labels_used:
            if relation in ("shape_alignment", "shape_contact"):
                # Components with the same marker can be grouped at one target.
                remaining = set(map(tuple, pixels))
                while remaining:
                    member = component(image, min(remaining))
                    require(set(map(tuple, member)) <= remaining and shape(member) == shape(site),
                            "invalid shape reference")
                    remaining.difference_update(map(tuple, member))
                    x, y = member[0]
                    distances = []
                    for k, group in enumerate(cells, 1):
                        a, b = group[0]
                        if shape(group) == shape(member) and (x == a or y == b):
                            distances.append((abs(x-a)+abs(y-b), k))
                    require(distances and min(distances)[1] == ref["site"] and
                            sum(d == min(distances)[0] for d, _ in distances) == 1, "ambiguous alignment")
                require(touch == (relation == "shape_contact"), "wrong contact")
            else:
                modes = {"same_color": colour == pig, "center": all(axes), "aligned": any(axes),
                         "contact": touch, "same_shape": shape(site) == shape(pixels)}
                require(modes[relation], "unwitnessed relation")


def exterior(cells, archive, changes, epoch, index):
    image = archive[index][1]
    support = {v for group in cells for v in locations(group, image)}
    times = [i for i in range(epoch, index+1) if changes[i]]
    unknown = dict(mode="unknown", indices=times)
    if any(changes[t].isdisjoint(support) for t in times):
        return unknown
    groups = []
    for i in times:
        points = changes[i].difference(support)
        groups.append(sorted((p % image.width, p//image.width, archive[i-1][1].image[p], archive[i][1].image[p])
                             for p in points))
    actual = [row for group in groups for row in group]
    if not actual:
        return dict(mode="hold", indices=times)
    start = actual[0]
    if any(row[2:] != start[2:] for row in actual) or len(actual) < 2:
        return unknown
    for axis in (0, 1):
        if not all(row[1-axis] == start[1-axis] for row in actual):
            continue
        for direction in (1, -1):
            values = [p[axis] for group in groups for p in group[::direction]]
            if all(b-a == direction for a, b in zip(values, values[1:])):
                return dict(mode="advance", indices=times, axis=axis+1, direction=direction, fixed=start[1-axis],
                            prior=start[2], value=start[3], next=values[-1]+direction, counts=list(map(len, groups)))
    return unknown


def one_increment(counts):
    """A constant speed must explain all prefix sums at a common sub-unit offset."""
    sums = list(accumulate(counts, initial=0))
    least, highest = 0., float("inf")
    for a, x in enumerate(sums):
        for b in range(a+1, len(sums)):
            size = sums[b]-x
            least = max(least, (size-1)/(b-a))
            highest = min(highest, (size+1)/(b-a))
    if highest <= least:
        return None
    slope = (least+highest)/2
    errors = [y-slope*t for t, y in enumerate(sums)]
    shift = (max(errors)+min(errors)+1)/2
    return floor(slope*len(sums)+shift)-sums[-1]


def next_side(image, frame, times, cursor, region, residual):
    if residual["mode"] != "advance":
        return residual["mode"], cursor
    n = one_increment(times)
    if n is None:
        return "unknown", cursor
    order = []
    for k in range(n):
        point = cursor+k*residual["direction"]
        x, y = (point, residual["fixed"]) if residual["axis"] == 1 else (residual["fixed"], point)
        i = x+frame.width*y
        if (not 0 <= x < frame.width or not 0 <= y < frame.height or
                i in region or image[i] != residual["prior"]):
            return "unknown", cursor
        order.append(i)
    for i in order:
        image[i] = residual["value"]
    times.append(n)
    return ("advance" if n else "hold"), cursor+residual["direction"]*n


def check_model(view, archive, epoch, index, changes):
    cells = view["members"]
    image = archive[index][1]
    require(cells == sorted(cells) and all(sorted(settuple(g)) == g for g in cells), "noncanonical binding")
    groups = [locations(g, image) for g in cells]
    require(sum(map(len, groups)) == len({i for g in groups for i in g}), "overlapping slots")
    readings = {index: uniform(groups, image)}
    checks = [check_operator(op, cells, readings, archive, index, epoch, changes) for op in view["operations"]]
    for q in view["goals"]:
        if q["reason"] == "ready":
            check_goal(q, cells, readings[index], image, changes, epoch, index)
    require(exterior(cells, archive, changes, epoch, index) == view["residual"], "exterior model changed")
    return checks


def forecast(model, event, branch):
    """Compose by transporting the previous predicted image, independent of source lookup."""
    from hashlib import sha256

    cells = [locations(g, event) for g in model["members"]]
    region = {i for g in cells for i in g}
    origins = list(range(1, len(cells)+1))
    initial = uniform(cells, event)
    vectors = [initial]
    image = bytearray(event.image)
    residual = model["residual"]
    cursor = residual.get("next")
    ticks = list(residual.get("counts", []))
    known = True
    for key, claim in zip(branch["keys"], branch["forecasts"], strict=True):
        op = model["operations"][key-1]
        prior = image[:]
        source = origins[:]
        for i, target in enumerate(op["move"]):
            origins[target-1] = source[i]
            for x, y in zip(cells[i], cells[target-1], strict=True):
                image[y] = prior[x]
        side = "unknown"
        if known:
            side, cursor = next_side(image, event, ticks, cursor, region, residual)
            known = side != "unknown"
        words = [image[g[0]] for g in cells]
        edits = sorted([p % event.width, p//event.width, a, b]
                       for p, (a, b) in enumerate(zip(prior, image, strict=True)) if a != b)
        require(claim == dict(command=op["command"], source=origins, side=side, values=words,
                              writes=edits, image=sha256(image).hexdigest()), "bad concrete forecast")
        vectors.append(words)
    return vectors
