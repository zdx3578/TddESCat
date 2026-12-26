"""Verify issued and revoked action obligations against the sealed prefix and raw receipts."""
from scripts.v22_operational import action, digest, require, supplier_inventory


def removed_suppliers(ticket):
    return [f["supplier"] for a in ((ticket or {}).get("operational") or {}).get("attempts", ())
            for f in a["failures"] if f["kind"] == "operational"]


def original_domain(ticket, final):
    """Undo just the group writes, after undoing registration and transport."""
    gen = ticket["generation"]
    overlay = gen.get("operational")
    claims = [c for c in (ticket.get("operational") or {}).get("claims", ()) if c["kind"] == "operational"]
    require(bool(claims) == (overlay is not None), "uncommitted overlay")
    if not claims:
        return final
    extra = set(map(tuple, overlay["extra"]))
    wanted = {tuple(t) for c in claims for t in c["targets"]}
    held = {tuple(p[1:3]) for b in gen["programs"]["bindings"] if b["status"] == "issued"
            for p in b.get("held", ())}
    held.update(map(tuple, (ticket["forecast"].get("quotient") or {}).get("held", ())))
    occupied = {tuple(e[1:3]) for e in gen["removed"] + gen["proposed"] + ticket["forecast"]["confirmed"]}
    require(overlay["version"] == 1 and not overlay["blocked"] and extra <= wanted <= final
            and len(extra) == len(overlay["extra"]) and not any(t[:2] in held for t in wanted)
            and not any(t[:2] in occupied for t in extra) and not ticket["forecast"]["expects_empty"]
            and not (extra and gen["programs"].get("exterior")), "overwritten group or borrowed proof")
    return final - extra


def check_claim(c, cmd, report, available, verified, frame, served, decision):
    key = c["supplier"]
    require(c["question"] in served and c["command"] == cmd and c["targets"]
            and digest(c["targets"]) == c["target"] and all(frame[y][x] == old and old != new
            and 0 <= x < len(frame[0]) and 0 <= y < len(frame) for x, y, old, new in c["targets"]),
            "unserved or stale target")
    if c["kind"] == "adjacent":
        require(decision["source"] == "base" and decision["question"] == c["question"]
                and key == digest(["adjacent", c["question"], cmd, c["target"]]), "foreign promotion")
        return
    require(c["kind"] == "operational" and key in available, "unknown or withdrawn obligation")
    row, proof = available[key], verified[key]
    subject = [report["programs"][row["program"]-1]["version"], row["origin"], row["group"]]
    expected = {k: row[k] for k in ("slot", "supplier", "question", "target", "command", "experiment")}
    expected.update(kind="operational", subject=subject, targets=list(map(list, proof["targets"])),
                    opponent=list(proof["negative"][0][1]), positive=[i+1 for i in proof["positive"]],
                    negative=[i+1 for i, _ in proof["negative"]])
    require(expected == c, "changed evidence, opponent or effect")


def failure_rows(claims, endpoint, blocked):
    writes = {tuple(e[:2]): e for e in endpoint}
    require(len(writes) == len(endpoint), "ambiguous final writes")
    for c in claims:
        missing = []
        for target in c["targets"]:
            observed = writes.get(tuple(target[:2]))
            reason = ("protected" if target[:2] in blocked else "omitted" if observed is None
                      else "overwritten" if observed != target else None)
            if reason:
                missing.append(dict(target=target, observed=observed, reason=reason))
        if missing:
            yield dict(supplier=c["supplier"], question=c["question"], kind=c["kind"], missing=missing)


def result_row(claim, proof, event, after, continuous):
    values = [int(after[y][x]) for x, y, _, _ in claim["targets"]] if continuous else None
    hit = values == [t[-1] for t in claim["targets"]] if continuous else None
    primary = proof["primary"] == claim["supplier"]
    return dict(event=event["event_id"], question=claim["question"], supplier=claim["supplier"],
                target=claim["target"], command=list(action(event["action"])), observed=values, hit=hit,
                primary=primary, changed=primary and proof["changed_by_supplier"])


def audit_commitment(report, arb, ticket, contracts, verified, verdict, event, frame, after, continuous, roots):
    cmd = list(action(event["action"]))
    signed = [c for c in contracts if c["source"] == "operational"]
    proof = (ticket or {}).get("operational")
    removed = removed_suppliers(ticket)
    live = supplier_inventory(arb, report, removed=removed)
    choice = arb["choice"]
    require(choice["action"] == event["action"], "unissued selection")
    promotion = bool(ticket and ticket["adopted"] and ticket["route"]["target"])
    paid = {k: p for k, p in live.items() if p["question"] in arb["served"] and p["action"] == event["action"]}
    if not proof:
        require(not (paid or promotion or signed or choice["source"] == "operational"
                     or (verdict or {}).get("operational")), "lost commitment")
        return []
    require(proof["version"] == 1 and proof["stamp"] == report["stamp"] and not proof["stamp"]["locked"]
            and ticket["before"] == event["before_ref"] == proof["stamp"]["before"]
            and ticket["forecast"]["command"] == cmd and (proof["claims"] or proof["attempts"]),
            "stale commitment")
    ids = report["events"]
    refs = sorted({ref for e in ids for ref in roots[e]})
    require(proof["scope"] == dict(events=ids, roots=refs, version=digest([ids, refs]))
            and set(ids) <= set(ticket["reads"]), "foreign or missing source")
    available = {o["supplier"]: o for o in report["offers"] if o["admitted"]}
    fallback = False
    for trial in proof["attempts"]:
        decision = trial["decision"]
        proposed = list(action(decision["action"]))
        claims = trial["claims"]
        require(len({c["supplier"] for c in claims}) == len(claims)
                and not (fallback and any(c["kind"] == "adjacent" for c in claims)), "repeated retry")
        for c in claims:
            check_claim(c, proposed, report, available, verified, frame, trial["served"], decision)
        lost = list(failure_rows(claims, trial["endpoint"], trial["blocked"]))
        require(lost and lost == trial["failures"], "unjustified or omitted withdrawal")
        for row in lost:
            if row["kind"] == "adjacent":
                fallback = True
            else:
                del available[row["supplier"]]
    require(available.keys() == live.keys() and not (promotion and fallback), "stale readmission")
    primary = choice["operational_probe"]["supplier"] if choice["source"] == "operational" else None
    changes = [r for r in (arb.get("source_replay") or {}).get("contrasts", ()) if r["source"] == "operational"]
    changed = primary is not None and len(changes) == 1 and changes[0]["changed_command"]
    require(proof["primary"] == primary and proof["changed_by_supplier"] is changed
            and (primary is None or primary in paid and len(changes) == 1), "false causal credit")
    issued = proof["claims"]
    require(not list(failure_rows(issued, [e[1:] for e in ticket["forecast"]["edits"] if e[0] == 0], [])),
            "incomplete issued group")
    bound = {c["question"]: c for c in signed}
    require(len(bound) == len(signed) == len(paid) and len(issued) == len(paid)+int(promotion),
            "missing or duplicate service")
    results = []
    for c in issued:
        check_claim(c, cmd, report, available, verified, frame, arb["served"], choice)
        if c["kind"] == "adjacent":
            require(promotion and [[0]+e for e in c["targets"]] == ticket["route"]["target"],
                    "unserved adjacent effect")
            continue
        contract = bound.pop(c["question"], None)
        candidate = paid.pop(c["supplier"], None)
        require(contract and candidate and contract["action"] == event["action"]
                and contract["subject"] == c["subject"] and contract["before_ref"] == event["before_ref"]
                and contract["operational_probe"] == candidate["operational_probe"]
                and not contract["queries"] and not contract.get("control_use"), "borrowed service")
        results.append(result_row(c, proof, event, after, continuous))
    require(not paid and not bound and verdict["operational"] == results, "changed or missing result")
    return results


def checked_outcome(contract, decision, check, event, prior, response):
    from scripts.v21_queries import continuous as history_continuous
    proof = decision["adjacent_effect"]["operational"]
    continuous = history_continuous(event, prior, response)
    c, = [c for c in proof["claims"] if c["kind"] == "operational" and c["question"] == contract["question"]]
    received, = [r for r in check["adjacent_effect"]["operational"] if r["question"] == c["question"]]
    actual = result_row(c, proof, event, response["frame"][-1], continuous)
    require(contract["operational_probe"]["supplier"] == c["supplier"]
            and contract["operational_probe"]["target"] == digest(c["targets"]) == c["target"]
            and actual == received and actual["command"] == c["command"] and contract["action"] == event["action"],
            "wrong service settlement")
    if not continuous:
        return "pending", "operational_boundary"
    return "resolved", "operational_supported" if actual["hit"] else "operational_refuted"
