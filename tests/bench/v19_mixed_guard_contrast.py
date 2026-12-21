"""Read-only comparison of two committed count-guard dispatches.

A calibration event takes a different identity on each scorecard. Verify each
dispatch in its own sequence first. Align complete count ports by their public
domain, retain the order inside each port, and report changes in port order.
No new causal, qualification or control credit is produced by this comparison.
"""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from scripts.v14_effect_alternatives import ConfirmationGroups, record_confirmation_group
from scripts.v14_public_prefix import (
    VERDICT_INPUTS, committed_action_verdicts, coverage_triples, effect_declaration_rows,
    expand_effect_verdicts, inspect_ledger_work, public_blob, read_public_file,
)
from scripts.v18_numeric_dispatch import DispatchGraph
from scripts.v19_count_demand_audit import (
    component_atom, component_index, guard_sets, history_cell, inspect_candidates, proof_key,
    selected_attempts, verify_wake,
)
from scripts.v19_query_cost import channel_family, verified_bytes, wire
from scripts.v19_source_capability import check_source_capability
from tests.bench.v14_computation_process import digest as control_digest
from tests.bench.v14_numeric_process import components, digest
from tests.bench.v19_readout_contrast import count_domain, rows
from tests.bench.v19_refutation_projection import feedback_proof
from tests.bench.v19_window_evidence import compare, prefix, require


FROZEN_FIELDS = (*VERDICT_INPUTS, "before_ref", "action", "window", "phase", "predicate",
                 "semantics", "guard", "holds", "value", "reads", "port", "definition_reads", "relation_reads")
IDENTITIES = ("definition", "qualification", "semantic_digest", "definition_version", "numeric_scope")


def check_identity(q, frozen, cell, verdict, unit, event):
    """Recompute the local qualification and query identifier, including the original history and operand."""
    qualifier = digest([q["semantic_digest"], q["definition"], q["context"], cell, q["operand"]])
    key = digest(dict(action=q["action"], before_ref=q["before_ref"], binding=q["operand"],
                      context=q["context"], definition_version=q["definition_version"],
                      obligation=dict(definition=q["definition"], port=q["port"]),
                      phase=q["phase"], window=q["window"]))
    require(q["qualification"] == qualifier and q["query_ref"] == key
            and q["numeric_scope"] == digest([q["definition_version"], q["port"], q["channel"]])
            and q["before_ref"] == event["before_ref"] and q["action"] == event["action"],
            "Changed count qualification, binding or query identity")
    require(wire({k: q[k] for k in FROZEN_FIELDS}) == wire({k: frozen[k] for k in FROZEN_FIELDS})
            and frozen["operand_digest"] == digest(q["operand"]), "Changed frozen declaration")
    require(all(verdict[k] == q[k] for k in VERDICT_INPUTS) and verdict["event"] == event["event_id"]
            and verdict["window"] == q["window"] and verdict["phase"] == q["phase"],
            "Changed settlement identity")
    expected = dict(guard=q["predicate"], semantics=q["semantics"], role=q["operand"],
                    pre_action_references=q["reads"], expected=q["value"], asserted=q["holds"],
                    verdict=verdict["status"], **{k: q[k] for k in
                        ("definition", "query_ref", "definition_version", "channel", "context")})
    require(wire(expected) == wire(unit), "Changed count coverage")


class Identities:
    """Local hashes may change. Merging or splitting one between captures is forbidden."""
    def __init__(self):
        self.forward = {}
        self.reverse = {}

    def pair(self, field, a, b):
        require(self.forward.setdefault((field, a), b) == b and self.reverse.setdefault((field, b), a) == a,
                "Non-bijective " + field)


def compare_ports(left, right, identity, *, strict_order):
    require(left.keys() == right.keys(), "Changed count port inventory")
    moved = sum(a != b for a, b in zip(left, right, strict=True))
    require(not strict_order or not moved, "Changed global port order")
    size = 0
    hasher = sha256()
    for key in sorted(left):
        for (a, aid), (b, bid) in zip(left[key], right[key], strict=True):
            require(a == b, "Changed declaration order, predicate, reads or verdict on port " + str(key))
            for k, x, y in zip(IDENTITIES, aid, bid, strict=True):
                identity.pair(k, x, y)
            hasher.update(a)
            size += 1
    return dict(count_rows=size, ports=len(left), moved_port_positions=moved,
                aligned_order_sha256=hasher.hexdigest())


def controls(decision, check, prediction, event, ordinals, guid, groups=None):
    choice = decision["task_arbitration"]["choice"]
    uses = [c for c in decision["question_contracts"] if "control_use" in c]
    contracts = {c["question"]: c for c in uses}
    reported = check["control_qualifications"]
    require(len(contracts) == len(uses) and sorted(contracts) == [x["question"] for x in reported]
            and choice["action"] == event["action"], "Inconsistent control receipt inventory")
    result = []
    scopes = defaultdict(list)
    for row in reported:
        scopes[row["scope"]].append(row)
    proofs = {}
    for row in reported:
        contract = contracts[row["question"]]
        use = contract["control_use"]
        definition = use["definition"]
        context = definition["context"]
        require(prediction["predicted_values"]["question-" + contract["question"]] == contract
                and use["scope"] == row["scope"] == control_digest(definition)
                and use["question"] == row["question"] and use["before_ref"] == event["before_ref"]
                and context["guid"] == guid and definition["action"] == event["action"]
                and row["event"] == event["event_id"] and row["group"] == check["coverage"]["confirmation_group"]
                and row["grant"] == use["grant"] and row["participation"] == use["participation"],
                "Unbound control use")
        outcome = {k: row[k] for k in ("event", "scope", "question", "result", "ports", "status", "group",
                                        "source_outside", "replication_proof")}
        unified = decision.get("unified_cognition_version") == 1
        require(("proof_paths" in row) == unified, "Control evidence changed its source protocol")
        if unified:
            from scripts.v14_control_qualification import object_control_path
            from scripts.v21_control_paths import control_proof_paths

            peers = scopes[row["scope"]]
            aliases = [q["question"] for q in peers]
            audience = [contracts[q]["control_use"] for q in aliases]
            compatible = all(a["definition"] == definition and a["ports"] == use["ports"]
                             and q["result"] == row["result"] and q["ports"] == row["ports"]
                             for a, q in zip(audience, peers, strict=True))
            require(row["aliases"] == aliases and row["scope_conflict"] == (not compatible),
                    "Control proof lost a scope member")
            if row["scope"] not in proofs:
                objects = [object_control_path(contracts[q], check, event) for q in aliases]
                proofs[row["scope"]] = control_proof_paths(
                    audience, objects, event, groups, check["action_object_unit"]["stability"]["rows"]
                ) if compatible else []
            paths = proofs[row["scope"]]
            require(paths == row["proof_paths"] and bool(paths) is row["source_outside"],
                    "Control evidence bound to another source")
            outcome["proof_paths"] = paths
        require(control_digest(outcome) == row["evidence_ref"], "Unbound control result")
        admission = row["admitted"]
        if admission is not None:
            material = dict(scope=row["scope"], event=row["event"], before=use["before_ref"],
                            sequence=event["sequence"], group=row["group"], response=event["response_blob"],
                            proof=row["evidence_ref"])
            require(admission == dict(material, id=control_digest(material)) and row["status"] == "supported"
                    and row["source_outside"] is True, "Changed control admission")
        result.append(dict(definition=dict(definition, context=dict(context, guid=None)),
                           training=[ordinals[e] for e in use["training"]], result=row["result"], ports=row["ports"],
                           status=row["status"], outside=row["source_outside"], role=row["participation"],
                           adopted=use["grant"] is not None, admitted=admission is not None,
                           rejected=row["rejection"] is not None, withdrawn=row["withdrawal"] is not None,
                           replicated=row["replication_proof"] is not None, conflict=row["scope_conflict"],
                           representative=row["representative"] == row["question"], aliases=len(row["aliases"])))
    return dict(choice={k: choice[k] for k in ("source", "action", "reason", "control")},
                coverage=check["coverage"]["qualification"], adopted=decision["adopted_proofs"],
                receipts=sorted(result, key=wire))


def mixed_proof(ledger, branches, claims, rule, cell, cells):
    """Replay every guard and its ordered expression pair, including lazy rows."""
    demand = ledger["demand"]
    size, extra = divmod(len(claims), len(branches))
    require(not extra and size > 0 and size % 2 == 0 and len(claims) == ledger["active"]
            and demand["guards"] == len(branches), "Incomplete mixed port")
    present = {q["predicate"] for q in claims}
    frozen = (dict(q, semantics=("symbol", q["semantics"])) for q in claims)
    verify_wake(ledger, branches, cells, frozen, present)
    for i, q in enumerate(claims):
        branch = branches[i // size]
        semantic = ("sufficient", "total")[i % 2]
        expr = claims[(i % size) // 2 * 2]["expression"]
        require(q["predicate"] == digest(branch) and q["semantics"] == semantic
                and q["expression"] == expr and q["channel"] == demand["channel"]
                and proof_key(rule, q["channel"], branch, expr, semantic, q, cell)
                == (q["definition"], q["qualification"]), "Mixed predicate, expression or identity changed")
    stats = demand.get("partition")
    if stats is None:
        return 0
    delayed = len(claims) - 4 if demand.get("physical") else size * (len(branches) - 2)
    require(delayed > 0 and stats["branches"] == len(branches) - 2
            and stats["restored"] == stats["postponed"] == delayed,
            "Lost or invented deferred identities on chosen action")
    return delayed


def mixed_groups(view, run, decision, declarations, cell, frame, session):
    attempts, votes = selected_attempts(decision, session=session)
    chosen = {key: [] for key, entry in attempts.items() if (entry["demand"] or {}).get("separated")}
    if not chosen:
        return dict(groups=0, rows=0, restored=0)
    state = view.named(run["state"])
    knowledge = view.struct(state["knowledge"], "OnlineKnowledge", 25)
    cells = component_index(components(frame))
    models, _ = inspect_candidates(view, knowledge, votes, decision, cells)
    for q in declarations:
        if q["definition_version"] in chosen:
            chosen[q["definition_version"]].append(q)
    restored = 0
    for key, claims in chosen.items():
        model = models[key]
        rule = view.struct(model[0], "JointMechanism", 11)
        guard = view.count_guard(model, paired=decision.get("count_pair_version"))
        branches = [[component_atom(view, atom) for atom in branch] for branch in guard_sets(view, guard)]
        restored += mixed_proof(attempts[key], branches, claims, rule[0], cell, cells)
    return dict(groups=len(chosen), rows=sum(map(len, chosen.values())), restored=restored)


def sealed_steps(public, n):
    def read(name):
        return json.loads(read_public_file(public, name)[0])

    def blob(key):
        return public_blob(public, key)

    head = read("learning/cognitive-current.json")["manifest"]
    session = read("learning/session.json")
    require(session.get("source_capability_version") == 1, "Missing ordinary source capability")
    closed = committed_action_verdicts(public, head)
    groups, events, ordinals = ConfirmationGroups(), {}, {}
    pending = set()
    for step, row in enumerate(rows(public, n), 1):
        evidence, ref = row["evidence"], row["event"]
        event = read(Path("events") / (ref + ".json"))
        prior = read(Path("events") / (row["before"] + ".json"))
        require(event["event_id"] == ref and event["before_ref"] == prior["event_id"] == row["before"]
                and event["command_ref"] == row["command"] and event["action"] == evidence["action"],
                "Wrong public event")
        ordinals[row["before"]] = step - 1
        events[ref] = event
        seal = inspect_ledger_work(public, event, closed[ref], committed=True)
        name = row["command"] + ".json"
        decision_hash = evidence["decision_sha256"]
        require(seal["decision_sha256"] == decision_hash and seal["check_sha256"] == evidence["check_sha256"],
                "Inconsistent dispatch evidence")
        decision = json.loads(verified_bytes(public, Path("decisions") / name, decision_hash))
        check = json.loads(verified_bytes(public, Path("checks") / name, seal["check_sha256"]))
        prediction = json.loads(verified_bytes(public, Path("predictions") / name, evidence["seal"]["prediction_sha256"]))
        epoch = json.loads(blob(seal["dispatch"]))
        require(epoch["response"] == event["dispatch"]["before_response"] == prior["response_blob"]
                and decision["action"] == check["action"] == prediction["action"] == event["action"]
                and decision["before_ref"] == check["coverage"]["before"] == row["before"], "Wrong dispatch")
        view = DispatchGraph(epoch["graph"], blob)
        forecasts = view.forecasts(event, decision_hash)
        run = view.named(view.named(view.root)["run"])
        cell, _ = history_cell(view, view.named(view.named(run["ticket"])["item"]))
        if pending:
            feedback_proof(view, pending, row["before"])
        checked = len(pending)
        pending = set()
        declarations = list(effect_declaration_rows(public, decision))
        check = expand_effect_verdicts(check, declarations, decision_hash)
        require(len(declarations) == decision["query_composition"]["queries"], "Missing declarations")
        record_confirmation_group(groups, event, decision, check, lambda r: (events[r], None))
        check_source_capability(1, groups, ref, dict(decision, effect_declarations=declarations), check,
                                derivations=session.get("origin_derivations_version", 0))
        previous = json.loads(blob(prior["response_blob"]))
        chosen = controls(decision, check, prediction, event, ordinals, previous["guid"], groups)
        mixed = mixed_groups(view, run, decision, declarations, cell, previous["frame"][-1], session)
        frozen = (a for f in forecasts for a in view.receipt_claims(view.named(f)["claims"]))
        ports, domains, seen, counts = {}, {}, set(), Counter()
        triples = coverage_triples(declarations, check, decision_hash)
        order = sha256()
        for pos, (saved, (q, verdict, unit)) in enumerate(zip(frozen, triples, strict=True)):
            key = q["query_ref"]
            require(key == saved["query_ref"] == verdict["query_ref"] == unit["query_ref"] and key not in seen,
                    "Reordered or repeated frozen claim")
            seen.add(key)
            if channel_family(q["channel"]) != "count":
                continue
            ticket = {k: view.value(saved[k]) for k in (*FROZEN_FIELDS, "operand_digest", "independent_port")}
            check_identity(q, ticket, cell, verdict, unit, event)
            scope_key = q["numeric_scope"]
            if scope_key not in domains:
                scope = prediction["predicted_values"]["numeric-scope-" + scope_key]
                domain = count_domain(scope, ordinals)
                port = (domain, q["port"])
                require(port not in ports and scope["instance"] == q["operand"]["instance"]
                        and q["channel"] == "count-" + scope["instance"], "Ambiguous or reassigned count port")
                ports[port] = []
                domains[scope_key] = port
            port = domains[scope_key]
            projected = {k: v for k, v in q.items() if k not in IDENTITIES and k not in
                         ("query_ref", "before_ref", "reads", "operand", "channel")}
            observation = {k: v for k, v in verdict.items() if k not in VERDICT_INPUTS and k != "event"}
            value = digest([port, dict(q["operand"], instance=port[0]), [ordinals[r] for r in q["reads"]],
                            projected, observation, ticket["independent_port"]])
            raw = bytes.fromhex(value)
            order.update(pos.to_bytes(8, "big") + raw)
            ports[port].append((raw, tuple(q[k] for k in IDENTITIES)))
            counts[verdict["status"]] += 1
            if verdict["status"] == "refuted":
                pending.add((q["definition"], q["qualification"]))
        group = groups[ref]
        report = dict(mixed=mixed, head=head, event=ref, dispatch=seal["dispatch"],
                      decision=decision_hash, check=seal["check_sha256"], declarations=len(declarations),
                      verdicts=dict(counts), group=step if group == ref else ordinals.get(group),
                      count_position_sha256=order.hexdigest(), partition_version=session.get("count_partition_version", 0),
                      next_dispatch_checks=checked, refuted_keys=len(pending))
        yield ports, chosen, report


def contrast(left, right, n, *, strict_order=False, require_restoration=False):
    require(left.resolve() != right.resolve(), "Expected separate captures")
    shared = compare(prefix(right, n), prefix(left, n))
    require(shared["sha256"] == shared["baseline_sha256"], "Different commands or observed frames")
    mapping = Identities()
    steps, totals = [], Counter()
    for i, (a, b) in enumerate(zip(sealed_steps(left, n), sealed_steps(right, n), strict=True), 1):
        a_ports, a_controls, before = a
        b_ports, b_controls, after = b
        require(wire(a_controls) == wire(b_controls), f"Changed control usage or eligibility at step {i}")
        require(all(before[k] == after[k] for k in ("declarations", "group", "verdicts", "next_dispatch_checks",
                                                   "refuted_keys")), f"Changed receipt accounting at step {i}")
        require(all(before["mixed"][k] == after["mixed"][k] for k in ("groups", "rows")),
                f"Changed mixed port coverage at step {i}")
        same_order = before["count_position_sha256"] == after["count_position_sha256"]
        require(same_order or not strict_order, f"Count row order differs at step {i}")
        result = compare_ports(a_ports, b_ports, mapping, strict_order=strict_order)
        result["changed_count_order"] = not same_order
        result.update(mixed_ports=before["mixed"]["groups"], mixed_rows=before["mixed"]["rows"],
                      restored_left=before["mixed"]["restored"], restored_right=after["mixed"]["restored"])
        uses = a_controls["receipts"]
        result.update(dict(control_uses=len(uses), admissions=sum(r["admitted"] for r in uses),
                           adoptions=sum(r["adopted"] for r in uses), withdrawals=sum(r["withdrawn"] for r in uses)))
        steps.append(dict(step=i, before=before, after=after, control_sha256=digest(a_controls), **result))
        totals.update({k: v for k, v in result.items() if type(v) is int})
        totals.update(before["verdicts"])
        totals.update(checked_refuted_keys=before["next_dispatch_checks"], all_rows=before["declarations"])
    require(len(steps) == n and totals["count_rows"], "No complete count comparison opportunities")
    require(not require_restoration or totals["restored_right"], "No selected mixed identity restoration on the right")
    return dict(scope="verified_dispatch_order_and_aligned_within_port_order", prefix=shared, strict_order=strict_order,
                changed_order_steps=[row["step"] for row in steps if row["changed_count_order"]],
                require_restoration=require_restoration,
                last_refuted_keys_without_successor=steps[-1]["before"]["refuted_keys"],
                distinct_identities=Counter(field for field, _ in mapping.forward), totals=totals, steps=steps)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("left", "right", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--steps", type=int, required=True)
    parser.add_argument("--strict-order", action="store_true")
    parser.add_argument("--require-restoration", action="store_true",
                        help="Require at least one selected deferred identity restored on the right")
    args = parser.parse_args()
    if any(args.output.resolve().is_relative_to(p.resolve()) for p in (args.left, args.right)):
        parser.error("Write the report outside the original captures")
    output = contrast(args.left, args.right, args.steps, strict_order=args.strict_order,
                      require_restoration=args.require_restoration)
    with args.output.open("x") as stream:
        json.dump(output, stream, indent=2)
        stream.write("\n")
    print(output["totals"])
