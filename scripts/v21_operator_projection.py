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


def representative(rows, version):
    require(type(version) is int and version in (1, 2), "Unknown projection protocol")
    if len(rows) == 1:
        return 1
    if version == 1 or not rows or not all(rows):
        return None
    # Preserve the earliest occurrence on a tie. Intersection by itself
    # cannot predict which column the uncompressed selector would take.
    first = min(range(len(rows)), key=lambda i: (len(rows[i]), rows[i]))
    return first + 1 if all(rows[first][0] in row for row in rows) else None


def call_for(rows, sources, active, *, version=1):
    from scripts.v14_public_validation import minimal_distinction_cover

    answer = minimal_distinction_cover(rows, sources)
    edit = None
    if active is not None:
        at = representative(rows, version)
        require(at and active["claims"] and active["program"]["body"]["version"] == 2
                and all(sorted(set(r)) == r for r in rows), "Modifier outside its proven domain")
        edit = specialize(active["program"], [rows[at-1]])
    if edit is None:
        return dict(mode="original", rows=len(rows), answer=answer)
    inner = [] if edit["emit"] else [call_for([[edit["retained"]]], [sources[at-1]], None)]
    # Check the modifier's own output before using the reference proof.
    # A bypass must preserve both the unresolved sources and the first
    # private witness. A matching column count alone is insufficient.
    selected = [] if edit["retained"] is None else (
        [edit["retained"]] if edit["emit"] else inner[0]["answer"]["selected"])
    require(selected == answer["selected"] and
            answer["unresolved"] == (sources if edit["retained"] is None else []),
            "Projection edit changed a selected or unresolved source")
    return dict(mode="modified", edit=edit, answer=answer, inner=inner)


def replay_modifiers(plan, without_last, without_first):
    """Compare work on the same pre-action rows. No clock or outcome is imputed."""
    from tests.bench.v14_computation_process import canonical, digest

    requirements = plan["call"]["answer"]["requirements"]
    rows = [r["columns"] for r in requirements]
    sources = [r["source"] for r in requirements]
    reference = call_for(rows, sources, None)["answer"]
    arms = {}
    for name, active in (("installed", plan["active"]), ("without_last", without_last),
                         ("without_first", without_first), ("original", None)):
        call = call_for(rows, sources, active, version=plan["version"])
        if name == "installed":
            checked_call(call, plan["call"])
        require(canonical(call["answer"]) == canonical(reference), "Withdrawal changed the obligation")
        # Charge each argument occurrence passed to the underlying solver,
        # including repeated rows. An empty unresolved row still costs a solve.
        inner = call.get("inner", [call])
        supplied = sum(len(r["columns"]) for c in inner for r in c["answer"]["requirements"])
        arms[name] = dict(claims=active["claims"] if active else [], mode=call["mode"],
                          supplied=supplied, solves=len(inner))
    return dict(epoch=plan["epoch"], answer=digest(reference), status=reference["status"], arms=arms)


def projected_rate(past, ports, answer):
    if answer["status"] != "covered":
        return None
    fields = [FIELDS[k - 1] for k in answer["selected"]]
    matches = [r["changed"] for r in past if all(r["ports"][key] == ports[key] for key in fields)]
    if not matches:
        return None
    require(all(matches) or not any(matches), "A projected key retained opposing targets")
    return dict(observations=len(matches), changes=sum(matches))


def build(past, ports, epoch, active, *, version=1):
    from scripts.v14_public_validation import minimal_distinction_cover

    rows, sources = [], []
    for i, right in enumerate(past):
        for left in past[:i]:
            if left["changed"] != right["changed"]:
                sources.append([left["event"], right["event"]])
                rows.append([k for k, name in enumerate(FIELDS, 1) if left["ports"][name] != right["ports"][name]])
    if not rows:
        return None
    call = call_for(rows, sources, active, version=version)
    outside = [[k for k in row if FIELDS[k-1] in ("x", "y")] for row in rows]
    baseline = minimal_distinction_cover(outside, sources)
    internal = projected_rate(past, ports, call["answer"])
    history = dict(observations=len(past), changes=sum(r["changed"] for r in past))
    plan = dict(version=version, epoch=epoch, events=[r["event"] for r in past], active=active, call=call,
                baseline=baseline, history=history, external=projected_rate(past, ports, baseline),
                internal=internal, route="projection" if internal else "history")
    if version >= 2:
        plan["representative"] = representative(rows, version)
    return plan


def verify_projection(rows, contract, actual, *, version=1):
    """Programs and epoch are bound to committed pages in check_publications."""
    ports = readings(contract)
    past = [r for r in rows[-5:] if r["command"][0] == contract["command"][0]]
    plan = None
    if len({r["changed"] for r in past}) > 1:
        require(type(actual) is dict and type(actual.get("epoch")) is str
                and re.fullmatch("[0-9a-f]{64}", actual["epoch"]), "Lost the projection epoch")
        plan = build(past, ports, actual["epoch"], actual.get("active"), version=version)
        require(type(actual.get("version")) is int and actual["version"] == version
                and ("representative" in actual) == (version == 2)
                and type(actual.get("representative")) is type(plan.get("representative"))
                and actual.get("representative") == plan.get("representative"), "Changed projection domain")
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
