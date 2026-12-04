"""Independently replay the Julia typed-construction regression packet and reject changed evidence."""
import argparse
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.v14_public_validation import (
    EffectDependencyAudit, checked_query_contracts, read_open_effect_value, receipt_effect_reads, semantic_digest,
)
from tests.bench.v14_numeric_process import verified_typed_source


def replay(packet):
    value=read_open_effect_value(packet["expression"],packet["operand"],packet["before"],{})
    if value!=packet["expected"]:
        raise ValueError("Source-external prediction differs")
    with TemporaryDirectory() as tmp:
        public=Path(tmp)
        (public/"events").mkdir()
        (public/"blobs").mkdir()
        for row in packet["packets"]:
            raw=json.dumps(row["response"]).encode()
            ref=sha256(raw).hexdigest()
            (public/"blobs"/ref).write_bytes(raw)
            event={**row["event"],"response_blob":ref}
            (public/"events"/(event["event_id"]+".json")).write_text(json.dumps(event))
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
    sources = {(proof["structure"]["definition"]["stable_id"], proof["evidence_ref"], proof["question"]): proof
               for proof in packet["training_proofs"]}
    training = {sample[k] for proof in sources.values() for sample in proof["samples"] for k in ("before", "event")}
    ledger, results = {}, {}
    dependency_audits = [EffectDependencyAudit()] if any("effect_reads" in r for r in packet["traces"]) else []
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
                dependency_audits.append(EffectDependencyAudit())
        event, response = receipts[ref]
        _, prior = receipts[event["before_ref"]]
        earlier = training | {key for key,(row, _) in receipts.items() if row["sequence"] < event["sequence"]}
        decision, check, prediction = (trace[k] for k in ("decision", "check", "prediction"))
        previous = deepcopy(ledger)

        def audit(record, frozen, history):
            return checked_query_contracts(
                decision, record, frozen, event, prior, response, earlier,
                require_image=True, typed_output_feedback=history, require_typed_output_reads=True,
                control_groups=packet["groups"], read_training=lambda *key: sources[key],
            )

        facts, adopted = audit(check, prediction, ledger)
        if not facts:
            raise ValueError("No original typed output was read on " + ref)
        if dependency_audits:
            dependencies = dependency_audits[-1]
            reads = receipt_effect_reads(event,decision,check)
            if reads != trace["effect_reads"]:
                raise ValueError("Native effect reads disagree with their independently reconstructed binding")
            measured = {row["ref"]:row["status"] for row in facts}
            if check["effect_read_impacts"]:
                omitted = dict(check,effect_read_impacts=[])
                copy = deepcopy(dependencies)
                corruptions += expect_rejection(
                    lambda: copy.check(event,decision,omitted,reads,measured,packet["groups"]), "Effect impact ledger")
            dependencies.check(event,decision,check,reads,measured,packet["groups"])
        gains = check["typed_control_gains"]
        results[ref] = {"observed":len(facts),"qualification_changes":len(gains),"adopted":len(adopted)}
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
    if any((bool(results[ref]["qualification_changes"]),results[ref]["adopted"]) != status
           for ref,status in expected.items()):
        raise ValueError("Recursive control changed the admission or later use of a frozen proof")
    result = {"receipts":results,"corruptions_rejected":corruptions}
    if dependency_audits:
        dependencies = dependency_audits[0].result()
        followup, = dependencies["later_adoptions"]
        if (dependencies["unverified"] or dependencies["awaiting_later_adoption"]
                or followup["counterexample"]!="scope-parent-refuted" or followup["event"]!="scope-adopted-again"
                or followup["outcome"]!="supported"):
            raise ValueError("Parent refutation did not reach a later measured ordinary adoption")
        result["effect_dependency_audit"] = dependencies
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("packet",type=Path)
    packet=json.loads(parser.parse_args().packet.read_bytes())
    print(json.dumps(replay_control_sources(packet) if "traces" in packet else replay(packet)))
