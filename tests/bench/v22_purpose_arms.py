"""Evaluate a paired SDK intervention without altering any original claims."""
import numpy as np

from scripts.v22_operational import digest, legal, require
from tests.bench.v22_generated_utility import emission
from tests.bench.v22_handoff_arms import continuous, eligible, exterior, forecast, sample
from tests.bench.v22_handoff_scope import consequence
from tests.bench.v22_reversible_arms import learning
from tests.bench.v22_reversible_opportunities import item


def commands(vote, changes, previous):
    """One physical wire may answer several independent readers at one prefix."""
    labels = dict(original=vote["original"], previous=previous, candidate=vote["choice"],
                  proposed=vote["proposed"], removed=vote["without"])
    labels.update({f"denied-{i}": r["vote"]["choice"] for i, r in enumerate(changes) if r["exclude"]})
    arms = sorted({tuple(x) for x in labels.values() if x})
    index = {cmd: i for i, cmd in enumerate(arms)}
    return {k: index[tuple(v)] if v else None for k, v in labels.items()}, list(map(list, arms))


def admission(prior, reply, command, remaining):
    if not reply:
        return "divergent"
    if not continuous(prior, reply):
        return "boundary"
    if remaining <= 1:
        return "budget"
    return "eligible" if legal(command, np.asarray(reply["frame"][-1]), reply["available_actions"]) else "unavailable"


def obligation(offer):
    if offer["kind"] == "prepare":
        return dict(item(offer), reads=[])
    require(offer["kind"] == "experiment" and offer["effect"]["phase"] == 0, "unmatched read horizon")
    e = offer["effect"]
    return dict(emission(offer), program=e["id"], reads=e["guards"], consumer=offer["command"], output=None)


def duties(scope, goal):
    return [list(p) for p in sorted(set(map(tuple, scope["throughout"]+goal["holds"])))]


def immediate(prior, first, scope, goal):
    if not first or not continuous(prior, first):
        return None
    start, end = prior["frame"][-1], first["frame"][-1]
    frames = first["frame"]
    changes = exterior(start, frames, goal["goals"])
    hits = sum(end[y][x] == v for x, y, v in goal["goals"])
    holds = duties(scope, goal)
    during = [[t, x, y, v, f[y][x]] for t, f in enumerate(frames, 1) for x, y, v in holds if f[y][x] != v]
    lost = [[x, y, v, end[y][x]] for x, y, v in scope["endpoint"] if end[y][x] != v]
    return dict(goal=hits == len(goal["goals"]), target=hits, size=len(goal["goals"]),
                read_changes=sum(end[y][x] != v for x, y, v in goal.get("reads", [])),
                throughout=len(during), endpoint=len(lost), protected=len(holds)*len(frames),
                violations=during, lost=lost, **changes)


def terminal(prior, first, last, scope, goal):
    if (goal["kind"] != "prepare" or not first or not last
            or not continuous(prior, first) or not continuous(first, last)):
        return None
    duties_here = dict(scope, throughout=duties(scope, goal))
    return consequence(duties_here, prior["frame"][-1], first["frame"], last["frame"], goal)


def differences(before, after, fields):
    if not before or not after or any(row[k] is None for row in (before, after) for k in fields):
        return None
    return {k: after[k]-before[k] for k in fields}


def continuation(case, samples, before, arm, first, caller, proof):
    """Freeze legal callers and the two forecasts before revealing any subsequent reply."""
    reason = admission(before, first, caller, case["remaining"])
    if reason != "eligible":
        return dict(caller=caller, reason=reason), None
    trial = sample(before, first, arm, "diagnostic/"+proof["sha256"], case["before"])
    _, initial = forecast(samples, first, caller)
    table, updated = forecast([*samples, trial], first, caller)
    admitted = {}
    for key, claim in case["uses"].items():
        if claim["consumer"] != caller:
            continue
        if claim["kind"] == "prepare":
            admitted[key] = eligible(claim, before, first, table)
        else:
            admitted[key] = dict(status="read_only", same=claim["command"] == arm,
                                 universe=sorted(e["id"] for e in table.values()
                                                 if e["phase"] == 0 and e["members"] == [g[:2] for g in claim["goals"]]))
    return dict(caller=caller, reason=reason, initial=digest(initial.tolist()), updated=digest(updated.tolist()),
                applicability=admitted), (initial, updated)


def revisit(case, before, first, last, prepared, frames):
    diagnostics = {}
    if not last or not continuous(first, last):
        return diagnostics
    for name, binder in prepared["applicability"].items():
        goal = case["uses"][name]
        measured = learning(*frames, last["frame"][-1], goal["output"] or goal["goals"])
        result = terminal(before, first, last, case["scope"], goal)
        actual = bool(result and result["compatible"] and binder["status"] == "natural")
        diagnostics[name] = dict(terminal=result, bound=actual, reading=measured)
    return diagnostics


def matched(case, original, alternate):
    """No command effect is inferred if the actual selected command is not reproduced."""
    if alternate is None or not original["recovered"]:
        return None
    payment = differences(original, alternate, ["progress"])
    if payment is None:
        return None
    uses = {}
    for key, claim in case["uses"].items():
        first = differences(original["immediate"].get(key), alternate["immediate"].get(key),
                            ["goal", "target", "throughout", "endpoint", "outside", "transient", "read_changes"])
        left, right = (next(t for t in branch["follow"] if t["caller"] == claim["consumer"])
                       for branch in (original, alternate))
        later = differences(left, right, ["progress"])
        a, b = left["uses"].get(key), right["uses"].get(key)
        reading = summary = None
        if a and b:
            reading = {scope: differences(a["reading"][scope], b["reading"][scope],
                                          ["previous", "updated", "added", "fixed", "avoided"])
                       for scope in ("all", "goal", "outside")}
            summary = differences(a["terminal"], b["terminal"],
                                  ["net", "achieved", "restored", "net_outside", "complete", "compatible"])
        uses[key] = dict(immediate=first, reading=reading, terminal=summary, progress=later)
    return dict(uses=uses, **payment)
