"""Reconstruct the role and count inputs of each published joint output."""

from collections import defaultdict
import json

from scripts.v14_public_prefix import joint_composition_path, read_public_file
from tests.bench.v14_numeric_process import term_text, unpack_term


def joint_count_terms(expressions, operators, definitions, *, role_bound):
    """Map each expanded term to the output ports that actually read it."""
    from tests.bench.v14_program_process import required_count_terms

    terms = {}
    for port, expression in enumerate(expressions, 1):
        slot = port - 1 if role_bound else 0
        for term, spec in required_count_terms(expression["definition"], operators, definitions,
                                               expression["signature"], slot=slot).items():
            terms.setdefault(term, {})[port] = spec
    return terms


def checked_joint_ranges(terms, found):
    """Direct and streamed ranges must agree across the entire tuple."""
    if found.keys() != terms.keys():
        raise ValueError("Joint prediction omitted or added a count operand")
    if all(found[term] == {spec["whole"]} for term, owners in terms.items() for spec in owners.values()):
        return True
    if all(found[term] == set.union(*(spec["ranges"] for spec in owners.values()))
           for term, owners in terms.items()):
        return False
    raise ValueError("Joint count substituted a different execution range")


def checked_joint_count_terms(terms, links, operation, definitions):
    """Attribute by the actual slot in the term, never by identical output values."""
    from tests.bench.v14_program_process import key, verify

    found = defaultdict(set)
    by_port = defaultdict(list)
    seen = set()
    calls = []
    for link in links:
        verify(isinstance(link, dict) and set(link) == {"operation", "request", "node"}
               and link["operation"] not in seen, "Repeated or malformed joint count operation")
        seen.add(link["operation"])
        info = operation(link)
        node = info["count_query"]
        term = unpack_term(node["term"], definitions)
        verify(term in terms, "Count operation belongs to a different joint role or body")
        scope = key(node["range"])
        found[term].add(scope)
        calls.append((term, scope, link))
    whole = checked_joint_ranges(terms, found)
    for term, scope, link in calls:
        for port, spec in terms[term].items():
            if whole or scope in spec["ranges"]:
                by_port[port].append(link)
    return by_port


def checked_joint_counts(public, queries, prediction, event, prior, *, operation=None, on_read=None,
                         read_certificate=None, before_inputs=None):
    from scripts.v14_public_validation import (
        add_joint_input_tables, joint_compiled_program, joint_port_row, joint_result_rows,
        read_open_effect_value, semantic_digest,
    )
    from tests.bench.v14_program_process import (
        checked_count_operands, checked_count_read, count_operation_reader, key, verify,
    )

    groups = defaultdict(list)
    for q in queries:
        joint = q.get("joint_prediction")
        if not isinstance(joint, dict):
            continue
        marker = (q.get("expression") or {}).get("joint_output")
        if public is False or not marker or marker["version"] not in (2, 3):
            verify("count_reads" not in joint, "Joint count has no versioned composition")
            continue
        groups[q["open_owner"], q["definition_version"]].append(q)
    if not groups:
        return
    before = event["before_ref"]
    frozen = prediction["predicted_values"]
    if operation is None:
        operation = count_operation_reader(public, before, 2)
    for claims in groups.values():
        marker = claims[0]["expression"]["joint_output"]
        joint = claims[0]["joint_prediction"]
        if (not any("count_reads" in q["joint_prediction"] for q in claims)
                and len({q["port"] for q in claims}) == len(marker["definitions"])
                and not any((op.get("descriptor") or {}).get("kind") == "CountDistinct"
                            for q in claims for op in q["expression"]["signature"]["operators"])):
            continue
        certificate = marker["certificate"]
        proof = (read_certificate(certificate) if read_certificate else
                 json.loads(read_public_file(public, joint_composition_path(certificate))[0]))
        verify(semantic_digest(proof) == certificate and proof["version"] == marker["version"]
               and proof["owner"] == marker["owner"] and proof["definitions"] == marker["definitions"]
               and joint["definition"] == marker["definition"] == proof["compiled"]["definition"]["stable_id"]
               and marker["widths"] == proof["compiled"]["widths"]
               and len(marker["widths"]) == len(proof["expressions"])
               and sum(marker["widths"]) == len(joint["row"])
               and marker["definitions"] == [x["definition"]["stable_id"] for x in proof["expressions"]],
               "Joint count changed the original published output")
        expressions = proof["expressions"]
        role_bound = proof["version"] == 3
        compiled = joint_compiled_program(proof)
        _, operators, definitions = compiled
        terms = joint_count_terms(expressions, operators, definitions, role_bound=role_bound)
        if not terms:
            verify(all("count_reads" not in q["joint_prediction"] for q in claims),
                   "Joint declaration added an unused count")
            continue
        roles = len(expressions) if role_bound else 0
        program = term_text(dict(kind="Call", operator=marker["definition"],
                                 args=[dict(kind="Slot", index=i) for i in range(max(1, roles))]))
        links = joint.get("count_reads")
        verify(isinstance(links, list) and links and before in prediction["event_reads"],
               "Joint result lost its actual before-frame counts")
        by_port = checked_joint_count_terms(terms, links, operation, definitions)
        for port, reads in by_port.items():
            for link in reads:
                checked_count_read(link, operation(link), before, "prediction", program,
                                   expressions[port-1]["signature"], operators, definitions,
                                   joint_roles=roles, joint_width=sum(marker["widths"]))
        bindings, inputs, local = {}, {}, {}
        cache = {"previous_action": prior.get("action_input", {}).get("id")}
        for q in claims:
            ref, port = q["query_ref"], q["port"]
            expression = q["expression"]
            verify(type(port) is int and 1 <= port <= len(expressions) and q["before_ref"] == before
                   and q["action"] == event["action"] and q["open_owner"] == marker["owner"]
                   and q["joint_prediction"] == joint == frozen["claim-"+ref].get("joint_prediction")
                   and not q.get("output_count_reads")
                   and expression == dict(expressions[port-1], joint_output=marker)
                   and bindings.setdefault(port, q["operand"]) == q["operand"],
                   "Joint count substituted a port or its original binding")
            start, width = sum(marker["widths"][:port-1]), marker["widths"][port-1]
            verify(key(joint["row"][start:start+width]) == key(joint_port_row(q["value"], width)),
                   "Joint count projection changed the result of its port")
            if before_inputs is not None:
                tables = before_inputs[ref]
            else:
                numeric = q.get("numeric_scope")
                actual = read_open_effect_value(expression, q["operand"], prior["frame"][-1], cache,
                                                numeric_scope=frozen.get("numeric-scope-"+numeric) if numeric else None)
                verify(key(actual) == key(q["value"]), "Counted joint port changed its value")
                tables = cache["selected_relation_tables"]
            add_joint_input_tables(inputs, expression, tables, slot=port-1 if role_bound else None)
            local[port] = tables
        for port, tables in local.items():
            expected = {term: owners[port] for term, owners in terms.items() if port in owners}
            checked_count_operands(expected, by_port[port], operation, operators, definitions, tables)
        # A withdrawn port may leave only a subset of the original queries.
        # Check the surviving operands, without credit for the complete tuple.
        if len(bindings) != len(expressions):
            continue
        verify(joint["binding"] == semantic_digest([before, event["action"], [bindings[i] for i in sorted(bindings)]])
               and joint_result_rows(compiled, inputs, role_bound=role_bound) == {tuple(joint["row"])},
               "Joint count does not reproduce the actual projected tuple")
        if on_read is not None and not joint.get("alternatives"):
            for q in claims:
                if q["holds"] is not True or q["guard"] != "proven":
                    continue
                port = q["port"]
                for link in by_port[port]:
                    address = (q["query_ref"], marker["definition"], certificate, port, link["operation"])
                    on_read(address, operation(link))
