"""Rebuild the readers of a paid command from declarations, before consulting its check."""

from collections import defaultdict
from hashlib import sha256
import json


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                             allow_nan=False).encode()).hexdigest()


def experiments(contract):
    return contract["source"] in ("experiment", "effect_discrimination", "intervention", "operational") or any(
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


def final_programs(decision):
    """Read the actual command, final combined edits and admitted phase parts."""
    action = decision["action"]
    cmd = [action["id"], action.get("x", -1), action.get("y", -1)]
    before = decision["before_ref"]
    rows = []

    def add(reader, role, question, definition, proof, slot):
        binding = digest([before, cmd, proof])
        uid = digest([question, definition, binding, reader, role])
        rows.append(dict(id=uid, question=question, definition=definition, binding=binding,
                         reader=reader, role=role, slot=slot))

    paths = decision.get("quotient_path_version", 0)
    if type(paths) is not int or paths not in (0, 1):
        raise ValueError("Unknown quotient path version")
    bindings = decision.get("quotient_bindings", [])
    adjacent = decision.get("adjacent_effect")
    if adjacent is None and bindings:
        raise ValueError("Unissued quotient program")
    if adjacent is not None:
        f = adjacent["forecast"]
        if adjacent["before"] != before or f["command"] != cmd:
            raise ValueError("Wrong adjacent audience")
        q = f.get("quotient")
        if len(bindings) != (int(q["enabled"]) + len(q["applied"]) if q else 0):
            raise ValueError("Missing or extra quotient use")
        if q and (q["applied"] != sorted(set(q["applied"])) or
                  any(type(i) is not int or i < 1 for i in q["applied"])):
            raise ValueError("Repeated member application")
        route = adjacent["route"]
        selected = adjacent["adopted"] and "quotient" in route
        if selected and not (route["proposal"] == cmd and route["baseline"] != cmd and route["changed"]):
            raise ValueError("Control belongs to another action")
        goal = {tuple(e) for e in route["target"]} if selected else set()
        net = {tuple(e[1:]) for e in f["edits"] if e[0] == 0}
        occupied = {e[:2] for e in net}
        reads = set(f["reads"])
        for i, group in enumerate(bindings, 1):
            kind = "endpoint" if q["enabled"] and i == 1 else "member"
            output, port = group["targets"], group["port"]
            if group["kind"] != kind or not group["active"] or (port is None) != (kind == "endpoint"):
                raise ValueError("Missing quotient audience")
            if kind == "endpoint":
                used = set(map(tuple, output)) == net and (net or f["expects_empty"])
                if len(group["active"]) != q["confirmed"]:
                    raise ValueError("Missing confirmed endpoint program")
            else:
                used = output and all(((x, y) not in occupied if old == new else (x, y, old, new) in net)
                                      for x, y, old, new in output)
            hit = any((0, *e) in goal for e in output)
            role = "replaced" if not used else "selected_experiment" if hit else "prediction"
            question = digest(["quotient", kind, cmd[0], port])
            if bool(paths) != ("diagram" in group):
                raise ValueError("Missing or extraneous quotient paths")
            if paths:
                from scripts.v22_quotient_paths import unpack
                for version, proof in unpack(group, reads):
                    add(kind, role, question, version, proof, i)
                continue
            for item in group["active"]:
                if not item["sources"] or not set(item["sources"]) <= reads:
                    raise ValueError("Unbound quotient dependency")
                version = digest([item[k] for k in ("scope", "reference", "axes", "values", "answer")])
                add(kind, role, question, version, [port, output, item["sources"]], i)

    invention = decision.get("effect_invention")
    if invention is not None:
        calls = [c for c in invention["menu"]["calls"] if c["command"] == cmd]
        participation = invention["participation"]
        if (invention["command"] != cmd or len(calls) > 1 or
                bool(calls) == (participation == "no_method")):
            raise ValueError("Unissued phase program")
        for call in calls:
            response = call["response"]
            if (response["scope"]["before"] != before or response["scope"]["command"] != cmd
                    or not (participation == "same_command" or
                            participation in ("primary_experiment", "shared_experiment") and call["proposed"] is True)):
                raise ValueError("Wrong phase binding or proposed command")
            tested = {r["definition"] for r in call.get("repairs", ())}
            for slot, p in enumerate(response["trace"]["parts"], 1):
                if not p["cells"] or p.get("release", {}).get("fit", {}).get("status") == "blocked":
                    continue
                role = participation if p["admission"] is not None else "same_command"
                if p["admission"] is None and p["definition"] in tested and participation != "same_command":
                    role = "primary_validation" if participation == "primary_experiment" else "shared_validation"
                question = digest(["phase", cmd[0], p["phase"], p["old"]])
                proof = [response["seal"], p["admission"], p["phase"], p["old"], p["value"], p["cells"]]
                add("phase", role, question, p["definition"], proof, slot)
    from scripts.v22_finite_capabilities import applications
    rows.extend(applications(decision))
    if len({r["id"] for r in rows}) != len(rows):
        raise ValueError("Duplicate program settlement")
    return rows


def program_receipts(dispatch, decision, check, event, frames):
    """One result per real binding. No control benefit is inferred here."""
    for field in ("effect_invention", "adjacent_effect", "capability"):
        if (field in decision) != (field in check):
            raise ValueError("Missing or foreign program settlement")
    inv = decision.get("effect_invention")
    if inv is not None:
        verdict = check["effect_invention"]
        chosen = next((r["response"] for r in inv["menu"]["calls"] if r["command"] == inv["command"]), None)
        if (verdict["seal"] != (chosen and chosen["seal"]) or
                len(verdict["parts"]) != (len(chosen["trace"]["parts"]) if chosen else 0) or
                chosen and (verdict["judgment"]["event"] != event["event_id"] or
                            verdict["judgment"]["seal"] != chosen["seal"])):
            raise ValueError("Phase receipt does not pay for the selected call")
    measured, result = {}, []
    for row in dispatch["applications"]:
        i = row["slot"] - 1
        if row["role"] == "settlement":
            from scripts.v22_finite_capabilities import payment
            status = payment(row, decision, check, event)
        elif row["reader"] == "phase":
            proof = verdict["parts"][i]
            if row["definition"] != proof["definition"]:
                raise ValueError("Phase receipt changed its program")
            status = proof["status"]
        elif row["role"] == "replaced":
            status = "not_issued"
        elif check["adjacent_effect"]["status"] != "settled":
            status = "unreadable"
        else:
            if i not in measured:
                a, b = (side["frame"][-1] for side in frames)
                group = decision["quotient_bindings"][i]
                if len(a) != len(b) or any(len(x) != len(y) for x, y in zip(a, b)):
                    raise ValueError("Program crossed an incompatible observation")
                wanted = list(map(tuple, group["targets"]))
                for x, y, old, _ in wanted:
                    if x < 0 or y < 0 or y >= len(a) or x >= len(a[y]) or a[y][x] != old:
                        raise ValueError("Wrong concrete program preimage")
                if len(set(e[:2] for e in wanted)) != len(wanted):
                    raise ValueError("Duplicate member site")
                if row["reader"] == "member":
                    ok = all(b[y][x] == value for x, y, _, value in wanted)
                else:
                    observed = {(x, y, old, b[y][x]) for y, line in enumerate(a) for x, old in enumerate(line)
                                if old != b[y][x]}
                    ok = observed == set(wanted)
                    if ok != check["adjacent_effect"]["exact"]:
                        raise ValueError("Unverified endpoint quotient")
                measured[i] = "supported" if ok else "refuted"
            status = measured[i]
        result.append(dict(use=row["id"], status=status))
    return result


def checked_dispatch_uses(session, decision, event, read_dispatch):
    version = session.get("scoped_use_version", 0)
    if type(version) is not int or version not in (0, 1, 2, 3, 4, 5, 6) or type(decision.get("scoped_use_version", 0)) is not int:
        raise ValueError("Unknown scoped use protocol")
    if ((session.get("common_action_version") == 57 and version != 6) or
            (version != 6 and "capability" in decision)):
        raise ValueError("Missing finite capability protocol")
    if decision.get("scoped_use_version", 0) != version:
        raise ValueError("Dispatch lost its scoped use protocol")
    paths = session.get("quotient_path_version", 0)
    if (type(paths) is not int or paths not in (0, 1) or paths and version not in (5, 6) or
            type(decision.get("quotient_path_version", 0)) is not int or
            decision.get("quotient_path_version", 0) != paths):
        raise ValueError("Changed quotient path protocol")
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
    if version in (5, 6):
        expected["applications"] = final_programs(decision)
    elif "quotient_bindings" in decision:
        raise ValueError("Unversioned quotient consumers")
    if decision.get("scoped_uses") != expected or digest(decision.get("scoped_uses")) != digest(expected):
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
    replaced = set()
    for f in facts.values():
        if "resolves" not in f:
            continue
        ref = f["resolves"]
        pending = facts.get(ref)
        if (ref in replaced or not pending or pending["outcome"] != "awaiting_successor"
                or pending["sequence"] >= f["sequence"] or f["purpose"] not in ("control", "motion_return")
                or any(pending[k] != f[k] for k in ("reader", "scope", "purpose", "proof"))):
            raise ValueError("Invalid or duplicate scoped successor")
        replaced.add(ref)
    samples = [r for r in facts.values() if r["id"] not in replaced]
    positive = [r for r in samples if r["eligible"] and r["outcome"] == "supported"]
    negative = [r for r in samples if r["eligible"] and r["outcome"] == "refuted"]
    unavailable = set(facts).difference(replaced).difference(r["id"] for r in positive + negative)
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
        if "resolves" in first and not negative:
            wakes = dict(interrupted="rebind_new_attempt", withdrawn="new_authorization", switched="new_primary_selection",
                         suspended="new_eligible_offer", unread="readable_successor", conflict="distinct_binding")
            if first["outcome"] in wakes:
                revision.update(cause=first["outcome"], wake=wakes[first["outcome"]])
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
        self.programs = []
        self.quotient_paths = []
        self.phase_lineage = None
        self.events = set()
        self.goal_protocol = False
        self.pending_goals = {}
        self.motion_requests = {}
        self.motion_paid = {}
        self.motion_applications = {}
        self.goal_sequences = {}
        self.waiting_facts = {}
        self.paid_goals = set()
        self.goal_payments = {}
        self.interruptions = {}

    def observe(self, session, dispatch, decision, check, event, groups, verified, questions, controls,
                *, followup=None, registry=None, frames=None, receipt=None):
        from scripts.v14_effect_alternatives import outside_confirmation_sources, source_group

        version = session.get("scoped_use_version", 0)
        if version < 2:
            if "scoped_settlement" in check:
                raise ValueError("Unversioned scoped use settlement")
            return
        application = session.get("motion_application_version", 0)
        if (type(application) is not int or application not in (0, 1, 2, 3)
                or application >= 2 and session.get("motion_priority_version") != 1
                or type(decision.get("motion_application_version", 0)) is not int
                or decision.get("motion_application_version", 0) != application
                or application and (session["frozen"] or session.get("motion_experiment_version") != 2)):
            raise ValueError("Wrong motion application protocol")
        root = receipt_root(event)
        ref, seq = event["event_id"], event["sequence"]
        if seq in self.receipts or ref in self.events:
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
        if session["frozen"] and "withdraw_scoped_use" in session:
            raise ValueError("Cannot withdraw a frozen proof")
        removed, cuts = None, set()
        scopes = {e["scope"] for e in dispatch["constructed"]}
        if version >= 3:
            from scripts.v21_goal_settlements import reconstructed_goals, service_scope

            scopes.update(service_scope(s["reader"], s["target"]) for s in dispatch["services"]
                          if s["target"] is not None and "control" in s["roles"])
        for scope in sorted(scopes):
            if scope not in self.history:
                continue
            earlier = sorted(set(self.history[scope]) - self.removed)
            judged = adjudicate([self.history[scope][i] for i in earlier])
            readers.append(dict(scope=scope, sources=earlier, status=judged["judgment"]["status"]))
        if dispatch["constructed"]:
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
                    if (version >= 3 and edge["purpose"] != "experiment" and
                            outcome in {"awaiting_successor", "validated", "immediate_target_supported", "supported"}):
                        component, = [r for r in check["control_components"] if r["question"] == edge["reader"]]
                        if status != "supported" or not any(
                                p["query"] == key and p["status"] == "supported" for p in component["ports"]):
                            outcome = "refuted" if status == "refuted" else "unread"
                eligible = (q["guard"] == "proven" and q["holds"] is True and bool(sources)
                            and outside_confirmation_sources(groups, ref, sources))
                if (key, edge["definition"], edge["question"], edge["proof"]) in published:
                    eligible = eligible and independent.get(edge["id"], False)
                fact = {k: edge[k] for k in ("scope", "proof", "question", "purpose", "reader")}
                fact.update(id="scoped-fact/" + digest([ref, edge["id"]]), event=ref, sequence=seq,
                            group=source_group(groups, ref), eligible=eligible, outcome=outcome)
                facts.append(fact)
        extra = {}
        if not session["frozen"]:
            if version >= 3:
                extra = reconstructed_goals(self, decision, check, event, root, groups, controls, by_role, facts, followup)
            if session.get("motion_experiment_version", 0) >= 2:
                from scripts.v21_motion_settlements import reconstruct
                extra.update(reconstruct(self, decision, check, event, root, groups, controls, facts, registry, frames))
                from scripts.v21_motion_applications import reconstruct as reconstruct_application
                extra.update(reconstruct_application(self, decision, event, root, groups, facts, frames, receipt, application))
            removed, cuts = withdrawal_effect(session, seq, ref, dispatch["constructed"], extra)
            pending = defaultdict(list)
            for fact in facts:
                pending[fact["scope"]].append(fact)
            for scope in sorted(pending):
                rows = list(self.history.get(scope, {}).values()) + pending[scope]
                available = [r for r in rows if r["id"] not in cuts and r["id"] not in self.removed
                             and ("resolves" not in r or r["resolves"] not in self.removed)]
                updates.append(dict(scope=scope, **adjudicate(available)))
        if decision.get("scoped_history", []) != readers:
            raise ValueError("Changed, missing or foreign scoped consumer history")
        if version in (5, 6):
            extra["applications"] = program_receipts(dispatch, decision, check, event, frames)
        expected = dict(root=root, services=services, facts=facts, updates=updates, **extra)
        if removed is not None:
            expected["withdraw"] = removed
        if digest(check.get("scoped_settlement")) != digest(expected):
            raise ValueError("Scoped settlement changed the evidence, conclusion or revision")
        if "motion_application" in extra:
            self.motion_applications[ref] = extra["motion_application"]
        if "motion_request" in extra:
            self.motion_requests[ref] = extra["motion_request"]
        if "motion_payment" in extra:
            paid = extra["motion_payment"]
            self.motion_paid[paid["previous"]] = paid
            if paid["authority"] in registry:
                registry[paid["authority"]]["motion_payment"] = paid
        payment = extra.get("payment")
        if payment:
            retired = {}
            for r in payment["resolutions"]:
                if r["stop"]:
                    old = (registry or {}).get(r["scope"])
                    if not old or (old.get("grant") or {}).get("id") != r["grant"]:
                        raise ValueError("Successor tried to retire a different control authorization")
                    if not old["withdrawn"]:
                        from tests.bench.v14_computation_process import digest as control_digest

                        proof = dict(grant=r["grant"], event=ref, evidence=control_digest(payment))
                        retired[r["scope"]] = dict(old, withdrawn=True, refutation=proof, invalidated_by_successor=ref)
            if retired:
                registry.update(retired)
            self.paid_goals.add(payment["previous"])
            self.goal_payments[ref] = payment
        if "request" in extra:
            self.pending_goals[ref] = extra["request"]
            self.goal_sequences[ref] = seq
            self.waiting_facts.update((f["id"], f) for f in facts if f["id"] in extra["request"]["edges"])
        self.goal_protocol |= version >= 3
        self.events.add(ref)
        self.unverified.update(unverified)
        uses = []
        if version in (5, 6) and extra["applications"]:
            # The same event can pay for several providers. Replaced targets
            # stay visible without becoming interventions or confirmations.
            uses = [dict(**row, status=result["status"])
                    for row, result in zip(dispatch["applications"], extra["applications"], strict=True)]
            if session.get("quotient_path_version") and decision.get("quotient_bindings"):
                from scripts.v22_quotient_paths import verify
                paths = verify(decision["quotient_bindings"], event, receipt)
                paid = [r for r in uses if r["reader"] in ("member", "endpoint")]
                if len(paid) != paths["applications"]:
                    raise ValueError("Unsettled quotient graph")
                verdicts = defaultdict(int)
                for r in paid:
                    verdicts[r["role"] + "/" + r["status"]] += 1
                self.quotient_paths.append(dict(**paths, sequence=seq, root=root, verdicts=dict(verdicts)))
            self.programs.append(dict(event=ref, sequence=seq, root=root, uses=uses))
        if version in (5, 6) and session.get("phase_branch_version") and not session["frozen"]:
            from scripts.v22_phase_lineage import PhaseLineage
            if self.phase_lineage is None:
                self.phase_lineage = PhaseLineage()
            confirmation = check.get("repeat_confirmation") or {}
            self.phase_lineage.record(event, decision["effect_invention"], check["effect_invention"],
                                      uses, confirmation.get("group"), *frames)
        self.receipts[seq] = root
        self.removed.update(cuts)
        for row in facts:
            if "resolves" in row and row["resolves"] in self.removed:
                self.removed.add(row["id"])
        for reading in readers:
            scope = reading["scope"]
            prior = [self.history[scope][key] for key in reading["sources"]]
            past = {r["group"] for r in prior if r["eligible"] and r["outcome"] == "supported"}
            external = [f["id"] for f in facts if f["scope"] == scope and f["eligible"]
                        and f["id"] not in self.removed and f["group"] not in past and f["outcome"] == "supported"]
            confirmed = any(r["scope"] == scope and r["judgment"]["status"] == "supported" for r in updates)
            reuse = reading["status"] == "supported" and bool(external) and confirmed and not unverified
            self.consumption.append(dict(event=ref, **reading, independent_support=external, reuse=reuse))
        if not session["frozen"]:
            for row in facts:
                self.history[row["scope"]][row["id"]] = row
        self.observations.append(dict(event=ref, root=root, services=len(services), facts=len(facts),
                                      revisions=sum(r["revision"] is not None for r in updates)))

    def reset(self, event, recorded, motion=None):
        from scripts.v21_goal_settlements import reset_settlement

        if event["action"] != {"id": 0}:
            raise ValueError("A goal interruption requires RESET")
        if self.phase_lineage is not None:
            self.phase_lineage.reset()
        if self.motion_requests or motion is not None:
            from scripts.v21_motion_settlements import check_boundary
            check_boundary(self, event, motion)
        parent = event["before_ref"]
        if parent not in self.pending_goals:
            if recorded is not None:
                raise ValueError("Invented RESET interruption")
            return
        expected = reset_settlement(self, event, receipt_root(event))
        if digest(expected) != digest(recorded):
            raise ValueError("RESET lost the original interrupted purpose")
        self.paid_goals.add(parent)
        self.interruptions[event["event_id"]] = expected["boundary"]
        for fact in expected["boundary"]["facts"]:
            if fact["resolves"] in self.removed:
                self.removed.add(fact["id"])
            self.history[fact["scope"]][fact["id"]] = fact

    def check_goal_permission(self, recheck, owners):
        if not recheck or not self.goal_protocol:
            return
        link = recheck["link"]
        event = link["event"]
        suspended = self.pending_goals[event]["status"] in ("boundary", "suspended")
        if (link["status"] == "supported" and link["feedback"] in ("supported", "achieved")
                and suspended != (recheck["reason"] == "goal_boundary_or_unavailable")):
            raise ValueError("Old attempt or menu changed a pending goal")
        withdrawn = False
        while True:
            request = self.pending_goals[event]
            if request["link"]["root_command"] != link["root_command"]:
                raise ValueError("Goal suffix changed its originating plan")
            if request["grant"]:
                owner = owners.get(request["link"]["scope"])
                if not owner or (owner.get("grant") or {}).get("id") != request["grant"] or owner["withdrawn"]:
                    withdrawn = True
            payment = self.goal_payments.get(event)
            if not payment or payment["result"] != "continued":
                break
            event = payment["previous"]
        if recheck["reason"] == "goal_permission_withdrawn" and not withdrawn:
            raise ValueError("Suspended a public goal without an actual revocation")
        if withdrawn and recheck["reason"] in ("offer_goal_action", "offer_next_step"):
            raise ValueError("Reoffered a goal after withdrawal of its prerequisite")

    def report(self):
        summary = dict(interventions=len(self.receipts), rows=self.observations,
                       unverified=sorted(self.unverified), scopes=len(self.history),
                       withdrawals=sorted(self.removed), consumers=self.consumption)
        if self.programs:
            summary["program_events"] = self.programs
        if self.quotient_paths:
            summary["quotient_paths"] = self.quotient_paths
        if self.phase_lineage is not None:
            summary["phase_lineage"] = self.phase_lineage.report()
        if self.motion_applications:
            summary["motion_applications"] = list(self.motion_applications.values())
        if self.motion_requests:
            summary.update(motion_requests=list(self.motion_requests.values()), motion_payments=list(self.motion_paid.values()),
                           pending_motions=[r for k, r in self.motion_requests.items() if k not in self.motion_paid])
        if self.interruptions:
            summary["goal_interruptions"] = list(self.interruptions.values())
        if self.goal_protocol:
            summary.update(goal_requests=list(self.pending_goals.values()), goal_payments=list(self.goal_payments.values()),
                           outstanding=[self.pending_goals[k] for k in self.pending_goals if k not in self.paid_goals])
        return summary


def withdrawal_effect(session, seq, ref, constructed, extra):
    """Resolve only independently reproduced payment facts. Keep derived invalidation separate."""
    key = session.get("withdraw_scoped_use")
    if key is None:
        return None, set()
    sequence, use = parse_withdrawal(key)
    if session["frozen"]:
        raise ValueError("Cannot withdraw a frozen proof")
    if seq != sequence:
        return None, set()
    if not use.startswith("motion-"):
        if not any(r["id"] == use for r in constructed):
            raise ValueError("No matching scoped withdrawal")
        uid = "scoped-fact/" + digest([ref, use])
        return uid, {uid}
    item = extra.get("motion_application") or {}
    from scripts.v21_motion_applications import valid_motion_supports
    paths = item.get("supports", [])
    if (session.get("motion_application_version") not in (2, 3) or session.get("scoped_use_version") not in (4, 5, 6)
            or item.get("event") != ref or not paths or not valid_motion_supports(item)):
        raise ValueError("Expected a disjoint pair of confirmed motion proofs from this application")
    removed = {"motion-selected": paths[:1], "motion-alternate": paths[1:], "motion-both": paths}[use]
    cuts = set(removed)
    if not set(paths) - cuts:
        cuts.add(item["control"])
    return removed, cuts


def parse_withdrawal(value):
    import re

    if not isinstance(value, str) or not re.fullmatch(r"[1-9][0-9]{0,18}/(?:[0-9a-f]{64}|motion-(?:selected|alternate|both))", value):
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
            or type(budget) is not int or budget < 1 or session.get("scoped_use_version") not in (2, 3, 4, 5, 6)):
        raise ValueError("Different, unbounded or combined scoped intervention")
    if parse_withdrawal(value)[1].startswith("motion-") and (
            session.get("motion_application_version") not in (2, 3) or session.get("motion_priority_version") != 1
            or session["scoped_use_version"] not in (4, 5, 6) or execution.get("frozen_evaluation")
            or any(k in execution or k in session for k in ("withhold_motion_priority_sequence",
                                                             "withhold_motion_grant_sequence", "withhold_regulation_sequence"))):
        raise ValueError("Motion proof withdrawal requires a single verified paid application")


def scoped_verdict(check, event):
    row = check.get("scoped_settlement")
    if row is None:
        return None
    statuses = {u["judgment"]["status"] for u in row["updates"]}
    scopes = sorted({f["scope"] for f in row["facts"]})
    classification = ("no_constructed_use" if not scopes else "frozen_read" if not statuses else
                      "requires_revision" if statuses & {"refuted", "conflict"} else
                      "published" if "supported" in statuses else "unresolved")
    verdict = dict(root=receipt_root(event), scopes=scopes, classification=classification, settlement=digest(row))
    if "motion_application" in row:
        applied = row["motion_application"]
        verdict["application"] = dict(control=applied["control"], resolution=applied["resolution"],
                                      result=applied["control_outcome"], selected=applied["selected"])
    if "request" in row or "payment" in row:
        paid = row.get("payment", {})
        verdict["goal"] = dict(pending=row.get("request", {}).get("id"), settled=paid.get("request"),
                               result=paid.get("result"), resolutions=len(paid.get("resolutions", ())))
    return verdict
