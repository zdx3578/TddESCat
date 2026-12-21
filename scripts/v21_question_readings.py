"""Independent arithmetic and missing-evidence checks for confirmed question receipts."""


def unbound_base_reason(reason):
    # The producer joins a sorted set. Arbitrary substrings or duplicated reasons
    # must not create a settlement for an unrecognised request.
    if reason == "click_role_unproved":
        return True
    parts = reason.split(",")
    return (parts == sorted(set(parts)) and "incomplete_effect_binding" in parts
            and set(parts) <= {"incomplete_effect_binding", "learned_condition_unknown"})


def count_residual(evidence, event, prior, response, groups):
    """Prove the uncovered pixels once, for count-only local interpretations.

    For this proof both endpoints must have a changed component in its entirety
    for every claimed departure or arrival. An outline that merely shrank cannot
    justify counting a disappearance. Leave other interpretations to other readers.
    """
    from tests.bench.v14_numeric_process import shape

    if (not evidence or not evidence.get("residual") or evidence.get("complete") is not True
            or evidence["alternatives"] or evidence["live_meters"] or evidence["uncertain_meters"]
            or evidence["public_delta"] or any(e["family"] != "count" for e in evidence["effects"])):
        return False
    if (evidence["action"] != event["action"] or evidence["before_ref"] != event["before_ref"]
            or evidence["event_ref"] != event["event_id"]):
        raise ValueError("Count residual belongs to a different event")
    before, after = prior["frame"][-1], response["frame"][-1]
    changed = {(x, y) for y, (a, b) in enumerate(zip(before, after, strict=True))
               for x, (u, v) in enumerate(zip(a, b, strict=True)) if u != v}
    whole = set()
    tables = []
    for index in (-1, len(response["frame"]) - 1):
        table = {}
        for color, cells in groups(index):
            if cells <= changed:
                whole.update(cells)
            table.setdefault(shape(color, cells), set()).add(cells)
        tables.append(table)
    residual = changed - whole
    if not residual or sorted(map(list, residual)) != evidence["residual"]:
        return False
    covered = set()
    for effect in evidence["effects"]:
        context = effect["context"]
        if context["domain"] != dict(exclusions=[], include_displays=False):
            return False
        template = tuple(map(tuple, context["prototype"]))
        old, new = (t.get(template, set()) for t in tables)
        delta = len(new) - len(old)
        affected = set().union(*(old ^ new))
        if (not delta or effect["values"] != [delta] or not affected <= changed
                or context["before_count"] != len(old) or context["after_count"] != len(new)
                or sorted(map(list, affected)) != effect["changed"]):
            raise ValueError("Count coverage disagrees with the original whole components")
        covered.update(affected)
    return covered == whole


def check_numeric_receipt(q, pre, row, event, scope_keys, reads):
    """Check identity in addition to compare_numeric's frozen expression and output."""
    fields = ("definition_version", "semantic_digest", "context", "qualification", "channel", "phase", "window")
    if (any(pre[k] != q[k] for k in (*fields, "before_ref", "port", "guard", "holds", "semantics", "value"))
            or any(row[k] != q[k] for k in (*fields, "definition", "query_ref"))
            or not q["reads"] or not set(q["reads"]) <= reads
            or q["before_ref"] != event["before_ref"] or row["event"] != event["event_id"]
            or q["window"] != "final" or q["phase"] != -1 or row["independent"] is not True
            or "claim-" + q["query_ref"] not in scope_keys):
        raise ValueError("Numeric question changed its frozen sources, time or identity")


def missing_count(q, row, scope):
    """A visible raw count alone cannot settle a non-display local count query."""
    if (scope["family"] != "count" or scope["source"]["include_displays"] is not False
            or row.get("observation_reason") != "local_receipt_incomplete"):
        return False
    applicable = q["guard"] == "proven" and q["holds"] is True
    negative = q["guard"] == "disproven" and q["holds"] is False and q["semantics"] == "total"
    if not (applicable or negative):
        return False
    if (row["observable"] is not False or row["joint_status"] != "unresolved"
            or row["status"] != "unknown" or row["agreement"] != "unknown"
            or row["applicability"] != ("applicable" if applicable else "inapplicable")
            or any(row[k] is not None for k in ("actual", "raw_value", "raw_effect"))):
        raise ValueError("An incomplete count receipt acquired a measurement")
    return True


def measured_base(q, row, raw):
    """A vote for the requested numeric port only. It grants no model qualification."""
    if (type(raw) is not int or type(q["value"]) is not int or q["guard"] != "proven"
            or q["holds"] is not True or row["observable"] is not True or row["observation_reason"] != "observed"
            or row["applicability"] != "applicable" or type(row["actual"]) is not int or row["actual"] != raw
            or type(row["raw_value"]) is not int or row["raw_value"] != raw
            or row["raw_effect"] is not (raw == q["value"])):
        raise ValueError("Published base output lacks its original numeric observation")
    status = "supported" if raw == q["value"] else "refuted"
    if row["agreement"] != status or row["status"] != status:
        raise ValueError("Published base output disagrees with its observed value")
    return status


def pending_concrete_effect(contract, decision, event, prediction, endpoints):
    """An unbound relation probe can certify a pending request, never its satisfaction.

    The selected relation task supplies the transition ports only to
    contracts with the same intent. A co-served question about the very
    same command must not borrow another task's endpoint readings.
    """
    from scripts.v14_public_validation import semantic_digest

    action = event["action"]
    subject = contract["subject"]
    reason = contract["reason"]
    if (contract["source"] != "relation" or reason != "test_concrete_effect" or not isinstance(subject, list)
            or len(subject) != 5 or subject[4] is not None or subject[2] != [] or not subject[3]
            or contract.get("model") is not None or set(contract) != {
                "source", "reason", "subject", "action", "question", "before_ref", "queries", "model"}):
        return None
    command = [action["id"], action.get("x", -1), action.get("y", -1)]
    domain = [reason, command, [], subject[3], [], None, None]
    key = semantic_digest(["relation", domain])
    arbitration = decision["task_arbitration"]
    offers = [p for p in arbitration["candidates"] if p["question"] == key]
    if (subject[:2] != [reason, command] or not isinstance(subject[3], list)
            or any(not isinstance(k, str) or len(k) != 64 for k in subject[3])
            or subject[3] != sorted(set(subject[3])) or contract["question"] != key
            or contract["before_ref"] != event["before_ref"] or key not in arbitration["served"]
            or contract["action"] != action or prediction["predicted_values"].get("question-" + key) != contract
            or len(offers) != 1 or offers[0]["control"] is not False or offers[0]["ready"] is not True
            or "scientific_question" in offers[0] or any(offers[0][k] != contract[k] for k in
                                                       ("source", "reason", "subject", "action"))):
        raise ValueError("Unbound relation probe differs from the paid command or frozen producer")
    task = decision.get("public_relation_task") or {}
    if task.get("intent") == reason:
        if task["action"] != action or subject[3] != sorted({r["producer"] for r in task["contracts"]}):
            return None
        ports = {q["query_ref"]: (t["key"], t["version"]) for t in task.get("transitions", ())
                 for q in t.get("query_refs", ())}
        if contract["queries"] != sorted(ports):
            raise ValueError("Unbound relation probe omitted or reassigned a transition port")
        if not ports.keys() <= endpoints.keys():
            return None
        for ref, identity in ports.items():
            if (endpoints[ref]["key"], endpoints[ref]["version"]) != identity:
                raise ValueError("Endpoint reading belongs to a different transition")
    elif contract["queries"] or any(p.get("question") == key for p in decision["adopted_proofs"]):
        return None
    return "pending", "requires_further_evidence" if contract["queries"] else "needs_observation"
