"""Link already audited scoped control uses to the exact grant and, if present, refined role."""

from collections import Counter


def control_step(event, decision, answers, uses, withdrawals):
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
    return dict(roles=roles, controls=controls, withdrawals=withdrawals)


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
    attempts, withdrawals = [], []
    for step in steps:
        evidence = step.get("control_evidence")
        if not evidence:
            continue
        ref = step["event"]
        for row in evidence["controls"]:
            proof = row.get("refinement")
            if proof:
                check_role_sources(proof, seen)
            issued, grant = row["issued"], row["grant"]
            record = dict(event=ref, **row)
            attempts.append(record)
            if issued:
                if (issued in grants or grant or row["status"] != "supported" or row["conflict"]
                        or not row["outside"] or row["controlled"]):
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
            record["independent_adoption"] = (
                row["controlled"] and row["selected"] and row["verified"] and source["verified"]
                and row["outside"] and row["group"] != source["group"] and not row["conflict"]
                and row["status"] == "supported" and all(k == "supported" for k in row["ports"]))
            if row["withdrawn"]:
                if grant != row["withdrawn"] or row["status"] != "refuted":
                    raise ValueError("Wrong grant withdrawn on a control refutation")
                retired.add(grant)
                withdrawals.append(dict(event=ref, grant=grant, scope=row["scope"], shared=False))
        for w in evidence["withdrawals"]:
            grant = w["withdrawal"]["grant"]
            if (grant in retired or grant not in grants or grants[grant]["scope"] != w["scope"]
                    or w["withdrawal"]["event"] != ref):
                raise ValueError("Unlinked shared withdrawal")
            retired.add(grant)
            withdrawals.append(dict(event=ref, grant=grant, scope=w["scope"], shared=True))
        for role in evidence["roles"]:
            seen[ref, role["binding"]] = role
    adopted = [r for r in attempts if r.get("independent_adoption")]
    return dict(scope_receipts=len(attempts), grants=len(grants),
                selected_adoptions=sum(bool(r["grant"]) and r["controlled"] for r in attempts),
                independently_supported=len(adopted),
                refined_role_adoptions=sum("refinement" in r for r in adopted),
                receipts=attempts, withdrawals=withdrawals)
