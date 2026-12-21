"""Check the proposed slot probes, with and without prioritization on a frozen prefix."""
import argparse
import json
from pathlib import Path

from scripts.v14_public_prefix import continuous_history
from scripts.v20_target_audit import load, require
from scripts.v21_slot_routes import observe_outcome
from scripts.v21_slot_probes import slot_probes, verify_slot_probes, encoded
from tests.bench.check_real_public import frozen_offer_ranking, frozen_history_priority


def compare(arbitration, probes, version, prior, history, sources):
    if not arbitration:
        return
    offers = [p for p in arbitration["candidates"] if p["ready"]]
    ready = set(arbitration.get("ranking_ready", arbitration["ready"]))
    def rank():
        return frozen_offer_ranking(
            offers, ready, arbitration["service_index"], priority=frozen_history_priority(arbitration),
            compatible=arbitration.get("service_vote_version") == 1, arbitration=arbitration)[0]
    require(rank() == arbitration["choice"], "Original ranking cannot be reproduced")
    for p in offers:
        cmd = p["action"]
        point = cmd.get("x"), cmd.get("y")
        if (p["source"] == "intervention" and p["reason"] == "probe_visible_object"
                and point in probes and not p["control"]):
            p["slot_probes"] = probes[point]
    verify_slot_probes(dict(slot_probe_version=version, frozen=False),
                       dict(task_arbitration=arbitration, query_batch={}), sources, prior, history)
    return rank()["action"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("public", type=Path)
    args = parser.parse_args()
    rows = {r["sequence"]: r for r in map(json.loads, args.log.read_text().splitlines())}
    public = args.public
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
            probes = slot_probes(sources, prior, history)
            expected = {tuple(x["slot_probes"][0]["target"]): x["slot_probes"] for x in original["selected"]}
            require(probes.keys() == expected.keys() and all(encoded(probes[k]) == encoded(expected[k]) for k in probes),
                    "Slot rebind differs between implementations")
            decision = load(public / "decisions" / cmd)
            alternative = compare(decision.get("task_arbitration"), probes, 1, prior, history, sources)
            print(json.dumps(dict(sequence=seq, probes=list(probes), observed=key, proposed=alternative)))
        blob = event["response_blob"]
        response = load(public / "blobs" / blob, blob)
        receipts[event["event_id"]] = event, response
        if key["id"]:
            feedback = load(public / "checks" / cmd).get("public_relation_feedback") or {}
            if "public_outcome" in feedback and feedback["public_outcome"]:
                observe_outcome(sources, feedback["public_outcome"], event, receipts.__getitem__)
        if key["id"] and continuous_history(event, prior, response):
            history.append((event["event_id"], (key["id"], key.get("x", -1), key.get("y", -1)), None, None))
        else:
            history.clear()
        prior = response
        if not rows:
            break
    require(not rows, "Unmatched experiments")


if __name__ == "__main__":
    main()
