"""Reopen a payment prefix without expanding its authority beyond paid commands."""
import json
from hashlib import sha256

from scripts.v14_public_prefix import (checked_payment_seal, ordered_event_paths, public_blob,
                                       read_public_check, read_public_file)
from scripts.v22_finite_capabilities import FiniteAudit
from scripts.v22_generated_methods import MethodReview, review_method_payment
from scripts.v22_generated_reads import GeneratedReadAudit
from scripts.v22_generated_routes import RouteReview
from scripts.v22_operational import digest, require
from scripts.v22_receipts import observation
from scripts.v22_revision_study import verified_methods
from tests.bench.v21_common_online import binding, classify
from tests.bench.v22_transfer_evidence import load, verify_receipt_files
from tests.bench.v22_transfer_receipts import signed


def focused(state, key):
    proof = state.proofs
    require(key in proof.readers and proof.readers[key]["method"], "missing focused generated reader")
    reader = proof.readers[key]
    failures = [u for u in proof.failures.values() if u["id"] == key]
    corrections = []
    for r in proof.readers.values():
        if r["failure"] and r["parent"] == reader["method"]:
            for site in r["members"]:
                old = proof.resolve_failure(r, site)
                if old["id"] == key:
                    selected = [c for c, p in proof.claims.items() if any(
                        u["id"] == r["id"] and u["member"] == site for u in p["teachers"])]
                    corrections.append(dict(member=site, corrected=r["id"], ports=r["ports"],
                        sequence=r["sequence"], ordinal=r["ordinal"], program=r["program"], evidence=r["events"],
                        outcome=proof.first_payment.get(r["id"]), claimed_by=selected))
    # A later proof can replace the original one. Separate a reached definition,
    # an invocation using the challenged proof, and a paid downstream result.
    claims = {c: proof.claims[c] for c in sorted(proof.challenged.get(key, set()))}
    affected = {p["id"] for p in claims.values()}
    supplements = {c: p for c, p in proof.claims.items() if p["id"] in affected and c not in claims}
    downstream = []
    for r in proof.readers.values():
        if r["method"] in affected:
            downstream.append(dict(id=r["id"], purpose=r["purpose"], ports=r["ports"], sequence=r["sequence"],
                ordinal=r["ordinal"], method=r["method"], claim=r["claim"], used_challenged_proof=r["claim"] in claims,
                outcomes=dict(proof.uses[r["id"]]), first_support=proof.first_payment.get(r["id"]),
                first_unknown=proof.first_unknown.get(r["id"])))
    return dict(id=key, origin=proof.explain(key), payments=dict(proof.uses[key]), failures=failures,
                corrections=corrections, revised_method=bool(claims), claims=claims,
                other_proofs=supplements, descendants=downstream)


def review_public(public, receipts, manifest, history, focus=None):
    writer = load(manifest.parent, manifest.name)
    verifier = writer["verifier"]
    summary = load(receipts, "summary.json")
    steps = load(receipts, "steps.json")
    session = load(public, "learning/session.json")
    game = summary["game"]
    require(verifier["dirty"] is False and game == public.parent.name
            and session["common_action_version"] == summary["protocol"] == writer["config"]["solver_protocol"] == 57
            and not session["frozen"] and len(steps) == summary["actions"] > 0, "wrong trial, protocol or payment count")
    # Older partial diagnostics write receipts directly in the game folder.
    # Never pretend the old writer sealed files that it did not.
    if "receipt_evidence" in summary:
        from scripts.v22_receipts import receipt_evidence
        require(receipt_evidence(receipts) == summary["receipt_evidence"], "changed payment evidence")
    else:
        verify_receipt_files(None, dict(commit=verifier["commit"], verifier=verifier), summary)

    from scripts.v22_phase_contract import public_reader_contracts
    strict, projected, available = public_reader_contracts(public, verifier["commit"])
    reads = GeneratedReadAudit(strict_regions=strict, strict_projection=projected, strict_availability=available)
    finite, routes = FiniteAudit(), RouteReview()
    review = MethodReview()
    state = None
    prior = previous = None
    prefix = digest([game])
    cases, proof_files = [], []
    remaining = 0
    for path in ordered_event_paths(public):
        if len(cases) == len(steps):
            require(summary["partial"], "unreviewed payment after sealed episode")
            remaining += 1
            continue
        event, checksum = signed(public, "events/"+path.name)
        data = json.loads(public_blob(public, event["response_blob"]))
        cmd = binding(event["action"])
        require(data["game_id"] == game and event["event_id"] == path.stem
                and event["completion"] == "confirmed", "foreign payment")
        proof_files.append([path.name, checksum, event["response_blob"]])
        if not cmd[0]:
            reads.reset()
            routes.reset()
        else:
            name = event["command_ref"]+".json"
            decision, seal = signed(public, "decisions/"+name)
            raw = read_public_file(public, "checks/"+name)[0]
            require(prior and previous == decision["before_ref"] == event["before_ref"]
                    and decision["action"] == event["action"] and seal == event["dispatch"]["decision_sha256"]
                    and steps[len(cases)]["event"] == event["event_id"], "changed command or payment order")
            proof_files[-1].extend([seal, sha256(raw).hexdigest()])
            checked_payment_seal(public, session, decision, event, seal, sha256(raw).hexdigest())
            check = read_public_check(public, name, raw=raw)
            boundary = classify(prior, event, data)
            continuous = boundary == "continuous"
            if continuous and not decision.get("adjacent_effect"):
                boundary = "isolated_probe"
            routes.verify(event, decision, check, prior, data, boundary, reads.samples, len(cases)+1, prefix)
            reads.verify(event, decision, check, prior, data, boundary)
            finite.verify(event, decision, check, prior, data, boundary, reads.predictions)
            value = review_method_payment(review, event, decision, check, prior, data, cmd, continuous)
            row = dict(event=event["event_id"])
            if value is not None:
                plan, paid = decision["generated_methods"], check["generated_methods"]
                if state is None:
                    state = history(plan["version"])
                args = (event["sequence"], previous, event["event_id"], paid["group"], list(cmd),
                        prior["frame"][-1], data["frame"], continuous, decision, check)
                state.observe(args, plan, paid)
                row.update(generated_methods=value, method_evidence=review.evidence)
            cases.append(row)
        prior, previous = data, event["event_id"]
        prefix = digest([prefix, cmd, observation(data)])
    require(prefix == summary["last_prefix"], "different action prefix")
    expected = verified_methods(summary, steps, cases)
    require(state is not None and state.proofs.counts["used"] == expected.get("used", 0),
            "missing method population")
    result = state.report()
    if focus:
        result["focus"] = focused(state, focus)
    return dict(scope="paid_public_prefix", game=game, commit=verifier["commit"], protocol=state.ledger.version,
                prefix=prefix, checked=len(cases), partial=summary["partial"], events_beyond_prefix=remaining,
                receipt_evidence=summary.get("receipt_evidence"), sources=digest(proof_files),
                source_files=proof_files, result=result, control_authority=False)
