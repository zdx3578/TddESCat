"""Verify sparse-identity completions directly from the earlier dense observations."""
import numpy as np


def completion(proposal, frame, table, wanted, protected, samples, witnesses):
    from tests.bench.v22_purpose_audit import joint_inputs
    existing = proposal["plan"]["holds"]
    if proposal["safety"] != [False, False, True] or not existing or not wanted:
        return None
    members = set(map(tuple, proposal["effect"]["members"]))
    external = {(x, y, v) for x, y, v in existing if (x, y) not in members}
    if external != {tuple(w["guard"]) for w in witnesses}:
        return None
    held = [list(y) for y in sorted(set(map(tuple, [*existing, *protected])))]
    if any(frame[y, x] != v for x, y, v in held) or any(frame[y, x] == v for x, y, v in wanted):
        return None
    required = wanted+held
    if len({(x, y) for x, y, _ in required}) != len(required):
        return None
    joint = set(joint_inputs(table, wanted))
    if not joint:
        return None
    width = frame.shape[1]
    positions = [y*width+x for x, y, _ in required]
    outside = np.ones(frame.size, dtype=bool)
    for x, y in members:
        outside[y*width+x] = False
    starts = frame.ravel()
    observed = []
    endpoint = touched = 0
    for s in samples:
        if s.command != proposal["command"]:
            continue
        if s.prior.shape != starts.shape or not s.windows:
            return None
        if any(s.prior[i] != starts[i] for i in positions):
            continue
        if any(f[y*width+x] != v for f in s.windows for x, y, v in held):
            return None
        if any(s.windows[-1][y*width+x] != v for x, y, v in wanted):
            return None
        observed.append(s.event)
        changes = np.asarray(s.windows) != s.prior
        endpoint = max(endpoint, int(np.count_nonzero(outside & changes[-1])))
        touched = max(touched, int(np.count_nonzero(outside & changes.any(axis=0))))
    supports = sorted(joint.intersection(observed))
    if not supports:
        return None
    return dict(held=held, endpoint=endpoint, touched=touched, observed=sorted(observed), supports=supports)
