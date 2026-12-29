"""Eligibility and effects of an open-loop continuation at one original prefix.

Each rollout binds its own later reader from its own visible history. Diagnostic
execution of an admissible common action never grants a new service contract.
"""
import numpy as np

from scripts.v22_generated_routes import use_key
from scripts.v22_operational import digest, legal, require
from tests.bench.v22_handoff_arms import exterior, forecast
from tests.bench.v22_purpose_readers import alignment, reading, same_members


def path_at(source, rows):
    """Keep even the cases with no later action. Prefer the first actual member reader."""
    require(source["direct"] is True and source["service"] == "served", "not a direct experiment")
    markers = source["markers"]
    name = "same_members" if markers["same_members"] else "same_command"
    end = markers[name]
    if not end:
        return "none", []
    start = source["step"]
    require(rows[start-1]["event"] == source["event"], "different opening")
    segment = []
    for i, row in enumerate(rows[start:], start+1):
        require(row["step"] == i and row["segment"] == source["segment"]
                and row["boundary"] == "continuous", "interrupted historical sequence")
        segment.append(row)
        if row["event"] == end:
            break
    require(segment and segment[-1]["event"] == end and segment[-1]["action"] == source["command"],
            "missing or different final command")
    return name, segment


def license_for(command, prior, remaining):
    if prior["state"] != "NOT_FINISHED":
        return "boundary"
    if remaining <= 0:
        return "budget"
    if not 1 <= command[0] <= 6 or not legal(command, np.asarray(prior["frame"][-1]), prior["available_actions"]):
        return "unavailable"
    return "eligible"


def goal(source, scope, before, frames):
    """Endpoint and throughout obligations apply to the opening action.

    On the longer path these same sets are tracked as fixed references only.
    Input guards are observations, and may be changed by the action.
    """
    first = before["frame"][-1]
    effect = source["effect"]
    members = [[x, y, effect["value"]] for x, y in effect["members"]]
    initial = [first[y][x] == value for x, y, value in members]
    final = frames[-1]
    matches = [final[y][x] == value for x, y, value in members]
    hits = sum(matches)
    fields = exterior(first, frames, members)
    return dict(total=len(matches), initial=sum(initial), hits=hits, complete=all(matches),
                net=hits-sum(initial), misses=[i for i, v in enumerate(matches) if not v],
                gained=sum(not x and y for x, y in zip(initial, matches, strict=True)),
                lost=sum(x and not y for x, y in zip(initial, matches, strict=True)),
                drift=sum(final[y][x] != v for x, y, v in scope["endpoint"]),
                guard=sum(final[y][x] != v for x, y, v in scope["reads"]),
                held_violations=sum(f[y][x] != v for x, y, v in scope["throughout"] for f in frames),
                **fields)


def prospect(source, samples, prior, command):
    table, picture = forecast(samples, prior, command)
    frame = np.asarray(prior["frame"][-1])
    match = same_members(source, command, table)
    role = bool(match and source["key"] == use_key(command, match))
    stage = alignment(source, command, frame, table)
    require(role == (stage == "same"), "changed role before issue")
    return dict(input=digest(prior), command=command, output=digest(picture.tolist()),
                proofs=digest(table), same_members=bool(match), same_role=role, status=stage,
                active=match, billed=False)


def destination(source, samples, prior, claim, result, opening, *, selected):
    """The alternative first action has no right to the original experiment."""
    require(samples and source["command"] == claim["command"] and sum(s.event == opening.event for s in samples) == 1,
            "changed final address")
    require((source["command"] == opening.command) is selected and any(s is opening for s in samples),
            "borrowed intervention")
    target = dict(source, event=opening.event, group=None)
    forecasted = reading(target, samples, prior, claim["command"], result, {})
    require(forecasted["table"] == claim["proofs"] and forecasted["output"] == claim["output"]
            and forecasted["status"] == claim["status"], "revised consumer after receipt")
    active = claim["active"]
    actual = result["frame"][-1]
    hits = None if not active else sum(actual[y][x] != active["value"] for x, y in active["members"])
    return dict(same_members=claim["same_members"], same_role=claim["same_role"], status=claim["status"],
                member_errors=hits, errors=forecasted["single"]["loss"]["all"]["updated"],
                reading=forecasted, same_opening=selected, billed=False)


def comparison(left, right):
    """The original path must match. Conditional errors require a reader on both paths."""
    if not left["reproduced"] or any(r["status"] != "complete" for r in (left, right)):
        return None
    a, b = left["result"], right["result"]
    x, y = a["final"], b["final"]
    both = x["same_members"] and y["same_members"]
    return dict(progress=a["progress"]-b["progress"],
                target=int(a["whole"]["complete"])-int(b["whole"]["complete"]),
                hits=a["whole"]["hits"]-b["whole"]["hits"], net=a["whole"]["net"]-b["whole"]["net"],
                extra_outside=a["whole"]["outside"]-b["whole"]["outside"],
                errors=x["errors"]-y["errors"], both_members=both, both_roles=x["same_role"] and y["same_role"],
                member_errors=x["member_errors"]-y["member_errors"] if both else None)
