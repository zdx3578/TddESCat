"""Re-rank frozen V21 proposals with only reopened, ready queries added to their service round."""
import argparse
import json
from pathlib import Path

from scripts.v14_public_prefix import ordered_event_paths
from scripts.v14_public_windows import original_run_status
from scripts.v20_target_audit import load, require
from scripts.v21_queries import audit
from tests.bench.check_real_public import frozen_history_priority, frozen_offer_ranking


def compare_round(arb, service):
    """Hold continuation priorities and all other recorded offers fixed."""
    extra = {p["question"] for p in service if p["reopened"] and p["ready"] and not p["in_round"]}
    if not extra:
        return None
    offers = [p for p in arb["candidates"] if p["ready"]]
    questions = {p["question"] for p in offers}
    ranked = (set(arb.get("ranking_ready", arb["ready"])) & questions) or questions
    require(extra <= questions - ranked and all(
        p["reason"] == "probe_blocked_query" and not p["control"] and p["subject"][-1]["reopened"]
        for p in offers if p["question"] in extra), "Only reopened evidence probes may enter the comparison")
    priority = frozen_history_priority(arb)
    compatible = arb.get("service_vote_version") == 1

    def winner(eligible):
        result, _, _ = frozen_offer_ranking(offers, eligible, arb["service_index"], priority=priority,
                                            compatible=compatible, arbitration=arb)
        return {key: result[key] for key in ("question", "action", "reason")}

    actual = winner(ranked)
    require(all(arb["choice"][k] == v for k, v in actual.items()), "Cannot reproduce original service round")
    proposed = winner(ranked | extra)
    return dict(added=sorted(extra), actual=actual, hypothetical=proposed,
                changed=actual["action"] != proposed["action"], selected_added=proposed["question"] in extra)


def probe(public):
    state = original_run_status(public)
    require(state["launch_identity"] == "verified" and state["state"] in ("FINISHED", "FAILED")
            and load(public / "learning/session.json")["frozen"] is False, "Expected a stopped ordinary capture")
    events = [load(p) for p in ordered_event_paths(public)]
    prefix = [dict(event=e["event_id"], command=e["command_ref"], response=e["response_blob"], sequence=e["sequence"])
              for e in events]
    checked = audit(public, prefix=prefix)
    index = {r["event"]: r for r in checked["trace"]}
    paid = [e for e in events if e["action"]["id"]]
    require(len(index) + len(checked["isolated_dispatches"]) == len(paid), "Incomplete paid prefix")
    rows = []
    for step, event in enumerate(paid, 1):
        row = index.get(event["event_id"])
        if not row or not any(p["reopened"] and p["ready"] and not p["in_round"] for p in row["service"]):
            continue
        digest = event["dispatch"]["decision_sha256"]
        decision = load(public / "decisions" / (event["command_ref"] + ".json"), digest)
        result = compare_round(decision["task_arbitration"], row["service"])
        rows.append(dict(step=step, event=event["event_id"], decision_sha256=digest, **result))
    return dict(scope="offline_reopened_round_only", game=public.parent.name,
                commit=state["implementation_commit"], capture_state=state["state"],
                ordinary=len(paid), compared=len(rows), changed=sum(r["changed"] for r in rows),
                selected_added=sum(r["selected_added"] for r in rows), hypothetical_outcome=None, comparisons=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    args = parser.parse_args()
    print(json.dumps(probe(args.public), indent=2))
