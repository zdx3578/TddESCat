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
    if type(version) is not int or version not in (0, 1, 2) or type(decision.get("scoped_use_version", 0)) is not int:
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


def receipt_root(event):
    if event.get("completion") != "confirmed":
        raise ValueError("An unconfirmed command cannot close scoped uses")
    return digest([event["sequence"], event["event_id"], event["before_ref"], event["action"],
                   event["response_blob"], event.get("request_sha256"), event.get("dispatch")])


def service_results(expected, questions, controls, components, event):
    answers = {q["question"]: q for q in questions}
    if len(answers) != len(questions) or answers.keys() != {s["reader"] for s in expected}:
        raise ValueError("Question settlement omitted a scoped reader")
    successors = {c["question"]: c for c in components}
    if len(successors) != len(components) or successors.keys() - controls.keys():
        raise ValueError("Unpaired scoped control component")
    results = []
    for entry in expected:
        key = entry["reader"]
        answer = answers[key]
        if answer["event"] != event or len(answer["queries"]) != entry["queries"]:
            raise ValueError("Scoped reader changed its question or intervention")
        status = answer["status"]
        outcomes = dict(service=status, accompanying="port_checks",
                        experiment="observed" if status == "resolved" else "unresolved")
        control = controls.get(key)
        if (control is None) != (entry["target"] is None):
            raise ValueError("A control response changed its intended use")
        if control is None:
            outcomes["control"] = "no_goal_receipt"
        else:
            if control["scope"] != entry["target"] or control["event"] != event:
                raise ValueError("Stale scoped control evidence")
            common = ("conflict" if control["scope_conflict"] else
                      control["status"] if control["status"] != "supported" else
                      "dependent" if not control["source_outside"] else None)
            outcomes["control_validation"] = common or "validated"
            successor = successors.get(key)
            if successor and (successor["scope"] != entry["target"] or successor["event"] != event):
                raise ValueError("Scoped control changed its continuation")
            if control["participation"] != "dispatch" or control["grant"] is None:
                outcome = "not_adopted"
            elif not successor:
                outcome = "unread"
            elif successor["continuation_status"] == "not_requested":
                outcome = "immediate_target_supported"
            else:
                outcome = "awaiting_successor"
            outcomes["control"] = common or outcome
        results.append(dict(reader=key, roles=[dict(purpose=p, outcome=outcomes[p]) for p in entry["roles"]]))
    return results


def adjudicate(rows):
    """Derive the live conclusion from distinct groups, independent of arrival order."""
    facts = {}
    for r in rows:
        if facts.setdefault(r["id"], r) != r:
            raise ValueError("Conflicting scoped receipt")
    samples = list(facts.values())
    positive = [r for r in samples if r["eligible"] and r["outcome"] == "supported"]
    negative = [r for r in samples if r["eligible"] and r["outcome"] == "refuted"]
    unavailable = set(facts).difference(r["id"] for r in positive + negative)
    status = (("conflict" if positive else "refuted") if negative
              else ("supported" if positive else "unresolved"))
    judgment = dict(status=status, support=sorted({r["group"] for r in positive}),
                    against=sorted({r["group"] for r in negative}),
                    proofs=sorted({r["proof"] for r in positive}), unread=sorted(unavailable))
    revision = None
    if samples and status != "supported":
        first = min(negative or samples, key=lambda r: (r["sequence"], r["id"]))
        revision = {k: first[k] for k in ("scope", "question", "purpose", "reader")}
        revision.update(since=first["sequence"],
                        cause="counterexample" if negative else "missing_independent_read",
                        wake="new_before_attribute" if negative else "new_confirmation_group")
    return dict(judgment=judgment, revision=revision)


class ScopedAudit:
    """A new instance belongs to exactly one original session."""

    def __init__(self):
        self.receipts = {}
        self.history = defaultdict(dict)
        self.observations = []
        self.unverified = set()
        self.removed = set()
        self.consumption = []

    def observe(self, session, dispatch, decision, check, event, groups, verified, questions, controls):
        from scripts.v14_effect_alternatives import outside_confirmation_sources, source_group

        version = session.get("scoped_use_version", 0)
        if version < 2:
            if "scoped_settlement" in check:
                raise ValueError("Unversioned scoped use settlement")
            return
        root = receipt_root(event)
        ref, seq = event["event_id"], event["sequence"]
        if seq in self.receipts:
            raise ValueError("A single intervention was counted twice")
        unverified = set()
        answers = check["question_settlement"]["questions"]
        for row in answers:
            q = row["question"]
            if q not in questions:
                unverified.add((ref, q))
            elif tuple(questions[q]) != (row["status"], row["reason"]):
                raise ValueError("Scoped service disagrees with the original public response")
        evidence = {q: c["receipt"] for q, c in controls.items()}
        for q, control in controls.items():
            if not control["verified"]:
                unverified.add((ref, q))
        services = service_results(dispatch["services"], answers, evidence, check.get("control_components", ()), ref)
        by_role = {(r["reader"], item["purpose"]): item["outcome"] for r in services for item in r["roles"]}
        facts, updates, readers = [], [], []
        withdrawal = session.get("withdraw_scoped_use")
        removed = None
        if withdrawal is not None:
            sequence, use = parse_withdrawal(withdrawal)
            if seq == sequence:
                if session["frozen"] or not any(r["id"] == use for r in dispatch["constructed"]):
                    raise ValueError("No matching scoped withdrawal")
                removed = "scoped-fact/" + digest([ref, use])
        if dispatch["constructed"]:
            for scope in sorted({e["scope"] for e in dispatch["constructed"]}):
                if scope not in self.history:
                    continue
                earlier = sorted(set(self.history[scope]) - self.removed)
                judged = adjudicate([self.history[scope][i] for i in earlier])
                readers.append(dict(scope=scope, sources=earlier, status=judged["judgment"]["status"]))
            published = {(r["query"], r["definition"], r["question"], r["proof"])
                         for r in decision.get("construction_use_lineage", ())}
            consumers = (check.get("public_relation_feedback") or {}).get("construction_uses", ())
            independent = {}
            for row in consumers:
                if row["event"] != ref:
                    raise ValueError("Construction belongs to another intervention")
                for use in row["applications"]:
                    independent[use] = independent.get(use, True) and row["independent"]
            wanted = {edge["query"] for edge in dispatch["constructed"]}
            queries = {q["query_ref"]: q for q in decision["effect_declarations"] if q["query_ref"] in wanted}
            observed = {c["query_ref"]: c["status"] for c in check["effect_query_checks"] if c["query_ref"] in wanted}
            for edge in dispatch["constructed"]:
                key = edge["query"]
                q = queries[key]
                sources = set(q["reads"]) - {event["before_ref"]}
                status = observed.get(key, "unread")
                if key not in verified:
                    unverified.add((ref, key))
                elif verified[key] != status:
                    raise ValueError("Incorrect scoped query outcome")
                outcome = status
                if edge["purpose"] in {"control", "control_validation", "experiment"}:
                    outcome = by_role[edge["reader"], edge["purpose"]]
                    if outcome in {"validated", "immediate_target_supported"} and status == "supported":
                        outcome = "supported"
                eligible = (q["guard"] == "proven" and q["holds"] is True and bool(sources)
                            and outside_confirmation_sources(groups, ref, sources))
                if (key, edge["definition"], edge["question"], edge["proof"]) in published:
                    eligible = eligible and independent.get(edge["id"], False)
                fact = {k: edge[k] for k in ("scope", "proof", "question", "purpose", "reader")}
                fact.update(id="scoped-fact/" + digest([ref, edge["id"]]), event=ref, sequence=seq,
                            group=source_group(groups, ref), eligible=eligible, outcome=outcome)
                facts.append(fact)
            if not session["frozen"]:
                pending = defaultdict(list)
                for fact in facts:
                    pending[fact["scope"]].append(fact)
                for scope in sorted(pending):
                    rows = list(self.history.get(scope, {}).values()) + pending[scope]
                    available = [r for r in rows if r["id"] != removed and r["id"] not in self.removed]
                    updates.append(dict(scope=scope, **adjudicate(available)))
        if decision.get("scoped_history", []) != readers:
            raise ValueError("Changed, missing or foreign scoped consumer history")
        expected = dict(root=root, services=services, facts=facts, updates=updates)
        if removed is not None:
            expected["withdraw"] = removed
        if check.get("scoped_settlement") != expected:
            raise ValueError("Scoped settlement changed the evidence, conclusion or revision")
        self.unverified.update(unverified)
        self.receipts[seq] = root
        if removed is not None:
            self.removed.add(removed)
        for reading in readers:
            scope = reading["scope"]
            prior = [self.history[scope][key] for key in reading["sources"]]
            past = {r["group"] for r in prior if r["eligible"] and r["outcome"] == "supported"}
            external = [f["id"] for f in facts if f["scope"] == scope and f["eligible"]
                        and f["id"] != removed and f["group"] not in past and f["outcome"] == "supported"]
            confirmed = any(r["scope"] == scope and r["judgment"]["status"] == "supported" for r in updates)
            reuse = reading["status"] == "supported" and bool(external) and confirmed and not unverified
            self.consumption.append(dict(event=ref, **reading, independent_support=external, reuse=reuse))
        if not session["frozen"]:
            for row in facts:
                self.history[row["scope"]][row["id"]] = row
        self.observations.append(dict(event=ref, root=root, services=len(services), facts=len(facts),
                                      revisions=sum(r["revision"] is not None for r in updates)))

    def report(self):
        return dict(interventions=len(self.receipts), rows=self.observations,
                    unverified=sorted(self.unverified), scopes=len(self.history),
                    withdrawals=sorted(self.removed), consumers=self.consumption)


def parse_withdrawal(value):
    import re

    if not isinstance(value, str) or not re.fullmatch(r"[1-9][0-9]{0,18}/[0-9a-f]{64}", value):
        raise ValueError("Expected SEQUENCE/SCOPED_USE_ID")
    sequence, use = value.split("/")
    if int(sequence) >= 2 ** 63:
        raise ValueError("Invalid scoped sequence")
    return int(sequence), use


def valid_withdrawal(value):
    try:
        parse_withdrawal(value)
    except ValueError:
        return False
    return True


def check_scoped_withdrawal(execution, session):
    key = "withdraw_scoped_use"
    if key not in execution and key not in session:
        return
    value = execution.get(key)
    budget = execution.get("max_ordinary_actions")
    if (not valid_withdrawal(value) or session.get(key) != value or session.get("frozen") is not False
            or "withdraw_click_sequence" in execution or "withdraw_click_sequence" in session
            or type(budget) is not int or budget < 1 or session.get("scoped_use_version") != 2):
        raise ValueError("Different, unbounded or combined scoped intervention")


def scoped_verdict(check, event):
    row = check.get("scoped_settlement")
    if row is None:
        return None
    statuses = {u["judgment"]["status"] for u in row["updates"]}
    scopes = sorted({f["scope"] for f in row["facts"]})
    classification = ("no_constructed_use" if not scopes else "frozen_read" if not statuses else
                      "requires_revision" if statuses & {"refuted", "conflict"} else
                      "published" if "supported" in statuses else "unresolved")
    return dict(root=receipt_root(event), scopes=scopes, classification=classification, settlement=digest(row))
