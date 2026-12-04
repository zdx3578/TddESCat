"""Reconstruct complete alternative effect proofs using the pre-action ledger."""

from collections import defaultdict


def joint_effect_proof(query):
    return bool((query.get("expression") or {}).get("joint_output"))


def same_effect_answer(a, b):
    identity = ("channel", "context", "window", "phase", "value", "holds", "semantics",
                "before_ref", "action", "operand")
    return all(a[k] == b[k] for k in identity)


def outside_confirmation_sources(groups, event, sources):
    group = groups.get(event, event)
    return event not in sources and all(groups.get(ref, ref) != group for ref in sources)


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


def frozen_effect_alternatives(decision, queries, ledger, groups):
    adopted = decision.get("adopted_proofs", ())
    if not adopted or any(p["kind"] != "effect" or p["consumer"] != "base" for p in adopted):
        return []
    selected = [queries[ref] for ref in sorted(p["query_ref"] for p in adopted)]
    if any(not q.get("qualification_origin") for q in selected):
        return []
    original = {q["definition_version"] for q in selected}
    channels = {q["channel"] for q in selected}
    if len(original) != 1 or len(channels) != len(selected):
        return []
    versions = defaultdict(list)
    for q in queries.values():
        if q["definition_version"] not in original:
            versions[q["definition_version"]].append(q)
    bases = []
    for version, rows in sorted(versions.items()):
        if {q["channel"] for q in rows} != channels:
            continue
        qualified = {q["query_ref"]: alternate_validation(q, ledger, groups) for q in rows}
        ports = [sorted(q["query_ref"] for q in rows if qualified[q["query_ref"]] is not None
                        and same_effect_answer(p, q)) for p in selected]
        if not all(ports):
            continue
        joint = any(map(joint_effect_proof, rows))
        if joint:
            common = set.intersection(*({qualified[ref] for ref in port} for port in ports))
            if not common:
                continue
            ports = [[ref for ref in port if qualified[ref] in common] for port in ports]
        bases.append(dict(version=version, joint=joint, ports=ports))
    return bases


def effect_basis_witnesses(alternatives, declarations, selected, proof, companions):
    if not alternatives:
        return []
    original = [declarations[ref] for ref in selected]
    bases = [dict(version=original[0]["definition_version"], joint=any(map(joint_effect_proof, original)),
                  ports=[[proof(q), *map(proof, companions(q))] for q in original])]
    for basis in alternatives:
        if len(basis["ports"]) != len(selected) or any(not port for port in basis["ports"]):
            raise ValueError("An alternative control proof lost a required port")
        try:
            ports = [[proof(declarations[ref]) for ref in port] for port in basis["ports"]]
        except KeyError as error:
            raise ValueError("An alternative control proof used an undeclared port") from error
        bases.append(dict(version=basis["version"], joint=basis["joint"], ports=ports))
    return bases


def surviving_effect_basis(origin, ledger, read):
    verified = True
    for basis in origin["control_bases"]:
        ready = []
        for port in basis["ports"]:
            options = []
            for witness in port:
                row = ledger.get((witness["definition"], witness["qualification"]))
                result, checked = read(witness)
                verified &= checked
                if result is not None and (not basis["joint"] or row and row.get("joint")):
                    options.append(result)
            ready.append(options)
        if not all(ready):
            continue
        if basis["joint"]:
            common = set.intersection(*({r["event"] for r in port} for port in ready)) - {None}
            if not common:
                continue
            source = min(common)
            ready = [[r for r in port if r["event"] == source] for port in ready]
        survivors = [port[0] for port in ready]
        return dict(survivors[origin["control_lane"] - 1],
                    basis=dict(version=basis["version"], queries=[r["query"] for r in survivors])), verified
    return None, verified
