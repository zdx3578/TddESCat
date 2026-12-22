"""Reconstruct the first singleton supplied to the numerical reader, then bind its live parent."""

from scripts.v14_public_prefix import receipt_boundary
from scripts.v19_discovery import checked_discovery_sources
from scripts.v20_target_audit import require
from scripts.v21_cover_readers import _parent_reads, _pool, _program, _timed
from scripts.v21_generator_lineage import active_lineage, active_material
from tests.bench.v14_computation_process import canonical, digest


def check_guard_budget(execution, session):
    if "receipt_guard_version" not in session:
        return
    budget = execution.get("max_ordinary_actions")
    version = session["receipt_guard_version"]
    active = (session["frozen"] is False and execution.get("frozen_evaluation", False) is False
              and type(budget) is int and budget > 0)
    require(type(version) is int and version == int(active), "Changed receipt guard budget")
    if "reader_derivation_version" in session:
        route = session["reader_derivation_version"]
        require(type(route) is int and route == version, "Changed fold search budget")


def first_guard(before, after):
    """Use all paid edits, in x/y order. Earlier joint covers take precedence over later singletons."""
    previous = before["frame"][-1]
    for phase, current in enumerate(after["frame"], 1):
        if list(map(len, previous)) != list(map(len, current)):
            return None
        edits = []
        for y, (a, b) in enumerate(zip(previous, current, strict=True)):
            edits.extend((x, y, s, t) for x, (s, t) in enumerate(zip(a, b, strict=True)) if s != t)
            if len(edits) > 64:
                break
        previous = current
        if not 2 <= len(edits) <= 64:
            continue
        edits.sort()
        for i, r in enumerate(edits, 1):
            others = [(j, t) for j, t in enumerate(edits, 1) if t[2] == r[2] and t[3] != r[3]]
            if not others:
                continue
            cols = [k for k in (0, 1) if all(r[k] != t[k] for _, t in others)]
            if len(others) < 2 or not cols:
                return None
            width = cols[0]
            return dict(phase=phase, anchor=i, fields=["xy"[width]]), [j for j, _ in others]
    return None


def request(session, decision, check, event, before, after):
    v = session.get("receipt_guard_version", 0)
    require(type(v) is int and v in (0, 1) and type(decision.get("receipt_guard_version", 0)) is int
            and decision.get("receipt_guard_version", 0) == v
            and (not v or (not session["frozen"] and session.get("cover_reader_version") == 1
                           and session.get("recursive_discovery_version") == 7)),
            "Changed receipt guard protocol")
    report = check.get("receipt_guard")
    require("receipt_guard" not in check or isinstance(report, dict), "Null guard delivery")
    materials = [s["material"] for s in check.get("discovery_sources", ())
                 if s["material"]["family"] == "numeric_guard"]
    # A solver trace already produced by a different request owns that family.
    query = None
    if (v and "isolated_probe" not in decision and all("receipt" in m for m in materials)
            and receipt_boundary(event, before, after) == "continuous"):
        query = first_guard(before, after)
    if not query:
        require(report is None, "Unexpected guard projection")
        return None
    receipt, indices = query
    require(len(materials) == 1, "Missing numerical guard on an observable conflict")
    m, = materials
    require(m["receipt"] == receipt and m["event"] == event["event_id"] and m["reads"] == [event["before_ref"]]
            and [r["source"] for r in m["proof"]["requirements"]] == indices
            and all(r["columns"] == [1] for r in m["proof"]["requirements"])
            and m["proof"]["deletion"] == [dict(source=indices[0], column=1)],
            "Numerical guard detached from the first paid conflict")
    target = digest(m)
    if report is not None:
        require(checked_discovery_sources([m], ()) == [target] and report["target"] == target
                and report["version"] == 1 and report["rows"] == len(indices)
                and report["witness"] == indices[0] and report["supplied"] == 1,
                "Lost original guard or private witness")
    return dict(event=m["event"], before=m["reads"][0], sequence=event["sequence"], target=target,
                rows=len(indices), witness=indices[0], report=report)


def program_for(parent):
    reader = _program(parent)
    rules = [dict(operation=op, kind=rule["kind"], method=rule["method"], index=1)
             for op, rule in zip(("covered", "lost_on_deletion"), reader["body"]["rules"], strict=True)]
    return dict(version=1, domain="sufficient_singletons", reader=reader["definition"], rules=rules)


def expected(q, ledger, invalid, groups, load):
    if not any(k.startswith("fold/") for k in ledger):
        return None
    parent = active_lineage(ledger, invalid, load)
    if not parent["claims"] or not invalid.isdisjoint(_parent_reads(parent)):
        return None
    claim, proof = _pool(digest(active_material(parent)), ledger, invalid)
    if not proof:
        return None
    body = program_for(parent)
    require(body["reader"] == proof["definition"] == claim["definition"] and claim["id"] == proof["id"],
            "Receipt guard lost its reader")
    method = digest(body)
    adopted = groups.get(proof["claimed"])
    a, b = groups.get(q["before"]), groups.get(q["event"])
    blocked = {*proof["groups"], adopted}
    if (None in (a, b, adopted) or a == b or not {a, b}.isdisjoint(blocked)
            or proof["sequence"] >= q["sequence"]
            or not invalid.isdisjoint({*blocked, method, proof["claimed"], q["event"], q["before"], a, b})):
        return None
    return dict(version=1, claim=proof["id"], record=proof["record"], claimed=proof["claimed"],
                sequence=proof["sequence"], reader=body["reader"], method=method, rows=q["rows"],
                witness=q["witness"], supplied=1, target=q["target"])


def verify_receipt(q, ledger, invalid, groups, load):
    delivery = expected(q, ledger, invalid, groups, load)
    actual = q["report"]
    if not delivery:
        require(actual is None, "Unadopted, overlapping or withdrawn receipt guard")
        return None
    require(actual and canonical(_timed(actual)) == canonical(delivery), "Missing or changed learned guard")
    return dict(actual, event=q["event"], before=q["before"], used_at=q["sequence"],
                groups=[groups[q["before"]], groups[q["event"]]])


def audit(public, head, queries, groups):
    """Bind checks at first ingestion, before publication of the window containing that result."""
    import json
    from functools import lru_cache
    from scripts.v14_public_prefix import public_blob
    from scripts.v21_generator_ledger import logical_ledger, read_state

    @lru_cache(maxsize=12)
    def blob(ref):
        return public_blob(public, ref)

    def load(ref):
        return json.loads(blob(ref))

    pending = {q["event"]: q for q in queries}
    require(len(pending) == len(queries), "Repeated guard request")
    cursor = head
    seen = set()
    paid = []
    while pending:
        require(cursor and cursor not in seen, "Missing guard ingestion")
        seen.add(cursor)
        m = load(cursor)
        cursor = m["parent"]
        event = m["event"]
        if event not in pending or m["changes"]["phase"] != "source_semantics":
            continue
        # Recovery can save unfinished work twice. Select the first
        # confirmed copy, whose parent is the dispatch for this request.
        parent = load(cursor)
        if parent["changes"]["phase"] != "dispatch":
            continue
        q = pending.pop(event)
        require(parent["event"] == q["before"] and parent["sequence"] < q["sequence"] == m["sequence"]
                and "generator_revision" not in m, "Changed guard dispatch boundary")
        ledger, invalid, live = read_state(m["graph"], blob)
        original, _, _ = read_state(parent["graph"], blob)
        require(live and original == ledger, "Guard selected an uncommitted reader")
        proof = verify_receipt(q, logical_ledger(ledger), invalid, groups, load)
        if proof:
            paid.append(proof)
    paid.reverse()
    used, disjoint = set(), []
    for row in paid:
        if used.isdisjoint(row["groups"]):
            disjoint.append(row["event"])
            used.update(row["groups"])
    return dict(requests=len(queries), adopted_calls=len(paid), calls=paid,
                disjoint_in_order=disjoint, original_rows=sum(r["rows"] for r in paid),
                supplied=sum(r["supplied"] for r in paid), elapsed_ns=sum(r["elapsed_ns"] for r in paid),
                allocated=sum(r["allocated"] for r in paid))
