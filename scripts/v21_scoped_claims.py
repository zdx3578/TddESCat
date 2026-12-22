"""Rebuild the readers of a paid command from declarations, before consulting its check."""

from collections import defaultdict
from hashlib import sha256
import json


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                             allow_nan=False).encode()).hexdigest()


def experiments(contract):
    return contract["source"] in ("experiment", "effect_discrimination", "intervention") or any(
        key in contract for key in ("projected_distinction", "construction_probe", "repair_probe",
                                    "role_binding_probe", "residual_omission_probe", "spatial_probe"))


def selected_paths(query):
    """Only the head and actually traversed ancestor proofs can justify a read."""
    reads = query.get("output_reads", ())
    origin = query.get("qualification_origin")
    if not reads or origin is None:
        return
    actual = {r["definition"] for r in reads}
    yield reads[0]["definition"], origin["evidence"], origin["question"]
    for source in origin.get("ancestor_evidence", ()):
        if source["definition"] in actual:
            yield source["definition"], source["evidence"], source["question"]


def dispatch_uses(decision, *, publication=None):
    """Enumerate obligations independently of the reported lineage and of the response."""
    uses, services = {}, {}
    selected = {q["query_ref"]: q for q in decision.get("effect_declarations", ())
                if q.get("qualification_origin") and q.get("output_reads")}
    adopted = {p["question"] for p in decision["adopted_proofs"] if p.get("kind") == "effect"}
    requested = defaultdict(set)
    for c in decision["question_contracts"]:
        if c["action"] != decision["action"] or c["before_ref"] != decision["before_ref"]:
            raise ValueError("Use changed the dispatched command or predecessor")
        control = c.get("control_use")
        if c["question"] in services:
            raise ValueError("Duplicate scoped service")
        roles = ["service"]
        if c["queries"]:
            roles.append("accompanying")
        if experiments(c):
            roles.append("experiment")
        if control and control["grant"] is None:
            roles.append("control_validation")
        if c["question"] in adopted or control and control["grant"] is not None:
            roles.append("control")
        services[c["question"]] = dict(reader=c["question"], roles=roles, queries=len(c["queries"]),
                                       target=control["scope"] if control else None)
        for query in selected.keys() & set(c["queries"]) if selected else ():
            requested[query].add(("accompanying", c["question"], None))
            if experiments(c):
                requested[query].add(("experiment", c["question"], None))
            if control and any(p["query"] == query for p in control["ports"]):
                role = "control" if control["grant"] is not None else "control_validation"
                requested[query].add((role, c["question"], control["scope"]))
    if adopted - services.keys():
        raise ValueError("Unserved control proof")
    for p in decision["adopted_proofs"]:
        if p.get("kind") != "effect" or p["query_ref"] not in selected:
            continue
        controls = [c["control_use"] for c in decision["question_contracts"]
                    if c["question"] == p["question"] and "control_use" in c]
        requested[p["query_ref"]].add(("control", p["question"], controls[0]["scope"] if controls else None))

    for ref, q in selected.items():
        if q["before_ref"] != decision["before_ref"] or q["action"] != decision["action"]:
            raise ValueError("Scoped claim escaped its frozen input")
        audiences = requested[ref] | {("prediction", "effect", None)}
        for definition, proof, question in set(selected_paths(q)):
            readers = audiences.copy()
            if question is not None and publication is not None:
                from scripts.v14_public_validation import construction_method_ids

                published = publication(definition, proof, question)
                readers.update(("method_evaluation", method, None) for method in construction_method_ids(published))
            for purpose, reader, target in readers:
                scope = digest([q["definition"], q["definition_version"], q["qualification"], q["action"],
                                q["window"], q["phase"], q["port"], q["semantics"], purpose, reader, target])
                key = digest([ref, definition, proof, question, scope])
                row = dict(id=key, query=ref, definition=definition, proof=proof, question=question,
                           version=q["definition_version"], scope=scope, purpose=purpose, reader=reader, target=target)
                if uses.setdefault(key, row) != row:
                    raise ValueError("Inconsistent scoped reader")
    return dict(services=[services[k] for k in sorted(services)], constructed=[uses[k] for k in sorted(uses)])


def checked_dispatch_uses(session, decision, event, read_dispatch):
    version = session.get("scoped_use_version", 0)
    if type(version) is not int or version not in (0, 1) or type(decision.get("scoped_use_version", 0)) is not int:
        raise ValueError("Unknown scoped use protocol")
    if decision.get("scoped_use_version", 0) != version:
        raise ValueError("Dispatch lost its scoped use protocol")
    if not version:
        if "scoped_uses" in decision:
            raise ValueError("Unversioned scoped obligations")
        return None
    if (event["action"], event["before_ref"]) != (decision["action"], decision["before_ref"]):
        raise ValueError("Dispatch changed its original receipt")
    typed = any(q.get("output_reads") and q.get("qualification_origin")
                for q in decision.get("effect_declarations", ()))
    publication = read_dispatch(event) if typed else None
    if typed and publication is None:
        raise ValueError("Missing pre-action construction evidence")
    expected = dispatch_uses(decision, publication=publication)
    if decision.get("scoped_uses") != expected:
        raise ValueError("Dispatch omitted, duplicated or substituted a proof, purpose or reader")
    return expected
