"""Independently replay the Julia typed-construction regression packet and reject changed evidence."""
import argparse
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.v14_effect_control_evidence import EffectControlEvidence
from scripts.v14_public_validation import (
    EffectDependencyAudit, checked_query_contracts, checked_question_outcomes, checked_residual_omission_offers,
    output_observation_proofs, read_open_effect_value, receipt_effect_reads, required_open_refutations,
    residual_omission_probe, semantic_digest, typed_publication_training_reads,
)
from tests.bench.v14_numeric_process import verified_typed_source


def write_receipts(public, packets):
    (public / "events").mkdir()
    (public / "blobs").mkdir()
    for row in packets:
        raw = json.dumps(row["response"]).encode()
        ref = sha256(raw).hexdigest()
        (public / "blobs" / ref).write_bytes(raw)
        event = dict(row["event"], response_blob=ref)
        (public / "events" / (event["event_id"] + ".json")).write_text(json.dumps(event))


def replay(packet):
    value=read_open_effect_value(packet["expression"],packet["operand"],packet["before"],{})
    if value!=packet["expected"]:
        raise ValueError("Source-external prediction differs")
    with TemporaryDirectory() as tmp:
        public=Path(tmp)
        write_receipts(public, packet["packets"])
        row=packet["evidence"]
        proof=row["typed_evidence"]
        verified_typed_source(public,proof,row["events"],row["stable_id"])
        for field in ("rows","phase","read"):
            wrong=deepcopy(proof)
            window=wrong["samples"][0]["observed_windows"][0]
            if field=="rows":
                window[field].pop()
            elif field=="phase":
                window[field]+=1
            else:
                window[field]="false-range"
            wrong["evidence_ref"]=semantic_digest(wrong["samples"])
            try:
                verified_typed_source(public,wrong,row["events"],row["stable_id"])
            except ValueError:
                continue
            raise ValueError("Accepted a changed source "+field)
    return {"heldout":value,"source_events":len(proof["samples"]),"corruptions_rejected":3}


def replay_control_sources(packet):
    receipts = {row["event"]["event_id"]: (row["event"], row["response"]) for row in packet["packets"]}
    published = [{"stable_id":p["structure"]["definition"]["stable_id"], "typed_evidence":p}
                 for p in packet["training_proofs"]]
    read_training = output_observation_proofs(None, evidence=published)
    training = set().union(*(typed_publication_training_reads(p) for p in packet["training_proofs"]))
    ancestry = packet.get("typed_prediction_training_version") == 1
    parent_comparisons = packet.get("parent_prediction_comparison_version") == 1
    ledger, results = {}, {}
    choice_rechecks = any("effect_choice_context" in r["decision"] for r in packet["traces"])
    same_receipt = packet.get("effect_read_dependencies_version") == 3

    def dependencies():
        return EffectDependencyAudit(track_choices=choice_rechecks, same_receipt=same_receipt)

    dependency_audits = ([dependencies()]
                         if any("effect_reads" in r for r in packet["traces"]) else [])
    control_evidence = EffectControlEvidence() if dependency_audits and choice_rechecks else None
    corruptions = 0

    def expect_rejection(audit, reason):
        try:
            audit()
        except ValueError as error:
            if reason in str(error):
                return 1
            raise
        raise ValueError("Accepted a changed control source")

    for trace in packet["traces"]:
        ref = trace["event"]
        if ref == "scope-independent-support":
            ledger.clear()
            if dependency_audits:
                dependency_audits.append(dependencies())
        event, response = receipts[ref]
        _, prior = receipts[event["before_ref"]]
        if control_evidence is not None and (control_evidence.session_start is None or ref == "scope-independent-support"):
            control_evidence.start_session(event["before_ref"])
        earlier = training | {key for key,(row, _) in receipts.items() if row["sequence"] < event["sequence"]}
        decision, check, prediction = (trace[k] for k in ("decision", "check", "prediction"))
        previous = deepcopy(ledger)

        def audit(record, frozen, history, declared=decision):
            return checked_query_contracts(
                declared, record, frozen, event, prior, response, earlier,
                require_image=True, typed_output_feedback=history, require_typed_output_reads=True,
                control_groups=packet["groups"], read_training=read_training, require_training_ancestry=ancestry,
                require_parent_comparisons=parent_comparisons,
            )

        facts, adopted = audit(check, prediction, ledger)
        switched = ref in ("scope-changed-command", "scope-first-use-switched")
        if not facts and not switched:
            raise ValueError("No original typed output was read on " + ref)
        if dependency_audits:
            audit_state = dependency_audits[-1]
            reads = receipt_effect_reads(event,decision,check)
            if reads != trace["effect_reads"]:
                raise ValueError("Native effect reads disagree with their independently reconstructed binding")
            measured = {row["ref"]:row["status"] for row in facts}
            inputs = dict(prior=prior, history=[prior["action_input"]["id"]])

            def reconstruct(d, c, audit=audit_state):
                return audit.check(event,d,c,reads,measured,packet["groups"],**inputs)

            if check["effect_read_impacts"]:
                omitted = dict(check,effect_read_impacts=[])
                copy = deepcopy(audit_state)
                corruptions += expect_rejection(
                    lambda: reconstruct(decision,omitted,copy), "Effect impact ledger")
            if ref == "scope-first-use-refuted":
                own, = check["effect_read_impacts"]
                reduced = dict(check,effect_read_impacts=[dict(own,causes=own["causes"][:-1])])
                rebound = dict(check,effect_read_impacts=[dict(own,source_event="scope-independent-support")])
                for amended in (reduced,rebound):
                    corruptions += expect_rejection(
                        lambda: reconstruct(decision,amended,deepcopy(audit_state)), "Effect impact ledger")
            if switched:
                recheck, = decision["effect_choice_rechecks"]
                stale = dict(decision,effect_choice_rechecks=[dict(recheck,basis=recheck["original"])])
                corruptions += expect_rejection(
                    lambda: reconstruct(stale,check,deepcopy(audit_state)), "withdrawn proof")
                omitted = dict(decision,effect_choice_rechecks=[])
                corruptions += expect_rejection(
                    lambda: reconstruct(omitted,check,deepcopy(audit_state)), "omitted an affected candidate")
                missing_action = dict(omitted,candidates=[p for p in decision["candidates"] if p["action"]!=recheck["action"]])
                corruptions += expect_rejection(
                    lambda: reconstruct(missing_action,check,deepcopy(audit_state)), "lost a legal ranked command")
                other_frame = dict(decision,effect_choice_context=dict(decision["effect_choice_context"],scene="unrelated"))
                corruptions += expect_rejection(
                    lambda: reconstruct(other_frame,check,deepcopy(audit_state)), "original before state")
                wrong_winner = deepcopy(decision)
                wrong_winner["task_arbitration"]["choice"]["action"] = recheck["action"]
                corruptions += expect_rejection(
                    lambda: reconstruct(wrong_winner,check,deepcopy(audit_state)), "actual frozen winner")
            impacts = reconstruct(decision,check)
            if control_evidence is not None:
                confirmed = [ref for ref in adopted if measured.get(ref) == "supported"]
                verdict = "L" if check["typed_control_gains"] else "R" if confirmed else "F"
                closed = dict(verdict=verdict, independent=True, confirmed_control=confirmed)
                sealed = dict(event, response_blob=sha256(json.dumps(response).encode()).hexdigest())
                control_evidence.observe(sealed, decision, closed, {}, ledger, packet["groups"], impacts,
                                         read_training, read_training)
        gains = check["typed_control_gains"]
        if parent_comparisons and dependency_audits and ref == "scope-support":
            for grant in gains:
                derived = dependency_audits[-1].feedback[grant["definition"], grant["qualification"]]
                if derived["control_validation"] != grant["current"]:
                    raise ValueError("The recheck ledger lost the original parent distinction")
        results[ref] = {"observed":len(facts),"qualification_changes":len(gains),"adopted":len(adopted)}
        if parent_comparisons and ref == "scope-support":
            q = next(q for q in decision["effect_declarations"] if q.get("parent_predictions") and q["semantics"]=="sufficient")
            key = q["query_ref"]
            for remove in (False,True):
                declared, forecast = deepcopy(decision), deepcopy(prediction)
                changed = next(q for q in declared["effect_declarations"] if q["query_ref"]==key)
                pre = forecast["predicted_values"]["claim-"+key]
                if remove:
                    del changed["parent_predictions"]
                    del pre["parent_predictions"]
                else:
                    changed["parent_predictions"][0]["value"] = [12,0]
                    pre["parent_predictions"] = changed["parent_predictions"]
                corruptions += expect_rejection(lambda: audit(check,forecast,deepcopy(previous),declared),
                                                "differ from the original frozen outputs")
            changed = deepcopy(check)
            row = next(r for r in changed["effect_query_checks"] if r["query_ref"]==key)
            row["parent_comparison"]["comparisons"][0]["outcome"] = "shared_support"
            corruptions += expect_rejection(lambda: audit(changed,prediction,deepcopy(previous)),
                                            "did not follow the original confirmed output")
        if parent_comparisons and ref == "scope-adopted":
            declared, forecast = deepcopy(decision), deepcopy(prediction)
            proof, = declared["adopted_proofs"]
            key = proof["query_ref"]
            assert proof["control_validation"]["parent_distinctions"]
            del proof["control_validation"]["parent_distinctions"]
            forecast["predicted_values"]["control-proof-"+key] = proof
            corruptions += expect_rejection(lambda: audit(check,forecast,deepcopy(previous),declared),"source-qualified")
        if ref == "scope-repeat-parent-training":
            archived = next(q for q in decision["effect_declarations"] if q["semantics"] == "sufficient")
            key = archived["query_ref"]
            source_group = packet["groups"][ref]
            for corruption, reason in (
                ("remove_ancestor", "changed its original prediction ancestors"),
                ("change_parent_proof", "changed its original prediction ancestors"),
                ("omit_parent_source", "omitted its prediction ancestors' training reads"),
                ("omit_actual_read", "omitted its prediction ancestors' training reads"),
            ):
                declared, forecast = deepcopy(decision), deepcopy(prediction)
                q = next(q for q in declared["effect_declarations"] if q["query_ref"] == key)
                origin = q["qualification_origin"]
                if corruption == "remove_ancestor":
                    del origin["ancestor_evidence"]
                elif corruption == "change_parent_proof":
                    origin["ancestor_evidence"][0]["evidence"] = "0"*64
                elif corruption == "omit_parent_source":
                    q["reads"].remove(source_group)
                    origin["read_count"] -= 1
                    origin["read_sha256"] = semantic_digest(q["reads"][:origin["read_count"]])
                else:
                    forecast["event_reads"].remove(source_group)
                forecast["predicted_values"]["claim-"+key]["qualification_origin"] = origin
                corruptions += expect_rejection(lambda: audit(check,forecast,deepcopy(previous),declared), reason)
        if adopted:
            proof, = decision["adopted_proofs"]
            lost = deepcopy(prediction)
            lost["event_reads"].remove(proof["control_validation"]["event"])
            corruptions += expect_rejection(lambda: audit(check,lost,deepcopy(previous)), "source-qualified")
        if gains:
            omitted = dict(check,typed_control_gains=[])
            corruptions += expect_rejection(lambda: audit(omitted,prediction,deepcopy(previous)), "held-out result")

    expected = {
        "scope-repeat-training": (False, 0), "scope-support": (True, 0), "scope-adopted": (False, 1),
        "scope-revalidate": (True, 0), "scope-adopted-again": (False, 1),
    }
    if ancestry:
        expected["scope-repeat-parent-training"] = (False, 0)
    if any((bool(results[ref]["qualification_changes"]),results[ref]["adopted"]) != status
           for ref,status in expected.items()):
        raise ValueError("Recursive control changed the admission or later use of a frozen proof")
    result = {"receipts":results,"corruptions_rejected":corruptions}
    if control_evidence is not None:
        evidence = control_evidence.result([row for audit in dependency_audits for row in audit.choices])
        linked = [row for row in evidence["validations"] if row["event"] == "scope-support"
                  and row.get("first_adoption", {}).get("event") == "scope-adopted"]
        first = linked[0] if len(linked) == 1 else None
        followup = next((r for r in (first or {}).get("counterexamples", ())
                         if r["event"] == "scope-parent-refuted"), None)
        if (first is None or first["question"] is not None or first["qualification_ended"] != "scope-parent-refuted"
                or followup is None or followup["next_choice"]["event"] != "scope-changed-command"):
            raise ValueError("Ordinary qualification did not reach its adopted and revised control use")
        if parent_comparisons:
            port, = first["ports"]
            separated = set(port["validation"].get("parent_distinctions", ()))
            if not separated or not separated <= {source["definition"] for source in port["ancestors"]}:
                raise ValueError("Ordinary qualification lost its independently distinguished parent prediction")
        other = [row for row in evidence["validations"] if row["event"] == "scope-other"]
        if not other or any("qualification_ended" in row for row in other):
            raise ValueError("The counterexample withdrew an unrelated ordinary qualification")
        result["ordinary_control_lineage"] = dict(
            grant=first["event"], adoption=first["first_adoption"]["event"],
            counterexample=followup["event"], next_choice=followup["next_choice"]["event"])
        if same_receipt:
            failed = [(row, impact) for row in evidence["validations"] if row["event"] == "scope-independent-support"
                      for impact in row["counterexamples"] if impact["event"] == "scope-first-use-refuted"]
            if len(failed) != 1:
                raise ValueError("The ordinary qualification lost its refuted first use")
            row, impact = failed[0]
            if (row["adoption_count"] or impact["affected_use"]["outcome"] != "refuted"
                    or impact["next_choice"]["event"] != "scope-first-use-switched"):
                raise ValueError("The refuted first use was counted as confirmed or lost its next choice")
    if dependency_audits:
        original = dependency_audits[0].result()
        followup, = original["later_adoptions"]
        if (original["unverified"] or original["awaiting_later_adoption"]
                or followup["counterexample"]!="scope-parent-refuted" or followup["event"]!="scope-adopted-again"
                or followup["outcome"]!="supported"):
            raise ValueError("Parent refutation did not reach a later measured ordinary adoption")
        if choice_rechecks:
            decision, = original["next_choices"]
            if (original["awaiting_next_choice"] or decision["counterexample"]!="scope-parent-refuted" or
                    decision["event"]!="scope-changed-command" or decision["candidate"]!={"id":1} or
                    decision["actual"]!={"id":2} or not decision["changed_action"] or not decision["blockers"] or
                    decision["surviving_basis"] or decision["adopted"]):
                raise ValueError("The next confirmed choice lost the rejected old option or its actual winner")
        result["effect_dependency_audit"] = original
        if same_receipt:
            own = dependency_audits[1].result()
            decision, = own["next_choices"]
            impact, = own["same_receipt_impacts"]
            if (own["unverified"] or own["awaiting_next_choice"] or own["awaiting_later_adoption"]!=[impact] or
                    decision["impact"]!=impact or decision["counterexample"]!="scope-first-use-refuted" or
                    decision["event"]!="scope-first-use-switched" or decision["candidate"]!={"id":1} or
                    decision["actual"]!={"id":2} or not decision["changed_action"] or len(decision["blockers"])!=2 or
                    results["scope-first-use-refuted"]["adopted"]!=1):
                raise ValueError("The original failed use did not reach a later independently checked choice")
            result["same_receipt_dependency_audit"] = own
    return result


def replay_residual_omissions(packet):
    from scripts.v14_public_validation import output_observation_proofs

    publication = packet["proof"]
    proof = publication["typed_evidence"]
    proofs = output_observation_proofs(None, evidence=[publication])
    receipts = {row["event"]["event_id"]: (row["event"], row["response"]) for row in packet["packets"]}
    statuses = ("retained_supported", "omitted_supported", "both_refuted", "training_group")
    results = []
    rejected = 0
    with TemporaryDirectory() as tmp:
        public = Path(tmp)
        write_receipts(public, packet["packets"])

        def verify(ref, digest, origin):
            original = proofs(ref, digest, origin)
            verified_typed_source(public, original, publication["events"], ref)

        def reject(call, reason):
            try:
                call()
            except ValueError as error:
                if reason in str(error):
                    return 1
                raise
            raise ValueError("Accepted a changed omission comparison")

        for record, status in zip(packet["records"], statuses, strict=True):
            event, response = receipts[record["event"]]
            _, prior = receipts[event["before_ref"]]
            earlier = set(receipts) - {record["event"]}
            groups = {record["event"]: packet["training_group"]} if status == "training_group" else {}
            reads = {ref for query in record["claims"] for ref in query["reads"]}

            def audit(source, confirmation_groups=groups, event_reads=reads):
                return checked_query_contracts(
                    dict(adopted_proofs=[], effect_declarations=source["claims"]),
                    dict(effect_query_checks=source["checks"]), dict(predicted_values=source["values"], event_reads=event_reads),
                    event, prior, response, earlier, require_image=True, require_typed_output_reads=True,
                    typed_output_feedback={}, learn_typed_outputs=False, control_groups=confirmation_groups,
                    read_training=proofs, residual_receipt=receipts.__getitem__, validate_residual_proof=verify)

            audit(record)
            comparisons = [row["residual_omissions"] for row in record["checks"] if "residual_omissions" in row]
            if not comparisons or any(result != comparisons[0] for result in comparisons):
                raise ValueError("Original guards disagreed on their bound omission comparison")
            comparison = comparisons[0]
            if [r["status"] for r in comparison["results"]] != [status]:
                raise ValueError("Original omission packet lost its expected case")
            results.append(dict(event=record["event"], actual=comparison["actual"], status=status))
            if status == "retained_supported":
                missing = deepcopy(record)
                for row in [*missing["claims"], *missing["values"].values(), *missing["checks"]]:
                    row.pop("residual_omissions", None)
                rejected += reject(lambda: audit(missing), "frozen source pair")
                witness = proof["input_partition"]["minimality"]["omissions"][0]
                original_action = witness["action"]
                witness["action"] = [7, -1, -1]
                rejected += reject(lambda: audit(missing), "omission witnesses")
                witness["action"] = original_action
                rejected += reject(lambda: audit(record, event_reads=reads - {witness["events"][0]}), "event reads")
                moved = deepcopy(record)
                for row in [*moved["claims"], *moved["values"].values()]:
                    if "residual_omissions" in row:
                        row["residual_omissions"]["rivals"][0]["expected"][0] += 1
                rejected += reject(lambda: audit(moved), "frozen source pair")
                altered = deepcopy(record)
                result = next(row["residual_omissions"] for row in altered["checks"] if "residual_omissions" in row)
                result["actual"][0] += 1
                rejected += reject(lambda: audit(altered), "original receipt or confirmation group")
                source = public / "events" / (proof["samples"][0]["event"] + ".json")
                saved = source.read_bytes()
                changed = dict(json.loads(saved), action={"id": 7})
                source.write_text(json.dumps(changed))
                rejected += reject(lambda: audit(record), "source receipt, phase or cutoff")
                source.write_bytes(saved)
            elif status == "training_group":
                rejected += reject(lambda: audit(record, {}), "original receipt or confirmation group")

        outcomes = []
        if "experiments" in packet:
            release = public / "publication"
            release.mkdir()
            content = json.dumps(dict(evidence=[publication])).encode()
            identity = sha256(content).hexdigest()
            (release / ("construction-" + identity + ".json")).write_bytes(content)
            (release / "current.json").write_text(json.dumps(dict(construction=identity)))
            observed = set()
            for record, status in zip(packet["experiments"], (statuses[3], *statuses[:3]), strict=True):
                ref = record["event"]
                response = receipts[ref][1]
                event = json.loads((public / "events" / (ref + ".json")).read_bytes())
                _, prior = receipts[event["before_ref"]]
                earlier = set(receipts) - {ref}
                groups = {ref: packet["training_group"]} if status == "training_group" else {}
                decision = record["decision"]
                check = dict(effect_query_checks=record["checks"], question_settlement=record["settlement"])
                prediction = dict(predicted_values=record["values"],
                                  event_reads={r for q in decision["effect_declarations"] for r in q["reads"]})

                def audit_experiment(d, c):
                    checked_residual_omission_offers(d, event, prior, observed)
                    readings = {}
                    facts, _ = checked_query_contracts(d, c, prediction, event, prior, response, earlier,
                        require_image=True, require_typed_output_reads=True, typed_output_feedback={},
                        learn_typed_outputs=False, control_groups=groups, read_training=proofs,
                        residual_receipt=receipts.__getitem__, validate_residual_proof=verify,
                        residual_omission_readings=readings)
                    settled = checked_question_outcomes(d, c, event, prior, response, (), facts,
                        prediction=prediction, residual_omission_readings=readings)
                    return readings, settled

                readings, settled = audit_experiment(decision, check)
                contract, = decision["question_contracts"]
                probe = contract["residual_omission_probe"]
                actual = readings[probe["query"]]["actual"]
                if [r["status"] for r in readings[probe["query"]]["results"]] != [status]:
                    raise ValueError("Original active omission question lost its comparison")
                repairs = required_open_refutations(public, event, decision, check)
                expected = [probe["query"]] if status in ("both_refuted", "omitted_supported") else []
                if [q["query_ref"] for queries in repairs.values() for q in queries] != expected:
                    raise ValueError("Residual omission refutation did not reach its original condition owner")
                if status == "training_group":
                    changed = deepcopy(check)
                    changed["question_settlement"]["questions"][0].update(status="resolved", reason="residual_omission_observed")
                    rejected += reject(lambda: audit_experiment(decision, changed), "contradicts its own public observations")
                elif status == "retained_supported":
                    lost = deepcopy(decision)
                    lost["task_arbitration"]["candidates"].remove(lost["task_arbitration"]["choice"])
                    rejected += reject(lambda: audit_experiment(lost, check), "was never offered")
                    doubled = deepcopy(decision)
                    doubled["task_arbitration"]["candidates"].append(doubled["task_arbitration"]["choice"])
                    rejected += reject(lambda: audit_experiment(doubled, check), "scope, eligibility")
                    moved = deepcopy(decision)
                    moved["question_contracts"][0]["residual_omission_probe"]["query"] = "unfrozen-query"
                    rejected += reject(lambda: audit_experiment(moved, check), "original bound predictions")
                elif status == "omitted_supported":
                    changed = deepcopy(check)
                    row = next(r for r in changed["effect_query_checks"] if r["query_ref"] == probe["query"])
                    row.update(status="supported", agreement="supported")
                    rejected += reject(lambda: audit_experiment(decision, changed), "effect verdict differs")
                declarations = {q["query_ref"]: q for q in decision["effect_declarations"]}
                observed.update(residual_omission_probe(declarations[q])["scope"]
                                for q, result in readings.items() if result["actual"] is not None)
                if status == "retained_supported":
                    rejected += reject(lambda: audit_experiment(decision, check), "scope, eligibility")
                outcomes.append(dict(event=ref, value=actual, outcome=settled[contract["question"]], required_repairs=len(repairs)))
    report = dict(receipts=results, corruptions_rejected=rejected)
    if "experiments" in packet:
        report["experiments"] = outcomes
    return report


def replay_prepared_residual(packet):
    from types import SimpleNamespace

    from scripts.v14_public_validation import (
        checked_frontier_continuation, checked_frontier_preparations, output_observation_proofs,
    )
    from tests.bench.v14_program_process import CoverageHistory, Fairness

    rows = packet["rows"]
    training = packet["training"]
    publication = packet["proof"]
    proofs = output_observation_proofs(None, evidence=[publication])
    receipts = {r["event"]["event_id"]: (r["event"],r["response"]) for r in [*training,*rows]}
    receipt = receipts.__getitem__
    coverage, routes = CoverageHistory(), {}
    fairness = Fairness()
    evidence = SimpleNamespace(record=lambda *args: None)
    preps = {r["event"]: r for r in packet["preps"]}
    alternatives = packet.get("alternatives", ())
    confirmed_alternatives = []
    rejected = 0

    def reject(read, reason):
        try:
            read()
        except ValueError as error:
            if reason in str(error):
                return 1
            raise
        raise ValueError("Accepted a changed residual preparation")

    def check_service(event,record):
        arb = record["decision"]["task_arbitration"]
        if record["waiting"]:
            candidates = {p["question"]:p for p in arb["candidates"]}
            fairness.remaining = {q:candidates[q] for q in record["waiting"]}
        check = dict(question_settlement=record["settlement"])
        rejected = 0
        if arb["branch_continuations"]:
            changed = deepcopy(record["decision"])
            changed["task_arbitration"]["branch_continuations"] = []
            rejected = reject(lambda: deepcopy(fairness).consume(event,changed,check,evidence),
                              "lost its service slot")
        fairness.consume(event,record["decision"],check,evidence)
        return rejected

    with TemporaryDirectory() as tmp:
        public = Path(tmp)
        write_receipts(public, [*training,*rows])

        def verify(ref, digest, origin):
            verified_typed_source(public, proofs(ref,digest,origin), publication["events"], ref)

        for row in rows[1:-1]:
            event, response = row["event"], row["response"]
            if event["action"]["id"] == 0:
                coverage.previous = None
                continue
            _, prior = receipt(event["before_ref"])
            record = preps.get(event["event_id"])
            if record is not None:
                decision = record["decision"]
                preparations = [c for c in decision["question_contracts"] if "frontier_preparation" in c]
                contract, = [c for c in preparations if "residual" in c["frontier_preparation"]["question"]]
                proof = contract["frontier_preparation"]
                target = proof["question"]["residual"]
                branched = "policy_sha256" in proof
                reads = set()
                for c in preparations:
                    preparation = c["frontier_preparation"]
                    if "policy_sha256" in preparation:
                        policy = preparation["policy"]
                        steps = preparation["branches"] if policy is None else [
                            b for n in policy["nodes"].values() for b in n["branches"]]
                    else:
                        steps = preparation["steps"]
                    reads.update(r for step in steps for r in (step["before"],step["event"]))
                reads.update([target["observation"], *target["reads"], *proof["executed"]])

                def audit(candidate, route_index, source_reads=reads, *, continuation=record.get("continuation"),
                          observed_event=event, observed_response=response, settlement=record["settlement"]):
                    prepared = {} if continuation is not None else None
                    answers = checked_frontier_preparations(candidate,observed_event,prior,observed_response,receipt,coverage,{},
                        required=True,residual_routes=route_index,output_proofs=proofs,validate_residual_proof=verify,
                        allow_branches=branched,continuations=prepared)
                    check = dict(question_settlement=settlement)
                    if prepared is not None:
                        check["public_relation_feedback"] = dict(frontier_continuation=continuation)
                        checked_frontier_continuation(candidate,check,observed_event,answers,prepared,route_index)
                    return checked_question_outcomes(candidate,check,observed_event,prior,observed_response,(),(),
                        prediction=dict(event_reads=source_reads),frontier_preparations=answers)

                def change_preparation(edit):
                    changed = deepcopy(decision)
                    chosen = next(c for c in changed["question_contracts"] if c["question"] == contract["question"])
                    offer = next(p for p in changed["task_arbitration"]["candidates"] if p["question"] == chosen["question"])
                    edit(chosen["frontier_preparation"])
                    offer["frontier_preparation"] = chosen["frontier_preparation"]
                    return changed

                if proof["executed"]:
                    rejected += reject(lambda: audit(decision, {}), "without a confirmed predecessor")
                    if branched:
                        jumped = change_preparation(lambda p: p.update(node=1))
                        rejected += reject(lambda: audit(jumped, deepcopy(routes)), "without a confirmed predecessor")
                else:
                    def alter_comparison(p):
                        p["question"]["residual"]["comparison"]["rivals"][0]["expected"][0] += 1
                    changed = change_preparation(alter_comparison)
                    rejected += reject(lambda: audit(changed, {}), "did not separate the two original predictions")
                    if branched:
                        def drop_branch(p):
                            root = p["policy"]["nodes"][str(p["node"])]
                            root["branches"].pop()
                            p["branches"] = root["branches"]
                            p["policy_sha256"] = semantic_digest(p["policy"])
                        dropped = change_preparation(drop_branch)
                        rejected += reject(lambda: audit(dropped, {}), "omitted a witnessed successor")

                        def increase_rank(p):
                            p["policy"]["nodes"][str(p["node"])]["rank"] += 1
                            p["policy_sha256"] = semantic_digest(p["policy"])
                        ranked = change_preparation(increase_rank)
                        rejected += reject(lambda: audit(ranked, {}), "did not compute its witnessed rank")
                rejected += reject(lambda: audit(decision, deepcopy(routes), ()), "did not settle its own frozen receipt")
                if "continuation" in record:
                    changed = dict(record["continuation"],question="unserved")
                    rejected += reject(lambda: audit(decision, deepcopy(routes), continuation=changed),
                                       "did not adopt its first supported frozen route")
                    if len(decision["task_arbitration"]["frontier_route_questions"]) > 1:
                        changed_order = deepcopy(decision)
                        changed_order["task_arbitration"]["frontier_route_questions"].reverse()
                        rejected += reject(lambda: audit(changed_order, deepcopy(routes)),
                                           "lost its ordered frozen preparations")
                for alternative in alternatives:
                    control_event, control_response = alternative["row"]["event"], alternative["row"]["response"]
                    if control_event["before_ref"] != event["before_ref"]:
                        continue
                    other_routes = deepcopy(routes)
                    adopted = alternative["continuation"]["question"]
                    observed = audit(alternative["decision"], other_routes, continuation=alternative["continuation"],
                                     observed_event=control_event, observed_response=control_response,
                                     settlement=alternative["settlement"])
                    if (observed[adopted] != ("resolved","frontier_step_observed")
                            or control_event["event_id"] in other_routes):
                        raise ValueError("A co-served branch displaced the observed ordinary preparation")
                    confirmed_alternatives.append(control_event["event_id"])
                if audit(decision, routes)[contract["question"]] != ("resolved","frontier_step_observed"):
                    raise ValueError("Original residual preparation did not reach its witnessed successor")
                if branched:
                    rejected += check_service(event,record)
            coverage.consume(event, {}, {}, prior, response)

        record = packet["completed"]
        event, response = receipt(record["event"])
        _, prior = receipt(event["before_ref"])
        decision = record["decision"]
        contract, = [c for c in decision["question_contracts"] if "prepared_residual_omission" in c]
        chain = contract["prepared_residual_omission"]
        reads = {r for q in decision["effect_declarations"] for r in q["reads"]}
        reads.update([chain["observation"], *chain["executed"]])
        prediction = dict(predicted_values=record["values"],event_reads=reads)
        rejected += reject(lambda: checked_residual_omission_offers(decision,event,prior,set(),
            residual_routes={},prediction=prediction), "did not reach its prepared public input")
        rejected += reject(lambda: checked_residual_omission_offers(decision,event,prior,set(),
            residual_routes=routes,prediction=dict(event_reads=[])), "lost its original preparation reads")
        if not checked_residual_omission_offers(decision,event,prior,set(),residual_routes=routes,prediction=prediction):
            raise ValueError("Original prepared residual experiment was not served")
        check = dict(effect_query_checks=record["checks"],question_settlement=record["settlement"])
        readings = {}
        facts, _ = checked_query_contracts(decision, check, prediction, event, prior, response, set(receipts)-{record["event"]},
            require_image=True,require_typed_output_reads=True,typed_output_feedback={},learn_typed_outputs=False,
            control_groups={},read_training=proofs,residual_receipt=receipt,validate_residual_proof=verify,
            residual_omission_readings=readings)
        outcome = checked_question_outcomes(decision,check,event,prior,response,(),facts,
            prediction=prediction,residual_omission_readings=readings)[contract["question"]]
        if "policy_sha256" in chain:
            rejected += check_service(event,record)
    return dict(steps=chain["executed"],event=record["event"],outcome=outcome,corruptions_rejected=rejected,
                confirmed_alternatives=confirmed_alternatives)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("packet",type=Path)
    packet=json.loads(parser.parse_args().packet.read_bytes())
    if "preps" in packet:
        reader = replay_prepared_residual
    elif "traces" in packet:
        reader = replay_control_sources
    else:
        reader = replay_residual_omissions if "records" in packet else replay
    print(json.dumps(reader(packet)))
