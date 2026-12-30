"""Verify issued and revoked action obligations against the sealed prefix and raw receipts."""
from scripts.v22_operational import action, digest, require, supplier_inventory


def removed_suppliers(ticket):
    return [f["supplier"] for a in ((ticket or {}).get("operational") or {}).get("attempts", ())
            for f in a["failures"] if f["kind"] == "operational"]


def comparison_ticket(ticket):
    """Recover the pre-dispatch same-command forecast with member additions removed."""
    gen = ticket["generation"]
    overlay = gen.get("operational")
    if not overlay:
        return None
    require(overlay["version"] == 2 and "without" in overlay, "unmeasured member contribution")
    ref = overlay["without"]
    require(bool(overlay["extra"]) == (ref is not None), "missing or redundant second composition")
    if ref is None:
        return None
    require(set(ref) == {"forecast", "ordered", "transport", "registration", "information", "holding"},
            "unknown ablation")
    original = dict(ticket)
    original.pop("operational", None)
    original.update({k: v for k, v in ref.items() if k != "ordered"})
    original["generation"] = dict(gen, ordered=ref["ordered"])
    del original["generation"]["operational"]
    f, baseline = ticket["forecast"], ref["forecast"]
    def stable(v):
        return {k: x for k, x in v.items() if k not in ("reads", "edits", "predicted", "expects_empty")}
    require(stable(f) == stable(baseline) and set(baseline["reads"]) <= set(ticket["reads"])
            and set((ref["information"] or {}).get("sources", ())) <= set(ticket["reads"])
            and [e for e in f["edits"] if e[0]] == [e for e in baseline["edits"] if e[0]]
            and baseline["predicted"] == sum(not e[0] for e in baseline["edits"])
            and not (baseline["expects_empty"] and baseline["predicted"]), "foreign ablation")
    return original


def original_domain(ticket, final):
    """Undo just the group writes, after undoing registration and transport."""
    gen = ticket["generation"]
    overlay = gen.get("operational")
    claims = [c for c in (ticket.get("operational") or {}).get("claims", ()) if c["kind"] == "operational"]
    require(bool(claims) == (overlay is not None), "uncommitted overlay")
    if not claims:
        return final
    extra = set(map(tuple, overlay["extra"]))
    wanted = {tuple(t) for c in claims for t in c["targets"] if t[2] != t[3]}
    fixed = {tuple(t[:2]) for c in claims for t in c["targets"] if t[2] == t[3]}
    require(fixed.isdisjoint(e[:2] for e in final), "lost operational hold")
    held = {tuple(p[1:3]) for b in gen["programs"]["bindings"] if b["status"] == "issued"
            for p in b.get("held", ())}
    held.update(map(tuple, (ticket["forecast"].get("quotient") or {}).get("held", ())))
    occupied = {tuple(e[1:3]) for e in gen["removed"] + gen["proposed"] + ticket["forecast"]["confirmed"]}
    require(overlay["version"] in (1, 2) and not overlay["blocked"] and extra <= wanted <= final
            and len(extra) == len(overlay["extra"]) and not any(t[:2] in held for t in wanted)
            and not any(t[:2] in occupied for t in extra) and not ticket["forecast"]["expects_empty"]
            and not (extra and gen["programs"].get("exterior")), "overwritten group or borrowed proof")
    return final - extra


def check_claim(c, cmd, report, available, verified, frame, served, decision):
    key = c["supplier"]
    require(c["question"] in served and c["command"] == cmd and c["targets"]
            and digest(c["targets"]) == c["target"]
            and any(t[2] != t[3] for t in c["targets"])
            and len({tuple(t[:2]) for t in c["targets"]}) == len(c["targets"])
            and all(0 <= x < len(frame[0]) and 0 <= y < len(frame) and frame[y][x] == old
                    and (old != new or c["kind"] == "operational") for x, y, old, new in c["targets"]),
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
            if target[:2] in blocked:
                reason = "protected"
            elif target[2] == target[3]:
                reason = "overwritten" if observed is not None else None
            else:
                reason = "omitted" if observed is None else "overwritten" if observed != target else None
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

def audit_unsent(public, decision, event, roots):
    """Account only for archived, never-issued proposals at this exact command slot."""
    from pathlib import Path
    import json
    from scripts.v14_public_prefix import public_blob, read_public_file
    slot = event["command_ref"]
    folder = Path("learning/unsent/revisions") / slot
    rows = decision.get("unsent_revisions", [])
    directory = public / folder
    if not rows and not directory.exists():
        return 0
    files = [f"c{i:09d}.json" for i in range(1, len(rows)+1)]
    require(files and directory.is_dir() and sorted(p.name for p in directory.glob("*.json")) == files,
            "missing or undeclared unsent revisions")
    seen = set()
    rejected = set()
    for i, (name, row) in enumerate(zip(files, rows, strict=True)):
        data, _ = read_public_file(public, folder/name)
        require(json.loads(data) == row and row["version"] == 1 and row["sent"] is False
                and row["slot"] == slot and row["before"] == event["before_ref"]
                and row["decision"] != event["dispatch"]["decision_sha256"] and row["decision"] not in seen,
                "received, repeated or reattached revision")
        seen.add(row["decision"])
        old = json.loads(public_blob(public, row["decision"]))
        require(old["command_id"] == slot and old["action"] == row["action"] and old["before_ref"] == row["before"]
                and old.get("unsent_revisions", []) == rows[:i], "missing earlier decision")
        cause = row["cause"]
        require(digest(cause) not in rejected, "repeated revision")
        rejected.add(digest(cause))
        if cause["reason"] == "response_sources":
            proof = old["adjacent_effect"]["operational"]
            scope = proof["scope"]
            refs = sorted({ref for e in scope["events"] for ref in roots[e]})
            require(scope["roots"] == refs and cause["previous"] == scope["version"] == digest([scope["events"], refs])
                    and cause["prior_count"] == proof["stamp"]["trials"] and set(cause["excluded"]) <= set(refs)
                    and (cause["previous"] != cause["current"] or cause["prior_count"] != cause["current_count"]),
                    "invented expired response")
            if len(rows) == i+1 and "operational_domain" in decision:
                ids = decision["operational_domain"]["events"]
                current = sorted({ref for e in ids for ref in roots[e]})
                require(set(current).isdisjoint(cause["excluded"])
                        and cause["current"] == digest([ids, current])
                        and cause["current_count"] == decision["operational_domain"]["stamp"]["trials"],
                        "reused an excluded response")
        elif cause["reason"] == "generated_sources":
            proof = old["generated_route"]
            excluded = set(cause["excluded"])
            require(cause["previous"] == proof["scope"] == digest(proof["reads"]) and excluded
                    and excluded <= set(proof["reads"])
                    and cause["current"] == digest(sorted(set(proof["reads"]) - excluded))
                    and excluded.isdisjoint((decision.get("generated_route") or {}).get("reads", ())),
                    "reused withdrawn discovery evidence")
        elif cause["reason"] == "revision_input":
            from scripts.v22_authority import revision_sources
            source = cause["previous"]
            require(set(cause) == {"reason", "question", "previous", "current", "excluded"}
                    and cause["current"] is None and cause["excluded"] == [source]
                    and (cause["question"], source) in revision_sources(old, expected=True)
                    and sum(c["question"] == cause["question"] for c in old["question_contracts"]) == 1,
                    "invented companion withdrawal")
            require(all(c["subject"][4]["event"] != source for c in decision.get("question_contracts", ())
                        if c["source"] == "relation" and c["reason"] == "revise_failed_trace"),
                    "reused withdrawn repair source")
        elif cause["reason"] == "transfer_sources":
            proof = old["adjacent_effect"]["transport"]
            require(proof["version"] == 2 and cause["previous"] == digest([proof["active"], proof["archived"]])
                    and cause["current"] == digest([digest(cause["active"]), cause["archived"]])
                    and cause["previous"] != cause["current"], "unchanged transfer source")
            if len(rows) == i+1 and decision.get("adjacent_effect"):
                current = decision["adjacent_effect"]["transport"]
                require(current["version"] == 2 and current["library"] == proof["library"]
                        and cause["current"] == digest([current["active"], current["archived"]]),
                        "reused an excluded transfer source")
        elif cause["reason"] == "member_methods":
            require(digest(old["member_observer"]["methods"]) == cause["previous"] != cause["current"]
                    and digest(cause["methods"]) == cause["current"], "unchanged membership method")
        elif cause["reason"] == "grant":
            require(cause["current"] != cause["previous"] and any(
                (p.get(field) or {}).get("scope") == cause["scope"] and
                (p.get(field) or {}).get("grant") == cause["previous"]
                for p in old["task_arbitration"]["candidates"] for field in ("control_use", "control_recheck")),
                "unowned control grant")
        else:
            raise ValueError("Unknown withdrawal cause")
    return len(rows)
