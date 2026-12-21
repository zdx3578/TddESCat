"""Check the proposed slot probes, with and without prioritization on a frozen prefix."""
import argparse
import json
from pathlib import Path

from scripts.v14_public_prefix import continuous_history
from scripts.v20_target_audit import load, require
from scripts.v21_slot_routes import observe_outcome
from scripts.v21_permutation_plans import proposals, verify_plans
from scripts.v21_response_operator import Screen
from scripts.v21_slot_probes import slot_probes, verify_slot_probes, encoded, slot_reopen
from tests.bench.check_real_public import frozen_offer_ranking, frozen_history_priority


def compare(arbitration, probes, version, prior, history, sources, plans=None, plan_version=2):
    if not arbitration:
        return
    offers = [p for p in arbitration["candidates"] if p["ready"]]
    ready = set(arbitration.get("ranking_ready", arbitration["ready"]))
    def rank():
        return frozen_offer_ranking(
            offers, ready, arbitration["service_index"], priority=frozen_history_priority(arbitration),
            compatible=arbitration.get("service_vote_version") == 1, arbitration=arbitration)[0]
    require(rank() == arbitration["choice"], "Original ranking cannot be reproduced")
    # Replace all descriptors on a copy, including a former request to
    # seek a missing actuator that now has a legal continuation.
    arbitration = dict(arbitration, candidates=[p.copy() for p in arbitration["candidates"]])
    offers = [p for p in arbitration["candidates"] if p["ready"]]
    for p in arbitration["candidates"]:
        if plans is not None:
            p.pop("permutation_probe", None)
        p.pop("slot_probes", None)
        cmd = p["action"]
        point = cmd.get("x"), cmd.get("y")
        if (p["source"] == "intervention" and p["reason"] == "probe_visible_object"
                and point in probes and not p["control"]):
            p["slot_probes"] = probes[point]
        if (plans and p["source"] == "intervention" and p["reason"] == "probe_visible_object"
                and point in plans and not p["control"]):
            p["permutation_probe"] = plans[point]
    if plans is not None:
        if not (arbitration.get("branch_continuations") or arbitration.get("history_continuations") or any(
                p["question"] in ready and (p["control"] or p["source"] == "repeat_confirmation") for p in offers)):
            ready.update(p["question"] for p in offers
                         if (p.get("permutation_probe") or {}).get("purpose") in ("test_composition", "seek_uncovered_site"))
        operator = 35 if plan_version >= 5 else 17 if plan_version >= 4 else 11 if plan_version >= 3 else 7
        verify_plans(dict(permutation_plan_version=plan_version, response_operator_version=operator, frozen=False),
                     dict(task_arbitration=arbitration, query_batch={}), sources, prior, history)
    verify_slot_probes(dict(slot_probe_version=version, frozen=False),
                       dict(task_arbitration=arbitration, query_batch={}), sources, prior, history)
    if version >= 2:
        ready.update(slot_reopen(arbitration, offers, ready, frozen_history_priority(arbitration), True))
    return rank()["action"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("public", type=Path)
    args = parser.parse_args()
    rows = {r["sequence"]: r for r in map(json.loads, args.log.read_text().splitlines())}
    public = args.public
    session = load(public / "learning/session.json")
    receipts, sources, history = {}, {}, []
    prior = None
    for path in sorted((public / "events").glob("*.json")):
        event = load(path)
        key = event["action"]
        if event["sequence"] > max(rows):
            break
        if key["id"]:
            seq = event["sequence"]
            cmd = f"c{seq:09d}.json"
            original = rows.pop(seq)
            require(original["before"] == event["before_ref"], "Slot experiment sees another event")
            version = original.get("version", 1)
            probes = slot_probes(sources, prior, history, version=version)
            expected = {tuple(x["slot_probes"][0]["target"]): x["slot_probes"] for x in original["selected"]}
            require(probes.keys() == expected.keys() and all(encoded(probes[k]) == encoded(expected[k]) for k in probes),
                    "Slot rebind differs between implementations")
            decision = load(public / "decisions" / cmd)
            verify_plans(session, decision, sources, prior, history)
            verify_slot_probes(session, decision, sources, prior, history)
            plans = None
            plan_version = original.get("plan_version", 2)
            if "probes" in original:
                plans = proposals(sources, prior, history, version=plan_version)
                proof = {(p["action"]["x"], p["action"]["y"]): p["permutation_probe"] for p in original["probes"]}
                require(proof.keys() == plans.keys() and all(encoded(plans[k]) == encoded(proof[k]) for k in plans),
                        "Mapped assignment or shortest intervention differs")
            alternative = compare(decision.get("task_arbitration"), probes, version, prior, history, sources, plans, plan_version)
            print(json.dumps(dict(sequence=seq, probes=list(probes), observed=key, proposed=alternative,
                                  assignments=list(plans or {}))))
        blob = event["response_blob"]
        response = load(public / "blobs" / blob, blob)
        receipts[event["event_id"]] = event, response
        if key["id"]:
            feedback = load(public / "checks" / cmd).get("public_relation_feedback") or {}
            if "public_outcome" in feedback and feedback["public_outcome"]:
                observe_outcome(sources, feedback["public_outcome"], event, receipts.__getitem__)
        if key["id"] and continuous_history(event, prior, response):
            before = history[-1][3] if history else Screen(prior["frame"][-1])
            history.append((event["event_id"], (key["id"], key.get("x", -1), key.get("y", -1)),
                            before, Screen(response["frame"][-1])))
        else:
            history.clear()
        prior = response
        if not rows:
            break
    require(not rows, "Unmatched experiments")


if __name__ == "__main__":
    main()
