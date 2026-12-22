"""Reconstruct the active modifier, its training sources and the first legal trial."""
from scripts.v20_target_audit import require
from scripts.v21_cover_modifiers import checked_steps, fit, inputs, program, specialize, verify_arms, verify_cost
from tests.bench.v14_computation_process import canonical, digest


def state(lineage, ledger, invalid, *, version=2):
    parent = lineage["generator"]["definition"]
    active = dict(parent=parent, ancestors=lineage["claims"], program=program(version=version), claims=[])
    groups = lineage["groups"]
    reads = sorted({*lineage["reads"], parent, active["program"]["definition"]})
    installed = sorted((v for k, v in ledger.items() if k.startswith("installed/")),
                       key=lambda x: (x["sequence"], x["id"]))
    for use in installed:
        if use["status"] != "adopted" or not invalid.isdisjoint(use["reads"]):
            continue
        edit = ledger["edit/" + use["id"]]
        if (edit["status"] != "comparison" or edit["sequence"] >= use["sequence"]
                or not invalid.isdisjoint(edit["reads"]) or edit["basis"] != digest(active)):
            continue
        child = edit["next"]
        require(use["definition"] == child["definition"] and child["body"]["version"] == version
                and checked_steps(child)[:-1] == checked_steps(active["program"]), "Broken modifier lineage")
        active = dict(active, program=child, claims=[*active["claims"], use["id"]])
        groups, reads = use["groups"], use["reads"]
    return dict(active=active, groups=groups, reads=reads)


def row_reads(r):
    return {r["id"], r["cohort"], r["before"], r["source"], r["answer"], *r["groups"]}


def pending_modifiers(current, ledger, invalid):
    basis = digest(current["active"])
    candidates = []
    for k, e in ledger.items():
        if not k.startswith("edit/"):
            continue
        require(k == "edit/" + e["id"], "Changed modifier key")
        if (e["basis"] == basis and e["status"] == "comparison" and invalid.isdisjoint(e["reads"])
                and "installed/" + e["id"] not in ledger):
            candidates.append(e)
    return sorted(candidates, key=lambda e: (e["sequence"], e["id"]))


def pending_modifier(current, ledger, invalid):
    return next(iter(pending_modifiers(current, ledger, invalid)), None)


def expected_record(record, current, ledger, invalid):
    discovery = record["discovery"]
    active = current["active"]
    scope = dict(game=record["game"], window=record["id"], revision=record["revision"], cutoff=record["raw_cutoff"])
    version = active["program"]["body"]["version"]
    prefix = dict(version=version, active=active, scope=scope)
    if record["cognition"]["open"]:
        return dict(prefix, status="open_receipts")
    if not invalid.isdisjoint(current["reads"]):
        return dict(prefix, status="invalid_parent")
    pending_all = pending_modifiers(current, ledger, invalid)
    pending = pending_all[0] if pending_all else None
    tasks = inputs(discovery["menu"], active["parent"], version=version, training=pending is None)
    rows = [r for r in tasks if invalid.isdisjoint(row_reads(r))]
    if pending is None:
        evidence = fit(active["program"], rows, current["groups"])
        if evidence["status"] != "generated":
            return dict(prefix, evidence=evidence, status=evidence["status"])
        proposal = dict(prefix, evidence=evidence, status="proposed", permission="comparison")
        return dict(proposal, id=digest(proposal))
    if discovery.get("factors", {}).get("version") == 2:
        from scripts.v21_method_factors import opportunities
        candidates, selected, target = opportunities(discovery["menu"], active, pending_all, invalid, tasks)
        request = dict(prefix, claim=selected["id"], candidates=candidates)
        if target is None:
            return dict(request, status="no_independent_target")
        trial = discovery["modifier"]["trial"]
        verify_arms(active["program"], selected["next"], target, trial)
        return dict(request, status="compared", trial=trial)
    request = dict(prefix, claim=pending["id"])
    for r in rows:
        applies = (checked_steps(pending["next"])[-1] == "unresolved") == (not r["columns"])
        if applies and set(r["groups"]).isdisjoint(pending["groups"]) and specialize(pending["next"], [r["columns"]]):
            trial = discovery["modifier"]["trial"]
            verify_arms(active["program"], pending["next"], r, trial)
            return dict(request, status="compared", trial=trial)
    return dict(request, status="no_independent_target")


def verify_record(record, lineage, ledger, invalid, *, totals=None):
    report = dict(record["discovery"]["modifier"])
    require(type(report["version"]) is int and report["version"] in (1, 2), "Unsupported modifier protocol")
    current = state(lineage, ledger, invalid, version=report["version"])
    price = verify_cost(report.pop("price"))
    require(set(price) == {"lookup"} and not verify_cost(price["lookup"]), "Incomplete modifier costs")
    expected = expected_record(record, current, ledger, invalid)
    require(canonical(report) == canonical(expected), "Unverified modifier, source or opportunity")
    discovery = record["discovery"]
    if "factors" in discovery:
        from scripts.v21_method_factors import check_factors
        pending = ledger["edit/"+expected["claim"]] if "claim" in expected else None
        candidates = expected.get("candidates", []) if discovery["factors"]["version"] == 2 else None
        measured = check_factors(discovery["menu"], current["active"], pending, invalid, discovery["factors"],
                                 candidates=candidates, ledger=ledger)
        if totals is not None:
            totals.update({"factor_" + k: v for k, v in measured.items()})
    return expected


def publish_modifier(after, results, before, parent, record, ref, event, sequence, invalid):
    report = record["discovery"].get("modifier")
    if not report or report["status"] not in ("proposed", "compared"):
        return
    if canonical(record["discovery"]["generator"]["active"]) != canonical(
            dict(generator=parent["generator"], claims=parent["claims"])):
        return
    current = state(parent, before, invalid, version=report["version"])
    if canonical(report["active"]) != canonical(current["active"]):
        return
    proof = verify_record(record, parent, before, invalid)
    commit = dict(record=ref, window=record["id"], claimed=event, sequence=sequence)
    if proof["status"] == "proposed":
        uid = proof["id"]
        child = proof["evidence"]["next"]
        roots = [r["row"] for r in proof["evidence"]["roots"]]
        groups = sorted(set(current["groups"]).union(*(r["groups"] for r in roots)))
        reads = sorted({*current["reads"], ref, uid, child["definition"]}.union(*(row_reads(r) for r in roots)))
        if "edit/" + uid in after or not invalid.isdisjoint(reads):
            return
        after["edit/" + uid] = dict(commit, id=uid, basis=digest(current["active"]), reads=reads, groups=groups,
                                    status="comparison", next=child)
        results.append(dict(id=uid, record=ref, kind="modifier", status="comparison"))
    elif proof["trial"]["status"] == "reduced":
        uid = proof["claim"]
        claim = before["edit/" + uid]
        target = proof["trial"]["target"]
        reads = sorted({*claim["reads"], ref, *row_reads(target)})
        if ("installed/" + uid in after or not claim["sequence"] < record["source_sequence"] < sequence
                or not invalid.isdisjoint(reads)):
            return
        groups = sorted({*claim["groups"], *target["groups"]})
        after["installed/" + uid] = dict(commit, id=uid, reads=reads, groups=groups, status="adopted",
                                         definition=claim["next"]["definition"])
        results.append(dict(id=uid, record=ref, kind="modifier_adoption", status="adopted"))


def account_execution(totals, discovery):
    """Charge comparison arms only once. Count primary calls separately from selected solutions."""
    report = discovery["modifier"]
    price = report["price"]
    totals["windows"] += 1
    totals["lookup_ns"] += price["lookup"]["elapsed_ns"]
    totals["search_ns"] += price["elapsed_ns"]
    totals["allocated"] += price["allocated"] + price["lookup"]["allocated"]
    totals["trials"] += report.get("evidence", {}).get("work", 0)
    if report["status"] == "compared":
        totals["comparisons"] += 1
        for arm, name in zip(report["trial"]["arms"], ("prior", "revised", "restored"), strict=True):
            totals[name + "_supplied"] += arm["supplied"]
            totals[name + "_solves"] += arm["solves"]
            totals[name + "_ns"] += arm["elapsed_ns"]
    if report["active"]["claims"]:
        totals["descendants"] += int(report["status"] == "proposed")
    for problem, result in zip(discovery["menu"]["problems"], discovery["menu"]["methods"], strict=True):
        execution = result["audit"].get("execution") or {}
        for call in execution.get("calls", ()):
            if call["mode"] != "modified":
                continue
            totals["primary_calls"] += 1
            totals["direct_returns"] += int(call["edit"]["emit"])
            totals["primary_ns"] += sum(call[k] for k in ("reduction_ns", "solve_ns", "restore_check_ns"))
            match = canonical(call["answer"]) == canonical(problem["cover"])
            totals["matching_solution"] += int(match)
            audit = result["audit"]
            if match and audit["status"] == "verified" and audit["paths"][-1]["accepted"]:
                # The full requirements identify the incidence table. If the
                # winning path reused its answer, only the paid call is charged.
                if audit["paths"][-1]["source"] is None:
                    totals["accepted_calls"] += 1
                    totals["accepted_direct"] += int(call["edit"]["emit"])
                    totals["accepted_unseparated"] += int(call["answer"]["status"] == "unseparated")
