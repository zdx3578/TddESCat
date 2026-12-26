"""Rebuild the visible and mandatory parts of a V22 scalar competition."""
from tests.bench.v14_numeric_process import shape
from scripts.v22_operational import action, require


def visible_centers(groups):
    from scripts.v14_public_validation import bound_enclosure_targets

    enclosed = set(bound_enclosure_targets(groups))
    offsets = {cells: shape(0, cells) for _, cells in groups}
    hinted = {offsets[c] for c in enclosed}
    order = {}
    for _, cells in groups:
        xs, ys = zip(*cells)
        left, top = min(xs), min(ys)
        cx, cy = left+max(xs), top+max(ys)
        probe = min(cells, key=lambda p: ((2*p[0]-cx)**2+(2*p[1]-cy)**2, *p))
        order[probe] = (cells in enclosed, offsets[cells] not in hinted, len(cells), left, top)
    return order


def verified_ranking(decision, report, groups, menu, repeat):
    """Only the caller that verified the history, roles and capacity may supply this report."""
    require(report is decision.get("operational_domain") and report["version"] == 1
            and report["stamp"]["before"] == decision["before_ref"], "Unverified operational shortlist")
    domain = report["domain"]
    order = visible_centers(groups)
    points = [tuple(p) for p in domain["visible"]]
    require(set(points) == order.keys() and len(points) == len(order)
            and [order[p] for p in points] == sorted(order.values()), "Changed component ranking")
    protected = [tuple(p) for p in domain["protected"]]
    programs = {action(c["action"])[1:] for c in decision["task_arbitration"]["candidates"]
                if c["source"] == "program" and c["action"]["id"] == 6}
    if repeat is not None:
        require(protected and protected[0] == repeat[1:], "Repeat lost its compulsory position")
        programs.add(repeat[1:])
    require(len(set(protected)) == len(protected) and set(protected) == programs,
            "Missing or unbound program command")
    introduced = [tuple(row["command"][1:]) for row in report["offers"] + report["probes"] if row["command"][0] == 6]
    chosen = dict.fromkeys(protected)
    for p in (*introduced, *points):
        if len(chosen) >= report["capacity"]:
            break
        chosen[p] = None
    expected = menu | {(6, *p) for p in chosen}
    frozen = {action(row["action"]) for row in decision["candidates"]}
    late = set(map(tuple, report["supplements"]))
    require(expected == frozen - late and not (expected & late), "Scalar competition or late commands changed")
    return expected, len(chosen)
