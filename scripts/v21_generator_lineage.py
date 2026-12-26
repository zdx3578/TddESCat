"""Rebuild the parent and its transfer from the committed prefix, without Julia selection state."""
from scripts.v19_method_order import generator_body
from scripts.v20_target_audit import require
from tests.bench.v14_computation_process import canonical, digest


def unique(values):
    return list(dict.fromkeys(values))


def original():
    body = generator_body()
    return dict(generator=dict(body=body, definition=digest(body)), claims=[], reads=[], groups=[])


def publication_order(current, ledger, claim, offer, proof, ref, event, sequence, uid, definition):
    """Only an earlier output can justify a later revision. Reconstruct using full source names."""
    parent = current["generator"]["definition"]
    previous = ledger["adopt/" + current["claims"][-1]]["sequence"] if current["claims"] else 0
    draft, issue, trial = offer["source_sequence"], claim["sequence"], proof["source_sequence"]
    proposal = offer["discovery"]["generator"]["proposal"]
    witness = proof["discovery"]["generator"]
    transfer = witness["transfer"]
    protected = {uid, claim["record"], ref, claim["claimed"], event}
    return (all(type(t) is int for t in (previous, draft, issue, trial, sequence))
            and 0 <= previous <= draft and 0 < draft < issue < trial < sequence
            and uid == claim["id"] == proposal["id"] == transfer["claim"]["id"]
            and canonical(claim) == canonical(transfer["claim"])
            and proposal["parent"] == parent == witness["parent"]
            and definition == proposal["child"]["definition"] != parent
            and len(protected) == 5 and protected.isdisjoint(claim["reads"])
            and {ref, event}.isdisjoint(transfer["target"]["reads"]))


def active_lineage(ledger, invalid, load):
    current = original()
    commits = []
    for key, row in ledger.items():
        if key.startswith("adopt/"):
            require(key == "adopt/" + row["id"] and type(row["sequence"]) is int,
                    "Generator adoption key or receipt changed")
            commits.append(row)
    commits.sort(key=lambda r: (r["sequence"], r["id"]))
    for row in commits:
        if (row["status"] != "adopted" or not invalid.isdisjoint(row["reads"])
                or row["ancestors"] != current["claims"] or row["parent"] != current["generator"]["definition"]):
            continue
        claim = ledger["claim/" + row["id"]]
        if claim["status"] != "comparison" or not invalid.isdisjoint(claim["reads"]):
            continue
        source, proof = load(claim["record"]), load(row["record"])
        require(publication_order(current, ledger, claim, source, proof, row["record"], row["claimed"],
                                  row["sequence"], row["id"], row["definition"]),
                "Generator adoption depends on an uncommitted output")
        child = source["discovery"]["generator"]["proposal"]["child"]
        current = dict(generator=child, claims=current["claims"]+[row["id"]], reads=row["reads"], groups=row["groups"])
    return current


def active_material(active):
    return dict(generator=active["generator"], claims=active["claims"])


def parent_from_records(certificate, previous):
    """Recover transitive target groups when walking the diagnosis chain before ledger validation."""
    state = original()
    if certificate["version"] < 3:
        return state
    ancestors = certificate["active"]["claims"]
    require(isinstance(ancestors, list) and len(set(ancestors)) == len(ancestors), "Cyclic generator history")
    if ancestors:
        index = {}
        for ref, record in previous.items():
            cert = (record.get("discovery") or {}).get("generator") or {}
            transfer = cert.get("transfer", {})
            if transfer.get("status") == "fewer_rows":
                index.setdefault(transfer["claim"]["id"], (ref, transfer))
        for uid in ancestors:
            require(uid in index, "Missing earlier transfer")
            ref, transfer = index[uid]
            claim = transfer["claim"]
            proposal = previous[claim["record"]]["discovery"]["generator"]["proposal"]
            require(proposal["id"] == uid and proposal["parent"] == state["generator"]["definition"]
                    and proposal["ancestors"] == state["claims"], "Broken generator ancestry")
            state = successor(state, claim, proposal, ref, transfer)
    require(canonical(active_material(state)) == canonical(certificate["active"]), "Unproved active definition")
    return state


def successor(parent, claim, proposal, ref, transfer):
    target = transfer["target"]
    reads = unique([*parent["reads"], *claim["reads"], claim["id"], claim["record"], ref,
                    target["id"], target["owner"], *target["reads"], *target["groups"]])
    groups = set(parent["groups"]) | set(target["groups"])
    for root in proposal["roots"]:
        groups.update(root["groups"])
    return dict(generator=proposal["child"], claims=parent["claims"]+[claim["id"]], reads=reads, groups=sorted(groups))


def target_for(proposal, active, record, groups, invalid):
    excluded = set(active["groups"])
    for root in proposal["roots"]:
        excluded.update(root["groups"])
    parent = active["generator"]["body"]
    child = proposal["child"]["body"]
    for row in record["interventions"]:
        for source in (row.get("discovery") or {}).get("sources", ()):
            m = source["material"]
            require(digest(m) == source["definition"], "Modified transfer input")
            if ("receipt" not in m or "role_cover" in m["receipt"]
                    or m["family"] not in ("numeric_guard", "count_decoder")):
                continue
            rows = [r["columns"] for r in m["proof"]["requirements"]]
            if (not 2 <= len(rows) <= 64 or any(not r or sorted(set(r)) != r or
                                               any(type(i) is not int or i <= 0 for i in r) for r in rows)):
                continue
            refs = unique([m["event"], *m["reads"]])
            roots = {groups.get(r) for r in refs}
            uid = source["definition"]
            owner = f"discovery-source/{m['family']}/{uid}"
            if (None in roots or roots & excluded or not invalid.isdisjoint([*roots, uid, owner, *refs])):
                continue
            kinds = {frozenset(r) for r in rows}
            if not ((parent["solver"] == "original" and len(kinds) < len(rows)) or
                    (child["rule"]["version"] == 1 and any(a < b for a in kinds for b in kinds))):
                continue
            target = dict(id=uid, owner=owner, reads=refs, groups=sorted(roots))
            return target, m["proof"]


def verify_lower_arm(arm, program, reference):
    from scripts.v14_public_validation import minimal_distinction_cover

    rows = [tuple(r["columns"]) for r in reference["requirements"]]
    sources = [r["source"] for r in reference["requirements"]]
    raw = minimal_distinction_cover(rows, sources)
    require(canonical(raw) == canonical(reference), "Unverified lower target")
    call = arm["call"]
    body = program["body"]
    if body["solver"] == "original":
        supplied = len(rows)
        proof = dict(mode="original", rows=supplied, answer=raw)
        timing = ("elapsed_ns",)
    else:
        copies = body["rule"].get("scope") == "equal_rows"
        reduced = sorted((r for r in set(rows) if copies or not any(set(t) < set(r) for t in rows)),
                         key=lambda r: (len(r), r))
        recovery = [next(i for i, t in enumerate(reduced, 1) if t == r or not copies and set(t) <= set(r))
                    for r in rows]
        proof = dict(mode="learned", minima=reduced, recovery=recovery, hit=False, answer=raw)
        supplied = len(reduced)
        timing = "reduction_ns", "solve_ns", "restore_check_ns"
    prices = [arm["elapsed_ns"], arm["allocated"], *(call[k] for k in timing)]
    require(all(type(n) is int and n >= 0 for n in prices), "Invalid transfer price")
    expected = dict(generator=program["definition"], supplied=supplied, call=dict(proof, **{k: call[k] for k in timing}),
                    elapsed_ns=arm["elapsed_ns"], allocated=arm["allocated"])
    require(canonical(arm) == canonical(expected), "Wrong transfer solve, proof or recovery")
    return supplied


def verify_transfer(record, active, ledger, groups, invalid, load):
    cert = record["discovery"]["generator"]
    require(canonical(cert["active"]) == canonical(active_material(active))
            and cert["parent"] == active["generator"]["definition"], "Primary used an uncommitted parent")
    transfer = cert["transfer"]
    if record["cognition"]["open"]:
        require(transfer == dict(status="open_receipts"), "Open transfer")
        return
    for key in sorted(k for k in ledger if k.startswith("claim/")):
        claim = ledger[key]
        if claim["status"] != "comparison" or not invalid.isdisjoint(claim["reads"]):
            continue
        source = load(claim["record"])
        c = source["discovery"]["generator"]
        if c["version"] != 3 or canonical(c["active"]) != canonical(cert["active"]):
            continue
        p = c["proposal"]
        require(p["id"] == claim["id"] and source["id"] == claim["window"]
                and source["game"] == record["game"], "Detached transfer proposal")
        selected = target_for(p, active, record, groups, invalid)
        if not selected:
            continue
        target, proof = selected
        require(set(transfer) == {"claim", "target", "arms", "status"}
                and canonical(transfer["claim"]) == canonical(claim)
                and canonical(transfer["target"]) == canonical(target)
                and source["source_sequence"] < claim["sequence"] <= record["source_sequence"],
                "Changed transfer target or priority")
        programs = active["generator"], p["child"], active["generator"]
        costs = [verify_lower_arm(a, g, proof) for a, g in zip(transfer["arms"], programs, strict=True)]
        status = "fewer_rows" if costs[1] < costs[0] == costs[2] else "no_reduction"
        require(transfer["status"] == status, "Unwitnessed row saving")
        return p
    require(transfer == dict(status="no_independent_target"), "Unattested lower transfer")
