"""Replay translated role hypotheses strictly from prior measured alternatives."""

from tests.bench.v14_computation_process import digest


def relative(shape):
    x, y, _ = shape[0]
    return [(a-x, b-y, c) for a, b, c in shape]


def offset(spec, number):
    if not number:
        return None
    origin = spec["attribute"]["origins"][0]
    dest = spec["attribute"]["targets"][number-1]
    if relative(origin) != relative(dest):
        raise ValueError("Foreign role shape")
    return dest[0][0] - origin[0][0], dest[0][1] - origin[0][1]


def projection(facts, scopes, proposal):
    template = proposal["spec"]["attribute"]["origins"][0]
    proofs = []
    events, groups = set(), set()
    for scope in scopes:
        if scope == proposal["scope"]:
            continue
        table = facts[scope]
        for r in table.values():
            if ("role_sources" not in r or r["action"] != proposal["action"]
                    or r["readings"] != proposal["current"]):
                continue
            shape = r["spec"]["attribute"]["origins"][0]
            if template == shape or relative(shape) != relative(template):
                continue
            parents = [table[k] for k in r["role_sources"]]
            if not parents or any(f["sequence"] >= r["sequence"] for f in parents):
                raise ValueError("Broken role measurement")
            outside = r["group"] is not None and all(f["group"] and f["group"] != r["group"] for f in parents)
            events.update(p["event"] for p in [r, *parents])
            groups.update(p["group"] for p in [r, *parents] if p["group"])
            proofs.append(dict(id=r["id"], parents=r["role_sources"], outside=outside,
                               offset=offset(r["spec"], r["answer"])))
    if not proofs:
        return None
    shifts = {p["offset"] for p in proofs}
    delta = shifts.pop() if len(shifts) == 1 else None
    spec = proposal["spec"]
    options = [i+1 for i, _ in enumerate(spec["attribute"]["targets"]) if delta == offset(spec, i+1)]
    status = ("conflict" if delta is None else "dependent" if not any(p["outside"] for p in proofs)
              else "unbound" if len(options) != 1 else "forecast")
    for p in proofs:
        if p["offset"] is not None:
            p["offset"] = list(p["offset"])
    return dict(proofs=sorted(proofs, key=lambda p: p["id"]), offset=list(delta) if delta is not None else None,
                status=status, expected=options[0] if status == "forecast" else None,
                events=sorted(events), groups=sorted(groups))


def evaluate(plan, answer, group, outside):
    target = plan["expected"]
    status = ("abstained" if target is None else "unknown" if answer is None
              else "supported" if target == answer else "refuted")
    return dict(source=digest(plan), expected=target, status=status,
                independent=(status in ("supported", "refuted") and outside and group is not None
                             and group not in plan["groups"]))
