"""Rebuild a same-command inverse candidate without reading its future result."""
import numpy as np

from scripts.v21_common_actions import require


def check_exchange(claim, sweeps, frame, command, history):
    require(command[0] == 6 and claim["support"] and not claim["held"] and claim.get("motion") is None,
            "unbound exchange")
    if claim["status"] == "counterexample":
        require(claim["counterexamples"] and not claim["edits"], "exchange refusal emitted writes")
        return
    writes = claim["edits"]
    change = {(a, b) for _, _, _, a, b in writes}
    require(len(change) == 1 and len(writes) > 1, "exchange must have one entire colour substitution")
    new, old = next(iter(change))
    points = {(x, y) for _, x, y, _, _ in writes}
    require(old != new and len(points) == len(writes) and all(e[0] == 0 for e in writes),
            "duplicate, phased or unchanged exchange member")
    pending = {next(iter(points))}
    reached, halo = set(), set()
    while pending:
        x, y = pending.pop()
        reached.add((x, y))
        for p in ((x-1, y), (x+1, y), (x, y-1), (x, y+1)):
            if p not in points:
                halo.add(p)
            elif p not in reached:
                pending.add(p)
    h, w = frame.shape
    require(reached == points and all(0 <= x < w and 0 <= y < h for x, y in halo)
            and tuple(command[1:]) in points | halo, "exchange is clipped, disconnected or not touched")
    ground = {int(frame[y, x]) for x, y in halo}
    require(len(ground) == 1 and not ground & {old, new}, "mixed exterior on an exchange")
    border = next(iter(ground))

    def matches(view, value):
        return (view.shape == frame.shape and all(view[y, x] == value for x, y in points)
                and all(view[y, x] == border for x, y in halo))

    clock = {(x+i*dx, y+i*dy) for sweep in sweeps for x, y, dx, dy, n, _, _ in [sweep["axis"]] for i in range(n)}
    require(matches(frame, new) and not points & clock, "exchange lost its displayed support")
    if history is None:
        return
    reads = claim["reads"]
    selected = set(reads)
    require(reads == [ref for ref in history if ref in selected], "unknown or reordered exchange source")
    clicked = [ref for ref in reads if tuple(history[ref][0]) == tuple(command)]
    source = claim["support"][0]
    require(clicked and clicked[-1] == source, "exchange did not use last matching click")
    _, prior, observed = history[source]
    require(matches(prior, old) and matches(observed, new), "unobserved preimage")
    ys, xs = np.nonzero(prior != observed)
    require(set(zip(xs, ys)) - clock == points, "exchange omitted another change")
    tail = list(history)[list(history).index(source)+1:]
    require(tail == reads[reads.index(source)+1:], "skipped intermediate exchange receipt")
    for ref in tail:
        prior, observed = history[ref][1:]
        require(matches(prior, new) and matches(observed, new), "exchange member interrupted before binding")
    support = [source]
    for ref in clicked:
        _, a, b = history[ref]
        if matches(a, new):
            require(matches(b, old), "contradicted exchange")
            support.append(ref)
    require(support == claim["support"], "incomplete exchange history")
