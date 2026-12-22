"""Rebuild the search order by modifier comparison from the original frozen menu."""
from collections import Counter

from scripts.v19_method_order import checked_generator
from scripts.v20_target_audit import require
from scripts.v21_cover_modifiers import checked_steps, inputs, specialize, verify_cost
from scripts.v21_method_pairs import measured_extents
from tests.bench.v14_computation_process import canonical, digest


def eligible_calls(menu, active, pending, invalid, *, rows=None):
    from scripts.v21_modifier_publication import row_reads
    accepted, observations = set(), []
    if pending is None:
        return accepted, observations
    candidate = pending["next"]
    steps = checked_steps(candidate)
    require(steps and steps[:-1] == checked_steps(active["program"])
            and pending["status"] == "comparison" and pending["basis"] == digest(active)
            and invalid.isdisjoint(pending["reads"]), "The comparison lost its installed parent")
    if rows is None:
        rows = inputs(menu, active["parent"], version=active["program"]["body"]["version"])
    for row in rows:
        if not invalid.isdisjoint(row_reads(row)):
            reason = "withdrawn"
        elif not set(row["groups"]).isdisjoint(pending["groups"]):
            reason = "dependent"
        elif (steps[-1] == "unresolved") != (not row["columns"]) or not specialize(candidate, [row["columns"]]):
            reason = "not_applicable"
        elif row["cohort"] in accepted:
            reason = "shared_problem"
        else:
            reason = "eligible"
            accepted.add(row["cohort"])
        observations.append(dict(id=row["id"], reason=reason))
    return accepted, observations


def opportunities(menu, active, pending, invalid, rows):
    """Every still-live proof is judged before selecting any measured answer."""
    owners = {}
    decisions = []
    selected = target = None
    for edit in pending:
        program = edit["next"]
        _, observations = eligible_calls(menu, active, edit, invalid, rows=rows)
        calls = []
        for row, decision in zip(rows, observations, strict=True):
            reason = decision["reason"]
            owner = None
            if reason == "eligible":
                owner = owners.setdefault((program["definition"], row["cohort"]), edit["id"])
                if owner != edit["id"]:
                    reason = "same_execution"
                elif selected is None:
                    selected, target = edit, row
            calls.append(dict(id=row["id"], cohort=row["cohort"], reason=reason, owner=owner))
        decisions.append(dict(claim=edit["id"], sequence=edit["sequence"],
                              modifier=program["definition"], calls=calls))
    return decisions, selected or pending[0], target


def checked_measurement(task, trace, generator, modifier, primary, rewrite, budget):
    from scripts.v14_public_diagnosis_audit import preservation_problem
    require(set(trace) == {"status", "paths", "executions", "work", "execution", "reads",
                           "elapsed_ns", "price", "answer"}, "Missing trial evidence")
    price = trace["price"]
    require(set(price) == {"allocated", "compile_ns", "gc_ns"} and
            all(type(n) is int and n >= 0 for n in [trace["elapsed_ns"], *price.values()]),
            "Invalid search cost")
    checked_generator(task, dict(trace, primary=primary, rewrite=rewrite), generator, budget, modifier=modifier)
    target = preservation_problem(task["needs"], task["strategies"])[1]
    answer = digest(target) if trace["status"] == "verified" else None
    require(canonical(trace["reads"]) == canonical(measured_extents(task, trace))
            and trace["answer"] == answer, "Changed stopping extent, cover or private source")


def compare(left, right, prefix, totals):
    if left is None or right is None:
        totals[prefix + "_missing"] += 1
        return None
    if left["answer"] is None or right["answer"] is None:
        totals[prefix + "_incomplete"] += 1
        return None
    if left["answer"] != right["answer"]:
        totals[prefix + "_changed"] += 1
        return None
    totals[prefix + "_faithful"] += 1
    diff = dict(reads=sum(left["reads"]) - sum(right["reads"]),
                work=left["work"] - right["work"],
                solves=left["execution"]["solves"] - right["execution"]["solves"])
    if not left["price"]["compile_ns"] and not right["price"]["compile_ns"]:
        diff.update(ns=left["elapsed_ns"] - right["elapsed_ns"],
                    allocated=left["price"]["allocated"] - right["price"]["allocated"])
        totals[prefix + "_warm"] += 1
    else:
        totals[prefix + "_compiling"] += 1
    totals.update({prefix + "_delta_" + k: v for k, v in diff.items()})
    return diff


def check_factors(menu, active, pending, invalid, factors, *, budget=10000, candidates=None, ledger=None):
    """Charge each physical call once. A direction without both arms has no delta."""
    jobs = {}
    if candidates is None:
        eligible, observations = eligible_calls(menu, active, pending, invalid)
        jobs = {cohort: [pending["next"]] for cohort in eligible}
        marker = observations
    else:
        marker = digest(candidates)
        observations = []
        for candidate in candidates:
            edit = ledger["edit/"+candidate["claim"]]
            require(edit["next"]["definition"] == candidate["modifier"], "Wrong modifier owner")
            for call in candidate["calls"]:
                observations.append(call)
                if call["reason"] == "eligible":
                    payments = jobs.setdefault(call["cohort"], [])
                    require(call["owner"] == candidate["claim"] and
                            all(p["definition"] != candidate["modifier"] for p in payments),
                            "Duplicate modifier cost")
                    payments.append(edit["next"])
    require(set(factors) == {"version", "basis", "claim", "observations", "experiments", "price"}
            and type(factors["version"]) is int and factors["version"] == (1 if candidates is None else 2)
            and factors["basis"] == digest(active)
            and factors["claim"] == (pending["id"] if pending else None)
            and canonical(factors["observations"]) == canonical(marker)
            and not verify_cost(factors["price"]), "Missing opportunity or changed parent")
    totals = Counter(comparison_ns=factors["price"]["elapsed_ns"], comparison_bytes=factors["price"]["allocated"])
    totals.update("calls_" + row["reason"] for row in observations)
    if candidates is not None:
        totals["pending"] = len(candidates)
        totals["unique_programs"] = len({c["modifier"] for c in candidates})
    trials = iter(factors["experiments"])
    incumbent = active["program"] if active["claims"] else None
    for task, item in zip(menu["problems"], menu["methods"], strict=True):
        audit = item["audit"]
        totals["tasks"] += 1
        if "execution" not in audit:
            require("order_reference" not in audit and "price" not in audit, "Cost on an unexecuted task")
            totals["absent"] += 1
            continue
        generator = audit["execution"]["generator"]
        problem = digest({k: task[k] for k in ("needs", "strategies")})
        require(item["cohort"] == task["cohort"] and problem == audit["problem"]
                and generator["definition"] == active["parent"] and digest(audit["method"]) == audit["definition"],
                "Changed search input or vocabulary")
        body = generator["body"]
        rewrite = audit.get("rewrite", {})
        ordered = audit["primary"] == "learned_order"
        require(ordered == ("order" in rewrite) == ("order_reference" in audit), "Missing paired original order")
        primary = {k: audit[k] for k in ("status", "paths", "executions", "work", "execution", "elapsed_ns", "price")}
        primary.update(reads=audit["pairs"]["reads"], answer=digest(task["cover"]) if task["cover"] else None)
        checked_measurement(task, primary, body, incumbent, audit["primary"], rewrite, budget)
        control = audit.get("order_reference")
        if ordered:
            checked_measurement(task, control, body, incumbent, "default_order", {}, budget)
            require(control["paths"] == rewrite["reference_paths"]
                    and control["elapsed_ns"] == audit["comparison"][2]["elapsed_ns"],
                    "Original order not bound to its physical execution")
        before, after = (control, primary) if ordered else (primary, None)
        compare(before, after, "all_parent_order", totals)
        totals["primary_ns"] += primary["elapsed_ns"]
        totals["peer_ns"] += audit["pairs"]["elapsed_ns"]
        for i, arm in enumerate(audit.get("comparison", ())):
            if i != 2 or ordered:
                totals["ablation_ns"] += arm["elapsed_ns"]
        for challenger in jobs.pop(task["cohort"], ()):
            trial = next(trials, None)
            order = rewrite["order"]["definition"] if ordered else None
            expected = dict(cohort=task["cohort"], problem=problem, method=audit["definition"],
                            modifier=challenger["definition"], order=order)
            require(isinstance(trial, dict) and set(trial) == set(expected) | {"standard", "reordered"}
                    and all(trial[k] == v for k, v in expected.items())
                    and (trial["reordered"] is not None) == ordered, "Invented or omitted factorial arm")
            standard, reordered = trial["standard"], trial["reordered"]
            checked_measurement(task, standard, body, challenger,
                                "base_search" if audit["primary"] == "base_search" else "default_order", {}, budget)
            totals["challenger_ns"] += standard["elapsed_ns"]
            if ordered:
                checked_measurement(task, reordered, body, challenger, "learned_order", rewrite, budget)
                totals["challenger_ns"] += reordered["elapsed_ns"]
            old = compare(before, after, "parent_order", totals)
            new = compare(standard, reordered, "candidate_order", totals)
            default = compare(before, standard, "default_edit", totals)
            learned = compare(after, reordered, "learned_edit", totals)
            if all(x is not None for x in (old, new, default, learned)):
                totals["complete"] += 1
                # Retain the original measurement order on every interpreter
                # seed. Only dimensions paid in all four arms have a contrast.
                for key in new:
                    if key in old and key in default and key in learned:
                        totals["interaction_" + key] += new[key] - old[key]
            else:
                totals["partial"] += 1
    require(not jobs and next(trials, None) is None and totals["challenger_ns"] <= totals["comparison_ns"],
            "Unmatched trials or overlapping costs")
    totals["paid_ns"] = sum(totals[k] for k in ("primary_ns", "peer_ns", "ablation_ns", "comparison_ns"))
    return totals
