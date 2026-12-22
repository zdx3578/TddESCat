"""Reconstruct complete alternative effect proofs using the pre-action ledger."""

from collections import defaultdict


def joint_effect_proof(query):
    return (query.get("joint_effect_proof") is True
            or (query.get("expression") or {}).get("joint_output") is not None)


def frozen_effect_primary(decision, declarations):
    adopted = decision.get("adopted_proofs", ())
    if (len(adopted) <= 1 or any(p["kind"] != "effect" for p in adopted)
            or len({(p["question"], p["consumer"]) for p in adopted}) != 1):
        return None
    ordered = sorted(adopted, key=lambda proof: proof["query_ref"])
    refs = [proof["query_ref"] for proof in ordered]
    if len(set(refs)) != len(refs):
        raise ValueError("A control use repeats a required effect query")
    selected = [declarations[ref] for ref in refs]
    versions = {q["definition_version"] for q in selected}
    if len(versions) != 1 or len({q["channel"] for q in selected}) != len(selected):
        return None
    joint_ports = [i for i, q in enumerate(selected, 1) if joint_effect_proof(q)]
    events = [(ordered[i - 1].get("control_validation") or {}).get("event") for i in joint_ports]
    if any(not isinstance(event, str) for event in events) or len(set(events)) > 1:
        raise ValueError("The adopted effect ports lack one frozen joint confirmation")
    return dict(version=versions.pop(), queries=refs, joint_ports=joint_ports)


def same_effect_answer(a, b):
    identity = ("channel", "context", "window", "phase", "value", "holds", "semantics",
                "before_ref", "action", "operand")
    return all(a[k] == b[k] for k in identity)


class ConfirmationGroups(dict):
    """Versioned origin ledger. Legacy archives used event identifiers for absent groups."""

    allow_empty = False


def confirmation_groups(session):
    version = session.get("confirmation_source_version", 0)
    if type(version) is not int or version not in (0, 1, 2) or version and session.get("action_object_stability_version") != 1:
        raise ValueError("Unsupported confirmation source contract")
    if not version:
        return {}
    groups = ConfirmationGroups()
    # Interpret historical receipts under the rule in their actual build.
    groups.allow_empty = version == 1
    return groups


def source_group(groups, ref):
    return groups.get(ref) if isinstance(groups, ConfirmationGroups) else groups.get(ref, ref)


def source_assessment(groups, event, sources):
    refs = set(sources)
    group = source_group(groups, event)
    known = {source_group(groups, r) for r in refs} - {None}
    missing = sorted(r for r in refs | {event} if source_group(groups, r) is None)
    overlap = sorted(r for r in refs if r == event or group is not None and source_group(groups, r) == group)
    empty = not refs and not getattr(groups, "allow_empty", False)
    status = "overlap" if overlap else "unknown" if missing or empty else "separate"
    return dict(source_status=status, source_groups=sorted(known), source_outside=status == "separate",
                missing_sources=missing, overlapping_sources=overlap)


def outside_confirmation_sources(groups, event, sources):
    group = source_group(groups, event)
    if group is None:
        return False
    seen = False
    for ref in sources:
        if ref == event or source_group(groups, ref) in (None, group):
            return False
        seen = True
    return seen or getattr(groups, "allow_empty", False)


def record_confirmation_group(groups, event, decision, check, receipt):
    ref = event["event_id"]
    repeated = check.get("repeat_confirmation")
    plan = decision.get("repeat_confirmation")
    expected = ref if plan is None else plan["group"]
    if (repeated is not None and repeated["origin"] != expected) or (plan is not None and repeated is None):
        raise ValueError("Control validation changed its original confirmation group")
    if plan is not None and (expected not in groups or groups[expected] != expected
                             or plan.get("before_ref") != event["before_ref"]
                             or plan.get("action") != event["action"] or receipt(expected)[0]["action"] != event["action"]):
        raise ValueError("Control validation changed its original confirmation group")
    if isinstance(groups, ConfirmationGroups):
        expected = expected if repeated is not None else None
        for field in ("coverage", "public_relation_feedback"):
            reading = check.get(field)
            if reading is not None and reading.get("confirmation_group") != expected:
                raise ValueError("Inconsistent confirmation group across receipt readers")
    groups[ref] = expected


def alternate_validation(query, ledger, groups):
    if (query.get("guard") != "proven" or query["holds"] is not True
            or not query.get("qualification_origin") or query.get("output_revalidation")):
        return None
    row = ledger.get((query["definition"], query["qualification"]))
    if (not row or row["status"] != "supported" or not row.get("control_validation")
            or joint_effect_proof(query) and not row.get("joint")):
        return None
    source = row["control_validation"]["event"]
    training = query["reads"][:query["qualification_origin"]["read_count"]]
    return source if outside_confirmation_sources(groups, source, training) else None


def frozen_effect_alternatives(decision, queries, ledger, groups, *, preserve_joint_ports=False,
                               include_planned_control=False):
    adopted = decision.get("adopted_proofs", ())
    if not adopted:
        return []
    use = adopted[0]
    consumer = use["consumer"]
    if consumer != "base" and not (include_planned_control and consumer in ("program", "public_goal")):
        return []
    if any(p["kind"] != "effect" or (p["consumer"], p["question"]) != (consumer, use["question"]) for p in adopted):
        return []
    selected = [queries[ref] for ref in sorted(p["query_ref"] for p in adopted)]
    if any(not q.get("qualification_origin") for q in selected):
        return []
    original = {q["definition_version"] for q in selected}
    channels = {q["channel"] for q in selected}
    if len(original) != 1 or len(channels) != len(selected):
        return []
    required_joint = {i for i, q in enumerate(selected) if joint_effect_proof(q)}
    versions = defaultdict(list)
    for q in queries.values():
        if q["definition_version"] not in original:
            versions[q["definition_version"]].append(q)
    bases = []
    for version, rows in sorted(versions.items()):
        if {q["channel"] for q in rows} != channels:
            continue
        if preserve_joint_ports:
            joint_channels = {q["channel"] for q in rows if joint_effect_proof(q)}
            joint_ports = [i for i, q in enumerate(selected) if q["channel"] in joint_channels]
            if not required_joint.issubset(joint_ports):
                continue
        else:
            joint_ports = range(len(selected)) if any(map(joint_effect_proof, rows)) else ()
        qualified = {q["query_ref"]: alternate_validation(q, ledger, groups) for q in rows}
        ports = [sorted(q["query_ref"] for q in rows if qualified[q["query_ref"]] is not None
                        and same_effect_answer(p, q)
                        and (not preserve_joint_ports or i not in joint_ports or joint_effect_proof(q)))
                 for i, p in enumerate(selected)]
        if not all(ports):
            continue
        if joint_ports:
            common = set.intersection(*({qualified[ref] for ref in ports[i]} for i in joint_ports))
            if not common:
                continue
            for i in joint_ports:
                ports[i] = [ref for ref in ports[i] if qualified[ref] in common]
        basis = dict(version=version, joint=bool(joint_ports), ports=ports)
        if preserve_joint_ports:
            basis["joint_ports"] = [i + 1 for i in joint_ports]
        bases.append(basis)
    return bases


def effect_basis_witnesses(alternatives, declarations, selected, proof, companions, *, primary=None):
    if not selected:
        return []
    original = [declarations[ref] for ref in selected]
    bases = [dict(version=original[0]["definition_version"], joint=any(map(joint_effect_proof, original)),
                  ports=[[proof(q), *map(proof, companions(q))] for q in original])]
    if primary is not None:
        bases[0]["joint_ports"] = primary["joint_ports"]
    for basis in alternatives:
        if len(basis["ports"]) != len(selected) or any(not port for port in basis["ports"]):
            raise ValueError("An alternative control proof lost a required port")
        try:
            ports = [[proof(declarations[ref]) for ref in port] for port in basis["ports"]]
        except KeyError as error:
            raise ValueError("An alternative control proof used an undeclared port") from error
        witness = dict(version=basis["version"], joint=basis["joint"], ports=ports)
        if "joint_ports" in basis:
            witness["joint_ports"] = basis["joint_ports"]
        bases.append(witness)
    return bases


def surviving_effect_basis(origin, ledger, read):
    verified = True
    for basis in origin["control_bases"]:
        ready = []
        joint_ports = {i - 1 for i in basis.get(
            "joint_ports", range(1, len(basis["ports"]) + 1) if basis["joint"] else ())}
        for i, port in enumerate(basis["ports"]):
            options = []
            for witness in port:
                row = ledger.get((witness["definition"], witness["qualification"]))
                result, checked = read(witness)
                verified &= checked
                if result is not None and (i not in joint_ports or row and row.get("joint")):
                    options.append(result)
            ready.append(options)
        if not all(ready):
            continue
        if joint_ports:
            common = set.intersection(*({r["event"] for r in ready[i]} for i in joint_ports)) - {None}
            if not common:
                continue
            source = min(common)
            for i in joint_ports:
                ready[i] = [r for r in ready[i] if r["event"] == source]
        survivors = [port[0] for port in ready]
        return dict(survivors[origin["control_lane"] - 1],
                    basis=dict(version=basis["version"], queries=[r["query"] for r in survivors])), verified
    return None, verified
