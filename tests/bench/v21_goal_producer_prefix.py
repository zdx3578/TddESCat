"""Verify a recovered goal batch and its original downstream command on a paid prefix."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import tomllib

from scripts.check_v13_process import check_command_binding, public_response
from scripts.v14_public_prefix import ordered_event_paths, read_public_file
from scripts.v21_goal_producers import GoalProducerAudit, verify_batch
from tests.bench.check_real_public import frozen_history_priority, frozen_offer_ranking


def census(public, row):
    cfg = tomllib.loads(read_public_file(public, "agent.toml")[0].decode())
    audit = GoalProducerAudit(dict(goal_batch_version=1), cfg)
    prior = None
    for f in ordered_event_paths(public):
        event = json.loads(f.read_bytes())
        response = public_response(public, event)
        check_command_binding(public, event, response["game_id"], previous=prior)
        if event["command_ref"] == row["id"]:
            break
        if event["action"]["id"]:
            audit.consume({}, event, prior[1], response, True)
        else:
            audit.reset()
        prior = event, response
    else:
        raise ValueError("Missing original dispatch")
    data = read_public_file(public, Path("decisions") / (row["id"] + ".json"))[0]
    if event["before_ref"] != row["before"] or sha256(data).hexdigest() != event["dispatch"]["decision_sha256"]:
        raise ValueError("Altered command prefix")
    decision = json.loads(data)
    arb = decision["task_arbitration"]
    offers = [o for o in arb["candidates"] if o["ready"]]
    choice, _, _ = frozen_offer_ranking(offers, set(arb["ranking_ready"]), arb["service_index"],
                                        priority=frozen_history_priority(arb), compatible=True,
                                        arbitration=arb, check_report=True)
    if choice != arb["choice"] or event["action"] != choice["action"]:
        raise ValueError("Recovered ballot does not match original dispatch")
    batch = row["proof"]["batch"]
    shared = [item["query"] for item in batch["inputs"] if not item["explicit"]]
    if shared != decision.get("goal_producers", {}).get("goals", []):
        raise ValueError("Input goals differ from the published sequence")
    if audit.explicit and batch["inputs"] != decision["goal_batch"]["inputs"]:
        raise ValueError("Explicit input differs from the original binding")
    result = verify_batch(batch, prior[1], row["before"], choice, audit.history, audit.limit, arb)
    arms = {(mode, screen) for mode in ("observe", "verify", "reuse") for screen in (False, True)}
    if len(row["reports"]) != len(arms):
        raise ValueError("Incomplete comparison")
    for report in row["reports"]:
        arms.remove((report["mode"], report["screen"]))
        if (report["before"] != row["before"] or report["id"] != row["id"] or
                [r["attempt"] for r in report["costs"]] != ["restored", "repeat"]):
            raise ValueError("Mismatched replay or cache boundary")
        expected = result["retained" if report["screen"] else "pairs"]
        for r in report["costs"]:
            counts = r["counters"]
            if (counts.get("goal_filter_pairs", 0) != result["pairs"] or
                    counts.get("goal_filter_retained", 0) != expected):
                raise ValueError("Original rule/goal denominator changed")
    reasons = Counter(batch["profiles"][r["profile"]]["reason"] for r in batch["rules"])
    return dict(before=row["before"], original=event["action"], question=choice["question"], source=choice["source"],
                reasons=reasons, starts=len(row["starts"]), alternatives=row["alternatives"], **result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("batch", type=Path)
    args = parser.parse_args()
    print(json.dumps(census(args.public, json.loads(args.batch.read_bytes())), sort_keys=True))
