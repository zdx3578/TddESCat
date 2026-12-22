"""Link already audited scoped control uses to the exact grant and, if present, refined role."""

from collections import Counter


def control_step(event, decision, answers, uses, withdrawals, *, object_retirements=(), ranking=None):
    """Inputs have passed the role, qualification, scope-alias and shared withdrawal checks."""
    ref, action = event["event_id"], event["action"]
    selected = (decision.get("task_arbitration") or {}).get("choice", {})
    contracts = {c["question"]: c for c in decision.get("question_contracts", ())}
    roles, controls = [], []
    for question, answer in answers.items():
        p = contracts[question]["role_binding_probe"]
        if answer["event"] != ref or p["scope"] != answer["scope"]:
            raise ValueError("Role evidence changed scope or dispatch")
        child = p.get("residual") or {}
        material = child.get("material", {})
        roles.append(dict(question=question, binding=answer["scope"], child=child.get("definition"),
                          parents=material.get("parents", []), group=answer["group"], status=answer["status"],
                          possible=answer["possible"], confirmation=answer["current"]["distinct_groups"]))
    for question, checked in uses.items():
        r = checked["receipt"]
        use = contracts[question]["control_use"]
        d = use["definition"]
        chosen = question == selected.get("question")
        if (r["event"] != ref or d["action"] != action or r["scope"] != use["scope"]
                or r["question"] != question or (r.get("participation", "dispatch") == "dispatch") != chosen):
            raise ValueError("Control receipt is detached from its original question")
        # Each scope settles only once. Other aliases are readers of that same receipt.
        if r.get("representative", question) != question:
            continue
        grant = r.get("grant")
        issued = r.get("admitted")
        withdrawal = r.get("withdrawal")
        row = dict(question=question, owner=d["owner"], scope=r["scope"], action=action,
                   before=event["before_ref"], group=r["group"], outside=r["source_outside"],
                   verified=checked["verified"], status=r["status"], selected=chosen,
                   controlled=chosen and selected.get("control") is True,
                   conflict=r.get("scope_conflict", False), aliases=r.get("aliases", [question]),
                   ports=dict(Counter(p["status"] for p in r["ports"])),
                   issued=issued and issued["id"], grant=grant and grant["id"],
                   grant_event=grant and grant["event"], withdrawn=withdrawal and withdrawal["grant"])
        if decision.get("unified_cognition_version") == 1:
            paths = r["proof_paths"]
            if bool(paths) != row["outside"] or any(
                    path["question"] not in row["aliases"] or ref not in path["reads"]
                    or event["response_blob"] not in path["reads"]
                    or grant and not {grant["id"], grant["event"]} <= set(path["reads"])
                    for path in paths):
                raise ValueError("Incomplete control lineage proof")
            row["proof_modes"] = sorted({path["mode"] for path in paths})
            row["proof_count"] = len(paths)
        if d["owner"] == "relation":
            probe = contracts[question]["role_binding_probe"]
            child = probe.get("residual") or {}
            if child and child["material"].get("version") == 2:
                material = child["material"]
                reads = probe["validation"]["reads"]
                if (child["definition"] != d["target"]["residual"]["definition"]
                        or material["parent"] != d["target"]["binding"]
                        or not set(material["parents"] + reads) <= set(use["training"])):
                    raise ValueError("Control qualification omitted its refined role evidence")
                row["refinement"] = dict(binding=material["parent"], child=child["definition"],
                                         parents=material["parents"], confirmations=reads,
                                         origin=probe["validation"]["origin"], columns=material["cover"]["selected"])
        controls.append(row)
    # The same event and permission may appear on several questions. Keep
    # the complete audience, with one opportunity per live permission.
    opportunities = {}
    eligible = {(r["grant"], r["question"]) for r in ranking["available"]} if ranking is not None else set()
    for p in (decision.get("task_arbitration") or {}).get("candidates", ()):
        offer = p.get("control_use") or {}
        grant = offer.get("grant")
        if not grant:
            continue
        if offer["mode"] != "adopt" or p.get("control") is not True:
            raise ValueError("A validation was reported as a qualified revisit")
        row = opportunities.setdefault(grant, dict(scope=offer["scope"], action=p["action"], owner=p["source"],
            grant=grant, questions=[], ready=False, eligible=False, eligible_questions=[], selected=False))
        if (row["scope"], row["action"], row["owner"]) != (offer["scope"], p["action"], p["source"]):
            raise ValueError("A control alias changed its scope")
        row["questions"].append(p["question"])
        row["ready"] |= bool(p["ready"])
        if (grant, p["question"]) in eligible:
            row["eligible"] = True
            row["eligible_questions"].append(p["question"])
        row["selected"] |= p["question"] == selected.get("question")
    return dict(roles=roles, controls=controls, withdrawals=withdrawals, object_retirements=list(object_retirements),
                opportunities=list(opportunities.values()))


def check_role_sources(proof, seen):
    binding, child = proof["binding"], proof["child"]
    parents = [seen[(ref, binding)] for ref in proof["parents"] if (ref, binding) in seen]
    confirmations = [seen[(ref, binding)] for ref in proof["confirmations"] if (ref, binding) in seen]
    if (not parents or len(parents) != len(proof["parents"]) or len(confirmations) != 2
            or any(p["child"] for p in parents) or not any(p["status"] == "ambiguous" for p in parents)
            or any(c["child"] != child or c["status"] != "distinguished" or c["possible"] != [proof["origin"]]
                   or c["parents"] != proof["parents"] for c in confirmations)
            or len({c["group"] for c in confirmations}) != 2
            or {p["group"] for p in parents} & {c["group"] for c in confirmations}):
        raise ValueError("A refined role lacks its original ambiguity and two independent confirmations")


def control_report(steps):
    """Count dispatches once per receipt. Validation and passive observations never earn adoption."""
    seen, grants, retired = {}, {}, set()
    attempts, withdrawals, opportunities = [], [], []
    pending = {}
    seen_events = set()
    for step in steps:
        evidence = step.get("control_evidence")
        if not evidence:
            continue
        ref = step["event"]
        if ref in seen_events:
            raise ValueError("Duplicate control event")
        seen_events.add(ref)
        offered = {}
        for row in evidence.get("opportunities", ()):
            grant = row["grant"]
            source = grants.get(grant)
            if (not source or grant in retired or grant in offered or source["event"] == ref
                    or (row["selected"] or row["eligible"]) and not row["ready"] or not row["questions"]
                    or row["eligible"] != bool(row["eligible_questions"])
                    or not set(row["eligible_questions"]) <= set(row["questions"])
                    or (row["scope"], row["action"], row["owner"]) !=
                       (source["scope"], source["action"], source["owner"])):
                raise ValueError("A revisit has no matching live grant")
            offered[grant] = dict(row, event=ref, confirmed=False)
            opportunities.append(offered[grant])
        settled = set()
        for row in evidence["controls"]:
            if row["scope"] in settled:
                raise ValueError("A control scope was settled twice on one receipt")
            settled.add(row["scope"])
            proof = row.get("refinement")
            if proof:
                check_role_sources(proof, seen)
            issued, grant = row["issued"], row["grant"]
            record = dict(event=ref, **row)
            attempts.append(record)
            if issued:
                if (issued in grants or grant or row["status"] != "supported" or row["conflict"]
                        or not row["outside"] or not row["group"] or row["controlled"]):
                    raise ValueError("Invalid or duplicated grant in control lineage")
                grants[issued] = record
            if not grant:
                continue
            source = grants.get(grant)
            if (not source or grant in retired or source["event"] == ref or row["grant_event"] != source["event"]
                    or (row["scope"], row["action"], row["owner"]) !=
                       (source["scope"], source["action"], source["owner"])
                    or (source.get("refinement") or {}).get("child") != (proof or {}).get("child")):
                raise ValueError("A control use changed the issuing intervention or definition")
            if "opportunities" in evidence:
                opportunity = offered.get(grant)
                if (not opportunity or not opportunity["ready"] or row["selected"] != opportunity["selected"]
                        or row["question"] not in opportunity["questions"] or row["controlled"] != row["selected"]):
                    raise ValueError("A paid use changed its live selection")
                opportunity["confirmed"] = True
            independent = (
                row["controlled"] and row["selected"] and row["verified"] and source["verified"] and bool(row["group"])
                and row["outside"] and row["group"] != source["group"] and not row["conflict"]
                and ("opportunities" not in evidence or row["question"] in offered[grant]["eligible_questions"]))
            record["independent_adoption"] = (
                independent and row["status"] == "supported" and all(k == "supported" for k in row["ports"]))
            record["independent_refutation"] = independent and row["status"] == "refuted"
            request = evidence.get("goal_request")
            if request and request["purpose"] == "control" and request["reader"] == row["question"]:
                if (request["grant"] != grant or request["link"]["event"] != ref or not row["controlled"]
                        or request["link"]["scope"] != row["scope"] or request["id"] in pending):
                    raise ValueError("Goal payment changed the adopted authority")
                if request["edges"]:
                    pending[request["id"]] = (record, record["independent_adoption"] and request["valid"])
                    record["independent_adoption"] = False
                    record["goal_outcome"] = "awaiting_successor"
            if row["withdrawn"]:
                if grant != row["withdrawn"] or row["status"] != "refuted":
                    raise ValueError("Wrong grant withdrawn on a control refutation")
                retired.add(grant)
                withdrawals.append(dict(event=ref, grant=grant, scope=row["scope"], shared=False))
        if any(r["selected"] and not r["confirmed"] for r in offered.values()):
            raise ValueError("A selected authorization has no settlement")
        for w in evidence.get("object_retirements", ()):
            grant = w["grant"]
            if grant in retired or grant not in grants or grants[grant]["scope"] != w["scope"] or not w["lost"]:
                raise ValueError("Invalid object dependency retirement")
            retired.add(grant)
            withdrawals.append(dict(event=ref, shared=True, **w))
        for w in evidence["withdrawals"]:
            grant = w["withdrawal"]["grant"]
            if (grant in retired or grant not in grants or grants[grant]["scope"] != w["scope"]
                    or w["withdrawal"]["event"] != ref):
                raise ValueError("Unlinked shared withdrawal")
            retired.add(grant)
            withdrawals.append(dict(event=ref, grant=grant, scope=w["scope"], shared=True))
        payment = evidence.get("goal_payment")
        if payment:
            stopped = set()
            for resolution in payment["resolutions"]:
                key = resolution["request"]
                if key not in pending or payment["event"] != ref:
                    raise ValueError("Successor has no original paid adoption")
                record, eligible = pending.pop(key)
                grant = record["grant"]
                if (record["event"] != resolution["event"] or record["event"] == ref
                        or grant != resolution["grant"] or record["scope"] != resolution["scope"]
                        or record["question"] != resolution["reader"]
                        or resolution["stop"] != (payment["result"] == "refuted")):
                    raise ValueError("Successor changed the control lineage")
                record["goal_outcome"] = payment["result"]
                record["goal_event"] = ref
                independent = eligible and resolution["independent"] and grant not in retired
                record["independent_adoption"] = independent and payment["result"] == "supported"
                record["independent_refutation"] = independent and resolution["stop"]
                if resolution["stop"] and grant not in retired and grant not in stopped:
                    stopped.add(grant)
                    withdrawals.append(dict(event=ref, grant=grant, scope=record["scope"], shared=False,
                                            successor_of=record["event"]))
            retired.update(stopped)
        for role in evidence["roles"]:
            seen[ref, role["binding"]] = role
    adopted = [r for r in attempts if r.get("independent_adoption")]
    return dict(scope_receipts=len(attempts), grants=len(grants),
                active_reencounters=len(opportunities),
                ready_reencounters=sum(r["ready"] for r in opportunities),
                eligible_reencounters=sum(r["eligible"] for r in opportunities),
                grants_without_reencounter=len(set(grants)-{r["grant"] for r in opportunities}),
                confirmed_reencounters=sum(r["confirmed"] for r in opportunities), opportunities=opportunities,
                selected_adoptions=sum(bool(r["grant"]) and r["controlled"] for r in attempts),
                independently_supported=len(adopted),
                independently_refuted=sum(bool(r.get("independent_refutation")) for r in attempts),
                unread_adoptions=sum(bool(r["grant"]) and r["controlled"] and r["status"] == "unread" for r in attempts),
                refined_role_adoptions=sum("refinement" in r for r in adopted),
                receipts=attempts, withdrawals=withdrawals)
