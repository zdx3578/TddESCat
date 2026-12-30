"""Independently test whether an unresolved relation is a known map's domain."""
from scripts.v22_operational import require


def extend(prefix, fits, pairs, incident, active, left, shift, endpoint):
    parents = {(p["value"], p["prior"]): p for p in fits if p["status"] == "defined"
               and p["context"]["state"] == "consistent" and "timing" not in p["context"]}
    width, size = prefix.width, len(prefix.current)
    for f in fits:
        a, b = key = (f["prior"], f["value"])
        if key not in pairs or key not in parents or f["status"] not in (
                "missing", "ambiguous", "conflict", "conditional_ambiguity"):
            continue
        parent = parents[key]
        left[0] -= len(pairs[key]) + 1
        if left[0] < 0:
            return False
        if {i+1 for i, _ in pairs[key]} != set(parent["context"]["hits"]):
            continue
        u, v = parent["offset"]
        mapped = {(i, shift(k, u, v, width, size)) for i, k in pairs[key]}
        if len(mapped) != len(pairs[key]) or mapped != set(incident[b, a]):
            f["inverse"] = dict(reason="unequal_images", forward=[u, v])
            continue
        forward = parent["targets"]
        left[0] -= len(forward)
        if left[0] < 0:
            return False
        targets = [shift(k, -u, -v, width, size) for k in forward]
        require(all(k in active and prefix.current[k-1] == a for k in targets), "changed inverse inputs")
        if endpoint is not None:
            left[0] -= len(endpoint) + len(targets)
            if left[0] < 0:
                return False
            given = {k for k, value in endpoint.items() if prefix.current[k-1] == b and value == a}
            if set(forward) != given or any(endpoint.get(k, a) not in key for k in targets):
                f["inverse"] = dict(reason="incompatible_endpoint", forward=[u, v])
                continue
        context = dict(state="reciprocal", parent=f["status"], forward=forward,
                       guard=endpoint is not None, misses=[], missing=[])
        f.update(targets=targets, context=context, offset=[-u, -v], status="defined")
    return True


def invoke(prefix, solution, fit, old, left, shift):
    left[0] -= len(solution["active"])
    if left[0] < 0:
        return None
    u, v = old["offset"]
    inputs = [j for k in sorted(solution["active"]) if prefix.current[k-1] == fit["prior"] and
              (j := shift(k, -u, -v, prefix.width, len(prefix.current))) and prefix.current[j-1] == old["value"]]
    require(inputs == fit["context"]["forward"], "inverse lost its domain")
    return inputs
