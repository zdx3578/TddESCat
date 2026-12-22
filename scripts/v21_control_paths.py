"""Reconstruct V21 complete control supports from independently checked readers."""

from scripts.v14_effect_alternatives import ConfirmationGroups, outside_confirmation_sources

def spatial_replication_basis(use, receipt):
    """Recover the entire connected chain using only pre-action public records."""
    from scripts.v14_public_validation import transition_condition_continuous

    d = use["definition"]
    t = d["target"]
    if (d["owner"] != "spatial" or d["ports"] or t["orientations"] or not t["role"]
            or t["orientation"] is not None or d["action"]["id"] in (0, 6, 7)
            or t["destination"] == t["binding"]["point"]):
        return []
    chain = []
    ref = use["before_ref"]
    while ref is not None:
        row, response = receipt(ref)
        if row["event_id"] != ref or row["completion"] != "confirmed" or row["action"]["id"] == 7:
            return []
        if chain:
            after, observed = chain[-1]
            if (row["sequence"] >= after["sequence"] or observed["state"] != "NOT_FINISHED"
                    or not transition_condition_continuous(after, response, observed)
                    or any(list(map(len, f)) != list(map(len, response["frame"][-1])) for f in observed["frame"])):
                return []
        elif row["sequence"] != use["cutoff"]:
            return []
        chain.append((row, response))
        if row["action"]["id"] == 0:
            refs = sorted(r["event_id"] for r, _ in chain)
            return refs if len(refs) >= 3 and set(use["training"]) <= set(refs) else []
        ref = row["before_ref"]
    return []


def source_paths(groups, ref, uses):
    """Every origin, including a boundary, stays attached to its own alias."""
    if not isinstance(groups, ConfirmationGroups) or not uses:
        raise ValueError("Control paths require a nonempty audience and explicit confirmation origins")
    alternatives = {"ordinary": [u["training"] for u in uses]}
    if all(u.get("replication") and groups.get(u["replication"]["boundary"]) is None
           and set(u["training"]) <= set(u.get("replication_basis", u["training"]))
           and sorted([u["replication"]["boundary"], *u["replication"]["reads"]]) == u.get("replication_basis", u["training"])
           for u in uses):
        alternatives["replication"] = [u["replication"]["reads"] for u in uses]
    return {mode: inputs for mode, inputs in alternatives.items()
            if all(row and outside_confirmation_sources(groups, ref, row) for row in inputs)}


def control_proof_paths(uses, objects, event, groups, stability):
    """One source rule must work for every alias. Never mix partial derivations."""
    from tests.bench.v14_computation_process import digest

    first, ref = uses[0], event["event_id"]
    questions = [u["question"] for u in uses]
    if (questions != sorted(set(questions)) or len(objects) != len(questions)
            or any(u["grant"] != first["grant"] or u["scope"] != first["scope"] for u in uses)):
        raise ValueError("Control proof changed its frozen audience")
    if None in objects:
        return []
    required = {ref, event["response_blob"], first["before_ref"]}
    for port in first["definition"]["ports"]:
        required.add(port["definition_version" if port["kind"] == "effect" else "version"])
    grant = first["grant"]
    if grant:
        if (groups.get(grant["event"]) != grant["group"]
                or not outside_confirmation_sources(groups, ref, [grant["event"]])):
            return []
        required.update((grant["event"], grant["id"]))
    for read in stability:
        if read["question"] in questions:
            if read["event"] != ref or read["group"] != groups.get(ref):
                raise ValueError("Detached control stability group")
            if not read["source_outside"] or read["result"] != "supported" or read["missing"]:
                return []
    if any(u.get("object_requirement") != first.get("object_requirement") for u in uses):
        required.update(*objects)

    # checked_replication reconstructed each transition from its public frame
    # pairs. Its boundary is kept in the proof, excluded from the motion votes.
    paths = []
    for mode, inputs in source_paths(groups, ref, uses).items():
        if mode != "replication" and "meter_motion" in first["definition"]["target"]:
            continue
        for u, source, obj in zip(uses, inputs, objects, strict=True):
            replication = digest(u["replication"]) if mode == "replication" else None
            training = u["replication_basis"] if replication else u["training"]
            reads = required.union(training, obj, {groups[ref]}, (groups[r] for r in source))
            if replication:
                reads.add(replication)
            paths.append(dict(mode=mode, question=u["question"], sources=sorted(source),
                              replication=replication, reads=sorted(reads)))
    return paths
