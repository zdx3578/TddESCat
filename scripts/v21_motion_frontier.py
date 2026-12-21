"""Prefer a new landing only within a tied, reversible, measured experiment."""


def motion_offer(p):
    return (p.get("source") == "intervention" and p["reason"] == "sample_action_alternative"
            and not p["control"] and p["action"]["id"] in range(1, 6))


def role_probe(history, screen, key, attempts):
    """Walk every position, refusing identity gaps and ambiguous moves."""
    current = screen.unique[key]
    positions = {current[:2]}
    transitions = {}
    shifts = {}
    for event, command, left, right in history:
        a, b = left.unique.get(key), right.unique.get(key)
        if not a or not b:
            return {}
        positions.update((a[:2], b[:2]))
        aid = command[0]
        if not 1 <= aid <= 5 or a == b:
            continue
        delta = (b[0]-a[0], b[1]-a[1])
        shifts.setdefault(aid, set()).add(delta)
        transitions.setdefault((a[:2], b[:2]), []).append((aid, event))
    out = {}
    x, y, w, h, _ = current
    for aid in sorted(attempts & shifts.keys()):
        if len(shifts[aid]) != 1:
            continue
        dx, dy = next(iter(shifts[aid]))
        target = (x+dx, y+dy)
        site = screen.cells((*target, w, h))
        if not site:
            continue
        contact = list(site.values())
        proof = None
        for event, cmd, left, right in history:
            if cmd[0] != aid:
                continue
            a, b = left.unique[key], right.unique[key]
            old = left.cells((a[0]+dx, a[1]+dy, w, h))
            if not old or list(old.values()) != contact:
                continue
            if a == b:
                proof = None
                break
            inverse = next((ref for other, ref in transitions.get((b[:2], a[:2]), ()) if other != aid), None)
            if inverse and not proof:
                proof = dict(box=current, shift=(dx, dy), target=target, example=event, inverse=inverse,
                             visited=target in positions)
        if proof:
            out[aid] = proof
    return out


def motion_probes(history, screen, offers):
    ids = {p["action"]["id"] for p in offers if motion_offer(p)}
    if len(ids) < 2 or len(history) < 2:
        return {}
    # A role must have moved under two different commands, otherwise it
    # cannot support both sides of any comparison.
    moved = {}
    for _, command, left, right in history:
        if command[0] in ids:
            for key in left.unique.keys() & right.unique.keys():
                if left.unique[key] != right.unique[key]:
                    moved.setdefault(key, set()).add(command[0])
    result = {}
    for key in sorted(screen.unique.keys() & moved.keys()):
        if len(moved[key]) < 2:
            continue
        probes = role_probe(history, screen, key, ids)
        if len({p["visited"] for p in probes.values()}) < 2:
            continue
        for aid, probe in probes.items():
            result.setdefault(aid, []).append(probe)
    return result


def frontier_choice(leaders, tied):
    """Pareto improvement on the same bound roles. Missing proof is unknown."""
    if len(tied) < 2 or any(not motion_offer(leaders[k]) for k in tied):
        return None
    prior = leaders[tied[0]]
    original = prior.get("motion_probe")
    if not original:
        return None
    known = {tuple(p["box"]): p["visited"] for p in original}
    if not any(known.values()):
        return None
    for key in tied[1:]:
        current = {tuple(p["box"]): p["visited"] for p in leaders[key].get("motion_probe", ())}
        if known.keys() != current.keys() or any(current[k] and not known[k] for k in known):
            continue
        gains = sorted(k for k in known if known[k] and not current[k])
        if gains:
            return key, dict(version=1, without=dict(action=prior["action"], question=prior["question"]),
                             improved=[list(k) for k in gains], changed_command=True, changed_question=True)
    return None
