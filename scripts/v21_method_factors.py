"""Rebuild the search order by modifier comparison from the original frozen menu."""
from collections import Counter

from scripts.v19_method_order import checked_generator
from scripts.v20_target_audit import require
from scripts.v21_cover_modifiers import checked_steps, inputs, specialize, verify_cost
from scripts.v21_method_pairs import measured_extents
from tests.bench.v14_computation_process import canonical, digest


def eligible_calls(menu, active, pending, invalid):
    from scripts.v21_modifier_publication import row_reads
    accepted, observations = set(), []
    if pending is None:
        return accepted, observations
    candidate = pending["next"]
    steps = checked_steps(candidate)
    require(steps and steps[:-1] == checked_steps(active["program"])
            and pending["status"] == "comparison" and pending["basis"] == digest(active)
            and invalid.isdisjoint(pending["reads"]), "The comparison lost its installed parent")
    for row in inputs(menu, active["parent"], version=active["program"]["body"]["version"]):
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


def check_factors(menu, active, pending, invalid, factors, *, budget=10000):
    """Charge each physical call once. A direction without both arms has no delta."""
    eligible, observations = eligible_calls(menu, active, pending, invalid)
    require(set(factors) == {"version", "basis", "claim", "observations", "experiments", "price"}
            and type(factors["version"]) is int and factors["version"] == 1
            and factors["basis"] == digest(active)
            and factors["claim"] == (pending["id"] if pending else None)
            and canonical(factors["observations"]) == canonical(observations)
            and not verify_cost(factors["price"]), "Missing opportunity or changed parent")
    totals = Counter(comparison_ns=factors["price"]["elapsed_ns"], comparison_bytes=factors["price"]["allocated"])
    totals.update("calls_" + row["reason"] for row in observations)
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
        if task["cohort"] not in eligible:
            continue
        eligible.remove(task["cohort"])
        trial = next(trials, None)
        order = rewrite["order"]["definition"] if ordered else None
        expected = dict(cohort=task["cohort"], problem=problem, method=audit["definition"],
                        modifier=pending["next"]["definition"], order=order)
        require(isinstance(trial, dict) and set(trial) == set(expected) | {"standard", "reordered"}
                and all(trial[k] == v for k, v in expected.items())
                and (trial["reordered"] is not None) == ordered, "Invented or omitted factorial arm")
        standard, reordered = trial["standard"], trial["reordered"]
        checked_measurement(task, standard, body, pending["next"],
                            "base_search" if audit["primary"] == "base_search" else "default_order", {}, budget)
        totals["challenger_ns"] += standard["elapsed_ns"]
        if ordered:
            checked_measurement(task, reordered, body, pending["next"], "learned_order", rewrite, budget)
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
    require(not eligible and next(trials, None) is None and totals["challenger_ns"] <= totals["comparison_ns"],
            "Unmatched trials or overlapping costs")
    totals["paid_ns"] = sum(totals[k] for k in ("primary_ns", "peer_ns", "ablation_ns", "comparison_ns"))
    return totals
