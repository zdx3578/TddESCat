"""Independent dense replay of the diagnostic chain from sealed edits and every returned frame."""
from collections import Counter

import numpy as np

from scripts.v22_health import identity, require


def surfaces(before, ticket):
    """Replay signed replacements over a concrete board, without using the live set algebra."""
    generation = ticket["generation"]
    board = before.copy()

    def apply(edits, *, backwards=False):
        for x, y, a, b in edits:
            expected, target = (b, a) if backwards else (a, b)
            require(0 <= x < board.shape[1] and 0 <= y < board.shape[0] and
                    board[y, x] == expected and expected != target, "unreplayable layer")
            board[y, x] = target

    def net(edits):
        return (row[1:] for row in edits if row[0] == 0)

    apply(net(ticket["forecast"]["edits"]))
    final = board.copy()
    apply((ticket.get("transport") or {}).get("extra", ()), backwards=True)
    registered = board.copy()
    apply((ticket.get("registration") or {}).get("changes", ()), backwards=True)
    members = board.copy()
    apply((generation.get("operational") or {}).get("extra", ()), backwards=True)
    generated = board.copy()
    apply(net(generation["proposed"]), backwards=True)
    apply(net(generation["removed"]))
    return dict(local=board, generated=generated, members=members, registered=registered, final=final)


def point(mask):
    flat = np.flatnonzero(mask.T)
    if len(flat):
        return list(divmod(int(flat[0]), mask.shape[0]))


def masks(boards, after):
    errors = np.array([board != after for board in boards.values()])
    starts = errors.copy()
    starts[1:] &= ~errors[:-1]
    fixed = errors[:-1] & ~errors[1:]
    retained = starts & np.logical_and.accumulate(errors[::-1])[::-1]
    return errors, starts, fixed, retained


def multi_difference(before, boards, after, comparison):
    """First still-wrong layer per cell and number of distinct cells repaired at least once."""
    actual = int(np.count_nonzero(before != after))
    if actual < 2:
        return None
    _, _, fixed, retained = comparison
    totals, first = {}, {}
    repaired = int(fixed.any(axis=0).sum())
    if repaired:
        totals["corrected"] = repaired
    for stage, active in zip(boards, retained, strict=True):
        if not active.any():
            continue
        x, y = point(active)

        def target(board):
            return None if board[y, x] == before[y, x] else int(board[y, x])

        want, got = target(after), target(boards[stage])
        kind = "omitted" if got is None else "extra" if want is None else "wrong_value"
        totals[stage] = int(active.sum())
        first[stage] = dict(site=[x, y], kind=kind, expected=got, actual=want, final=target(boards["final"]))
    return dict(actual=actual, layers=totals, first=first, causal_authority=False)


def check_endpoints(scores, before, boards, after, detail, comparison):
    errors, starts, fixed, retained = comparison
    events, first, surviving = {}, {}, {}
    actual = before != after
    for idx, (name, board) in enumerate(boards.items()):
        wrong = errors[idx]
        changed = before != board
        omitted, spurious = (~changed & actual).sum(), (changed & ~actual).sum()
        values = (changed & actual & wrong).sum()
        require(all(scores[name+"_"+key] == expected for key, expected in
                    (("actual", actual.sum()), ("predicted", changed.sum()), ("omitted", omitted),
                     ("spurious", spurious), ("wrong_value", values), ("hits", (changed & ~wrong).sum()))),
                "independent layer totals "+name)
        entry = dict(open=int(wrong.sum()), introduced=int(starts[idx].sum()),
                     repaired=int(fixed[idx-1].sum()) if idx else 0)
        if wrong.any():
            x, y = point(wrong)
            kind = "omitted" if not changed[y, x] else "spurious" if not actual[y, x] else "wrong_value"
            entry["first"] = dict(x=x, y=y, before=int(before[y, x]), actual=int(after[y, x]),
                                  forecast=int(board[y, x]), kind=kind)
        events[name] = entry
        if retained[idx].any():
            first[name] = point(retained[idx])
            surviving[name] = int(retained[idx].sum())
        require(scores["surviving_"+name] == int(retained[idx].sum()) and
                (not idx or scores["defects_opened_"+name] == entry["introduced"] and
                 scores["defects_fixed_"+name] == entry["repaired"]), "incorrect layer attribution "+name)
    require(detail == dict(stages=events, surviving=surviving, first_by_origin=first)
            and events.keys() == boards.keys(), "incorrect origin or first failure")
    return dict(local_defects=errors[0].sum(), local_fixed=(errors[0] & ~retained[0]).sum(),
                final_defects=errors[-1].sum(), new_final_defects=retained[1:].sum(),
                upstream_failure=int(errors[:-1].any()), corrected_frame=int(errors[:-1].any() and not errors[-1].any()),
                clean_compositions=int(actual.any() and not errors.any()),
                tested_compositions=int(actual.any() or errors.any()))


def check_order(before, frames, ticket, report, expected):
    paths, issued = {}, {}
    previous = before
    for step, frame in enumerate(frames, 1):
        for y, x in np.argwhere(previous != frame):
            paths.setdefault((int(x), int(y)), {})[step] = int(previous[y, x]), int(frame[y, x])
        previous = frame
    returns = {pos for pos in paths if before[pos[::-1]] == previous[pos[::-1]]}
    expected.update(restored=len(returns), participating=len(paths), phase_edits=sum(map(len, paths.values())))
    windows = ticket["generation"]["ordered"]["windows"]
    if not windows:
        require(report == dict(status="unknown", reason="no_ordered_forecast"), "unobserved order")
        return
    for step, window in enumerate(windows, 1):
        for x, y, a, b in window:
            row = issued.setdefault((x, y), {})
            require(step not in row and a != b, "duplicate phase coordinate")
            row[step] = a, b
    differences, right = [], 0
    for pos in issued.keys() | paths.keys():
        a, b = paths.get(pos, {}), issued.get(pos, {})
        for step in a.keys() | b.keys():
            if a.get(step) == b.get(step):
                right += 1
            else:
                differences.append((step, *pos))
    mismatch = min(differences, default=None)
    same_length = len(frames) == len(windows)
    exact = not mismatch and same_length
    marks = ([mismatch[0]] if mismatch else []) + ([] if same_length else [min(len(frames), len(windows))+1])
    pred = sum(map(len, windows))
    require(report == dict(status="passed" if exact else "failed", first_phase=min(marks, default=None),
                           first_site=list(mismatch[1:]) if mismatch else None,
                           observed_only=expected["phase_edits"]-right, forecast_only=pred-right),
            "different ordered changes")
    assessed = bool(paths or issued or not exact)
    expected.update(phase_writes=pred, phase_truth=expected["phase_edits"], phase_right=right,
                    touch_writes=len(issued), touch_truth=len(paths), touch_right=len(issued.keys() & paths.keys()),
                    return_truth=len(returns), return_right=sum(same_length and issued.get(s) == paths[s] for s in returns),
                    trace_frame_trials=int(assessed), trace_frame_hits=int(assessed and exact and not expected["final_defects"]))


def check_members(ticket, final, after, detail, expected):
    groups, members = {}, set()
    for claim in (ticket.get("operational") or {}).get("claims", ()):
        if claim["kind"] != "operational":
            continue
        group = frozenset(map(tuple, claim["targets"]))
        groups.setdefault(group, []).append(claim["supplier"])
        members |= group
    first = None
    for group, suppliers in groups.items():
        mixed = any(a == b for _, _, a, b in group) and any(a != b for _, _, a, b in group)
        misses = {m for m in group if after[m[1], m[0]] != m[3]}
        dropped = {m for m in group if final[m[1], m[0]] != m[3]}
        expected["bound_sets"] += 1
        expected["bound_intact"] += int(not misses)
        expected["bound_composed"] += int(not dropped)
        expected["bound_mixed"] += int(mixed)
        expected["bound_mixed_right"] += int(mixed and not misses)
        if first is None and (misses or dropped):
            x, y, old, wanted = min(misses | dropped)
            first = dict(suppliers=suppliers, x=x, y=y, before=old, promise=wanted, actual=int(after[y, x]),
                         forecast=int(final[y, x]))
    for key, same in (("hold", True), ("change", False)):
        targets = [(x, y, b) for x, y, a, b in members if (a == b) is same]
        expected["bound_"+key] = len(targets)
        expected["bound_"+key+"_right"] = sum(int(after[y, x] == b) for x, y, b in targets)
    result = dict(status="no_signed_group")
    if groups:
        result = dict(status="failed" if first else "passed", sets=len(groups), obligations=len(members), first=first)
        expected["bound_steps"] = 1
        if detail["order"]["status"] != "unknown":
            expected["bound_order_known"] = 1
            expected["bound_order_right"] = int(not first and detail["order"]["status"] == "passed")
    require(detail["objects"] == result, "contradictory group obligation")


def check_contacts(domain, command, before, after, detail, expected):
    """Settle issued contact predictions from the pre-rank domain and raw pixels.

    The receipt audit authenticates the training witnesses in checked_contacts.
    Here the signed offer order determines which queries must exist, including
    rejected offers. Only the actual command supplies an outcome.
    """
    joint = domain.get("joint") or {}
    if joint.get("version") != 2:
        require("contact" not in detail and "contacts" not in joint and
                not domain.get("counts", {}).get("contact_uses"), "unbacked contact readings")
        return
    offers = {i: row for i, row in enumerate(domain["offers"], 1)}
    offers.update({-i: row for i, row in enumerate(joint["rejected"], 1)})
    programs = {i: row for i, row in enumerate(domain["programs"], 1)}
    programs.update({-i: row for i, row in enumerate(joint["programs"], 1)})
    indices = joint["order"]
    require(len(indices) == len(offers) and all(type(i) is int for i in indices)
            and set(indices) == offers.keys(), "wrong contact domain")
    queries = [(slot, k, offers[k]) for slot, k in enumerate(indices, 1) if offers[k]["command"][0] == 6]
    count = domain["counts"]["contact_uses"]
    require(type(count) is int and count == len(queries) == len(joint["contacts"]), "missing contact query")
    expected["contact_queries"] = count
    pending, answers = Counter(), {}
    for (slot, k, offer), row in zip(queries, joint["contacts"], strict=True):
        _, u, v = offer["command"]
        answer = row["status"]
        require(0 <= v < before.shape[0] and 0 <= u < before.shape[1]
                and type(row["slot"]) is type(row["color"]) is int and slot == row["slot"]
                and row["color"] == before[v, u] and (k < 0 or answer != "hold"), "wrong contact scope")
        if answer not in ("change", "hold"):
            require(answer in ("unknown", "split", "split_unknown"), "invalid contact response")
            pending[answer] += 1
            continue
        expected["contact_answers"] += 1
        if offer["command"] != command:
            pending["other_command/"+answer] += 1
            continue
        p = offer["program"]
        require(type(p) is int and p in programs, "missing contact program")
        program = programs[p]
        anchor = (program["version"], tuple(offer["origin"]))
        prior = answers.setdefault(anchor, (row, program["pattern"]))
        require(prior[0]["status"] == answer and prior[1] == program["pattern"], "inconsistent contact alias")

    first = None
    for (version, (x, y)), (row, pattern) in answers.items():
        pixels = [(x+dx, y+dy, old) for dx, dy, old in pattern]
        require(pixels and all(0 <= u < before.shape[1] and 0 <= v < before.shape[0] and before[v, u] == old
                               for u, v, old in pixels), "stale contact member")
        held = all(after[v, u] == before[v, u] for u, v, _ in pixels)
        promised = row["status"] == "hold"
        expected["contact_hold"] += int(promised)
        expected["contact_hold_correct"] += int(promised and held)
        expected["contact_correct"] += int(promised == held)
        if promised != held and first is None:
            first = dict(slot=row["slot"], program=version, origin=[x, y], color=row["color"],
                         answer=row["status"], witness=row["witness"], actual="hold" if held else "change")
    expected["contact_tested"] = len(answers)
    summary = dict(queries=count, compared=len(answers), pending=dict(pending), first=first)
    require(identity(detail.get("contact")) == identity(summary), "contradictory contact outcome")


def verify_foundation(prior, data, ticket, scores, detail, *, domain=None):
    before = np.asarray(prior["frame"][-1])
    frames = [np.asarray(frame) for frame in data["frame"]]
    boards = surfaces(before, ticket)
    comparison = masks(boards, frames[-1])
    expected = Counter(check_endpoints(scores, before, boards, frames[-1], detail["endpoint"], comparison))
    check_order(before, frames, ticket, detail["order"], expected)
    check_members(ticket, boards["final"], frames[-1], detail, expected)
    check_contacts(domain or {}, ticket["forecast"].get("command"), before, frames[-1], detail, expected)
    from scripts.v22_foundation import READINGS
    for field in set(expected) | {field for pair in READINGS.values() for field in pair}:
        value = scores.get(field, 0)
        require((not field.startswith("contact_") or type(value) is int) and value == expected[field],
                "independent foundation count "+field)
    return multi_difference(before, boards, frames[-1], comparison)
