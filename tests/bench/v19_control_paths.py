"""Recheck paid routes and spatial sources against sealed actions from v19_query_cost.

This supplements the original run report. It never replays a command or
attributes a later decision to a grant merely because one was issued.
"""
import argparse
from collections import Counter
from functools import lru_cache
import json
from pathlib import Path

from scripts.v14_effect_alternatives import ConfirmationGroups, source_assessment
from scripts.v14_public_validation import (
    checked_contact_candidates, checked_contact_receipt, checked_terminal_visual_offers,
    checked_visual_continuations, checked_visual_preparation, public_response,
)
from scripts.v19_query_cost import verified_bytes
from scripts.v19_recursive_review import contact_use, retry_summary
from scripts.v19_spatial_replication import checked_replication


def spatial_opportunities(offers, controls):
    """Count later *offers* for the original scope, including unserved ones.

    The evidence that qualifies a use arrives after its own decision. A
    repeated scope with a retraction is still a revisit, never an adoption.
    """
    admitted, by_scope = {}, {}
    for r in controls:
        if not r["issued"]:
            continue
        if r["issued"] in admitted:
            raise ValueError("A spatial grant was issued twice")
        admitted[r["issued"]] = r
        by_scope.setdefault(r["scope"], []).append(r["step"])
    matches = []
    for item in offers:
        grant = item["grant"]
        origin = admitted.get(grant)
        if grant and (not origin or origin["step"] >= item["step"] or origin["scope"] != item["scope"]):
            raise ValueError("Spatial offer does not have a prior matching grant")
        prior = [n for n in by_scope.get(item["scope"], ()) if n < item["step"]]
        if prior:
            matches.append(dict(item, prior=prior))
    return dict(offers=len(offers), distinct_scopes=len({r["scope"] for r in offers}),
                later_matches=matches, ready_adoptions=sum(bool(m["grant"]) and m["ready"] for m in matches),
                paid_adoptions=sum(bool(m["grant"]) and m["paid"] for m in matches))


def audit(public, rows):
    events = [r["event"] for r in rows]
    positions = {e: i for i, e in enumerate(events, 1)}
    if len(events) != len(positions) or not events:
        raise ValueError("Expected unique settled actions")
    contacts, samples, groups, controls = {}, {}, ConfirmationGroups(), []

    @lru_cache(maxsize=32)
    def receipt(ref):
        e = json.loads((public / "events" / (ref + ".json")).read_bytes())
        if e["event_id"] != ref or e["completion"] != "confirmed":
            raise ValueError("Unconfirmed route receipt")
        return e, public_response(public, e)

    known = set()
    confirmation = None
    offers = []
    for i, row in enumerate(rows, 1):
        ref = row["event"]
        event, response = receipt(ref)
        before = event["before_ref"]
        prior_event, prior = receipt(before)
        if (row["before"] != before or event["action"] != row["action"]
                or event["dispatch"]["decision_sha256"] != row["decision_sha256"]
                or (before not in known and prior_event["action"]["id"] != 0)
                or (prior_event["action"]["id"] and before != events[i-2])):
            raise ValueError("Disconnected action or changed decision")
        known.add(before)
        name = event["command_ref"] + ".json"
        decision = json.loads(verified_bytes(public, Path("decisions") / name, row["decision_sha256"]))
        check = json.loads(verified_bytes(public, Path("checks") / name, row["check_sha256"]))
        if decision["task_arbitration"].get("spatial_start_version") != 4:
            raise ValueError("Expected contact identity protocol v4")
        arb = decision["task_arbitration"]
        for proposal in arb["candidates"]:
            use, rejection = proposal.get("control_use"), proposal.get("control_refutation")
            if proposal["source"] != "spatial" or not (use or rejection):
                continue
            if use and (rejection or use["mode"] != ("adopt" if use["grant"] else "validate")):
                raise ValueError("Inconsistent spatial offer")
            offers.append(dict(step=i, scope=(use or rejection)["scope"], question=proposal["question"],
                               ready=proposal["ready"], paid=proposal["question"] in arb["served"],
                               grant=use and use["grant"], refuted=bool(rejection)))
        checked_contact_candidates(decision, prior, known, samples, receipt)
        if check.get("contact_feedback"):
            checked_contact_receipt(samples, event, prior, response, check["contact_feedback"], receipt)
        if event["prediction_ref"] != event["command_ref"]:
            raise ValueError("Unexpected prediction for the contact")
        prediction = json.loads(verified_bytes(public, Path("predictions") / name, event["dispatch"]["prediction_sha256"]))
        if prior_event["action"]["id"] == 0:
            confirmation = None
        checked_visual_continuations(decision, event, prior_event, prior, confirmation,
                                     required=True, frontier_experiments=True)
        checked_terminal_visual_offers(decision, event, prior, confirmation)
        confirmation = checked_visual_preparation(decision, check, prediction, event, prior, response, receipt,
                                                   frontier_experiments=True)
        c = contact_use(decision, check, event, prior=prior, response=response)
        if c:
            for rejection in c.get("rejections", []):
                old = contacts.get(rejection["event"])
                if (not old or not old["endpoint"] or old["outcome"] != "blocked"
                        or old["binding"] != c["binding"] or old["signature"] != rejection["signature"]):
                    raise ValueError("Detached contact rejection")
            contacts[ref] = dict(step=i, **c)
        if row["confirmation_group"] != (check.get("repeat_confirmation") or {}).get("origin", ref):
            raise ValueError("Changed confirmation group")
        groups[ref] = row["confirmation_group"]
        uses = {x["question"]: x["control_use"] for x in decision["question_contracts"] if "control_use" in x}
        results = check["control_qualifications"]
        if sorted(uses) != [r["question"] for r in results]:
            raise ValueError("Control settlement lost a reader")
        for r in results:
            use = uses[r["question"]]
            if use["definition"]["owner"] != "spatial":
                continue
            proof = checked_replication(use, decision.get("spatial_replication_version", 0), receipt)
            if (r["event"] != ref or r["group"] != groups[ref] or r["scope"] != use["scope"]
                    or proof.get("replication_proof") != r.get("replication_proof")):
                raise ValueError("Detached spatial proof")
            if r["representative"] != r["question"]:
                continue
            members = [uses[k] for k in r["aliases"]]
            original = source_assessment(groups, ref, {e for m in members for e in m["training"]})
            replicas = [m.get("replication") for m in members]
            checked = source_assessment(groups, ref, {e for p in replicas for e in p["reads"]}) if all(replicas) else None
            if r.get("admitted") and not (r["source_outside"] and r["status"] == "supported"
                                          and (original["source_outside"] or checked and checked["source_outside"])):
                raise ValueError("Grant has no independent evidence")
            controls.append(dict(step=i, event=ref, scope=r["scope"], status=r["status"],
                                 original=original["source_status"], replica=checked and checked["source_status"],
                                 witnesses=sorted({positions[w] for p in replicas if p for w in p["witnesses"]}),
                                 outside=r["source_outside"], issued=(r.get("admitted") or {}).get("id"),
                                 used=(r.get("grant") or {}).get("id"), withdrawn=r.get("withdrawal")))
        known.add(ref)
    return dict(actions=len(rows), contacts=list(contacts.values()), **retry_summary(events, contacts),
                spatial_scopes=len(controls), original=dict(Counter(c["original"] for c in controls)),
                replicas=dict(Counter(c["replica"] or "unavailable" for c in controls)),
                spatial_grants=sum(bool(c["issued"]) for c in controls), controls=controls,
                spatial_opportunities=spatial_opportunities(offers, controls))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("cost", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = audit(args.public, json.loads(args.cost.read_bytes())["actions"])
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
