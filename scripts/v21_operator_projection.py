"""Reconstruct the pre-dispatch distinction, including the ablated command-only call."""
from fractions import Fraction
import re

from scripts.v19_method_order import checked_call
from scripts.v20_target_audit import require
from scripts.v21_cover_modifiers import specialize, verify_cost

FIELDS = ("emitted", "kinds", "modes", "lengths", "status", "x", "y")


def readings(contract):
    parts = contract["parts"]
    return dict(emitted=[bool(p["writes"]) for p in parts], kinds=[p["kind"] for p in parts],
                modes=[p["mode"] for p in parts], lengths=[len(p["writes"]) for p in parts],
                status=contract["status"], x=contract["command"][1], y=contract["command"][2])


def call_for(rows, sources, active):
    from scripts.v14_public_validation import minimal_distinction_cover

    answer = minimal_distinction_cover(rows, sources)
    edit = None
    if active is not None:
        require(len(rows) == 1 and active["claims"] and active["program"]["body"]["version"] == 2,
                "Modifier outside its one-requirement domain")
        edit = specialize(active["program"], rows)
    if edit is None:
        return dict(mode="original", rows=len(rows), answer=answer)
    inner = [] if edit["emit"] else [call_for([[edit["retained"]]], sources, None)]
    return dict(mode="modified", edit=edit, answer=answer, inner=inner)


def projected_rate(past, ports, answer):
    if answer["status"] != "covered":
        return None
    fields = [FIELDS[k - 1] for k in answer["selected"]]
    matches = [r["changed"] for r in past if all(r["ports"][key] == ports[key] for key in fields)]
    if not matches:
        return None
    require(all(matches) or not any(matches), "A projected key retained opposing targets")
    return dict(observations=len(matches), changes=sum(matches))


def build(past, ports, epoch, active):
    from scripts.v14_public_validation import minimal_distinction_cover

    rows, sources = [], []
    for i, right in enumerate(past):
        for left in past[:i]:
            if left["changed"] != right["changed"]:
                sources.append([left["event"], right["event"]])
                rows.append([k for k, name in enumerate(FIELDS, 1) if left["ports"][name] != right["ports"][name]])
    if not rows:
        return None
    call = call_for(rows, sources, active)
    outside = [[k for k in row if FIELDS[k-1] in ("x", "y")] for row in rows]
    baseline = minimal_distinction_cover(outside, sources)
    internal = projected_rate(past, ports, call["answer"])
    history = dict(observations=len(past), changes=sum(r["changed"] for r in past))
    return dict(version=1, epoch=epoch, events=[r["event"] for r in past], active=active, call=call,
                baseline=baseline, history=history, external=projected_rate(past, ports, baseline),
                internal=internal, route="projection" if internal else "history")


def verify_projection(rows, contract, actual):
    """Programs and epoch are bound to committed pages in check_publications."""
    ports = readings(contract)
    past = [r for r in rows[-5:] if r["command"][0] == contract["command"][0]]
    plan = None
    if len({r["changed"] for r in past}) > 1:
        require(type(actual) is dict and type(actual.get("epoch")) is str
                and re.fullmatch("[0-9a-f]{64}", actual["epoch"]), "Lost the projection epoch")
        plan = build(past, ports, actual["epoch"], actual.get("active"))
        require(not verify_cost(actual["price"]), "Unexpected projection charge")
        checked_call(plan["call"], actual["call"])
        plan.update(call=actual["call"], price=actual["price"])
    return dict(ports=ports, projection=plan)


def projection_losses(plan, changed, loss):
    if plan is None:
        return None
    chosen = plan["internal"] if plan["route"] == "projection" else plan["history"]
    return dict(history=loss(plan["history"], changed), external=loss(plan["external"] or plan["history"], changed),
                selected=loss(chosen, changed))


def projection_scores(rows):
    """Use the same paid denominator for all arms, including the fallback."""
    plans = modified = covered = decided = n = allocation = elapsed = 0
    totals = dict.fromkeys(("history", "external", "selected"), Fraction(0))
    for row in rows:
        p = row.get("projection")
        if p is None:
            continue
        plans += 1
        elapsed += p["price"]["elapsed_ns"]
        allocation += p["price"]["allocated"]
        modified += p["call"]["mode"] == "modified"
        covered += p["call"]["mode"] == "modified" and p["call"]["answer"]["status"] == "covered"
        if row["changed"] is None:
            continue
        n += 1
        decided += p["route"] == "projection"
        for method in totals:
            score = row["projection_loss"][method]
            totals[method] += Fraction(score["numerator"], score["denominator"])
    return dict(plans=plans, modified=modified, modified_covered=covered, paired=n, projected=decided,
                brier={k: float(v/n) if n else None for k, v in totals.items()}, allocated=allocation, elapsed_ns=elapsed)
