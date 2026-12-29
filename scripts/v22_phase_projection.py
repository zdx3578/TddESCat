"""Check a second read of already issued intermediate member obligations.

Only complete historical observations compete. Missing phases form their own
class. A new ticket cannot extend the earlier reader or grant control.
"""

from collections import Counter
from hashlib import sha256

import numpy as np

from scripts.v22_operational import digest, require

RULE = "project_declared_full_members_at_announced_phase_else_original/v1"
MODES = ("raw", "candidate", "joint")


def member_row(prefix, old, retired):
    phase, members = old["phase"], old["members"]
    sites = [y*prefix.width+x for x, y in members]
    values = [tuple(int(s.windows[phase-1][i]) for i in sites) if phase <= len(s.windows) else None
              for s in prefix.samples]
    status, path, active, _, _ = prefix.query(values)
    value = None
    if status == "known":
        require(active and len({values[i] for i in active}) == 1, "partial phase projection")
        if values[active[0]] is None:
            status = "no_frame"
        else:
            value = list(values[active[0]])
    program = digest([RULE, prefix.command, phase, members, old["prior"], path, status, value])
    if old["id"] in retired or program in retired:
        status = "withdrawn" if old["id"] in retired else "retired"
        value = None
    return dict(program=program, status=status, path=path, active=[i+1 for i in active], value=value)


def projection(prefix, issue, retired=()):
    if not issue["phases"]:
        return None
    retired = set(retired)
    require(retired.isdisjoint(issue["reads"]), "withdrawn phase projection history")
    indices = {s.event: i+1 for i, s in enumerate(prefix.samples)}
    rows, shared = [], {}
    for old in issue["phases"]:
        row = member_row(prefix, old, retired)
        rows.append(row)
        support = set(row["active"]) if row["value"] is not None else {indices[e] for e in old["sources"]}
        if row["status"] == "withdrawn":
            support.clear()
        points = tuple(map(tuple, old["members"]))
        shared[points] = shared.get(points, support) & support
    for old, row in zip(issue["phases"], rows, strict=True):
        row["joint"] = min(shared[tuple(map(tuple, old["members"]))], default=0)
    ticket = dict(version=1, control=False, rows=rows)
    identity = digest([issue["before"], issue["command"], issue["reads"], issue["phases"], ticket])
    ticket["id"] = "generated-read/projection/" + identity
    require(ticket["id"] not in retired, "withdrawn phase projection")
    return ticket


def audit_projection(prefix, issue, retired, *, strict):
    require(type(strict) is bool, "invalid phase projection contract")
    if not strict:
        require("phase_projection" not in issue, "phase projection attributed to older producer")
        return None
    # verify_rows has already reconstructed the frozen obligations in the
    # normal path. A standalone verifier has to do that work independently.
    if getattr(prefix, "phase_obligations", None) != (tuple(prefix.command), digest(issue["phases"])):
        require(digest(list(prefix.phases())) == digest(issue["phases"]), "changed phase obligations")
    if not issue["phases"]:
        require("phase_projection" not in issue, "extra phase projection")
        return None
    for i, source in enumerate(prefix.samples):
        following = prefix.samples[i+1] if i+1 < len(prefix.samples) else None
        target = prefix.current if following is None else following.prior
        require(source.windows and np.array_equal(source.windows[-1], target)
                and (following is None or following.before == source.event), "disconnected phase history")
    frame = prefix.current.reshape(-1, prefix.width)
    require(len(issue["reads"]) == len(set(issue["reads"]))
            and [s.before for s in prefix.samples]+[prefix.samples[-1].event] == issue["reads"]
            and issue["before"] == prefix.samples[-1].event and issue["command"] == prefix.command
            and issue["extent"] == list(frame.shape)
            and issue["image"] == sha256(frame.tobytes(order="F")).hexdigest(),
            "disconnected phase projection")
    require("phase_projection" in issue, "missing phase projection")
    ticket = projection(prefix, issue, retired)
    require(digest(ticket) == digest(issue["phase_projection"]), "changed phase projection")
    return dict(ticket=ticket, phases=issue["phases"], width=prefix.width, extent=issue["extent"],
                reads=issue["reads"], image=issue["image"], command=prefix.command, before=issue["before"])


def outcome(old, value, actual):
    if actual is None:
        return "unknown"
    return ("right_" if old == actual else "wrong_")+(
        "missing" if value is None else "right" if value == actual else "wrong")


def settle_projection(plan, sample):
    ticket = plan["ticket"]
    body = {k: v for k, v in ticket.items() if k != "id"}
    identity = digest([plan["before"], plan["command"], plan["reads"], plan["phases"], body])
    require(ticket["id"] == "generated-read/projection/" + identity, "changed phase projection ticket")
    if sample is not None:
        require(sample.command == plan["command"] and sample.before == plan["before"]
                and sample.event not in plan["reads"] and sample.windows and plan["extent"][1] == plan["width"]
                and all(frame.shape == sample.prior.shape for frame in sample.windows)
                and sha256(sample.prior.reshape(plan["extent"]).tobytes(order="F")).hexdigest() == plan["image"],
                "unbound phase projection receipt")
    counts, reasons = Counter(), Counter()
    cells = {mode: Counter() for mode in MODES}
    groups = {mode: Counter() for mode in MODES}
    for old, row in zip(plan["phases"], ticket["rows"], strict=True):
        n, phase = len(old["members"]), old["phase"]
        counts.update(requests=1, announced=n)
        reasons[row["status"]] += n
        if sample is None or row["status"] == "withdrawn":
            state = "withdrawn" if row["status"] == "withdrawn" else "boundary"
            counts[state] += n
            for mode in MODES:
                cells[mode][state] += n
                groups[mode][state] += 1
            continue
        prior = [old["value"]]*n
        raw = row["value"]
        candidate = raw if raw is not None else prior
        forecasts = dict(raw=raw, candidate=candidate, joint=candidate if row["joint"] else prior)
        actual = ([int(sample.windows[phase-1][y*plan["width"]+x]) for x, y in old["members"]]
                  if phase <= len(sample.windows) else None)
        counts.update(fallback=n if raw is None else 0, differs=n if candidate != prior else 0,
                      unsupported=0 if row["joint"] else n)
        counts["unavailable" if actual is None else "comparable"] += n
        for mode, forecast in forecasts.items():
            groups[mode][outcome(prior, forecast, actual)] += 1
            for i in range(n):
                result = outcome(prior[i], None if forecast is None else forecast[i],
                                 None if actual is None else actual[i])
                cells[mode][result] += 1
    for mode in MODES:
        require(cells[mode].total() == counts["announced"] == reasons.total()
                and groups[mode].total() == counts["requests"], "incomplete projection payment")
    return dict(id=ticket["id"], counts=counts, reasons=reasons, cells=cells, groups=groups)
