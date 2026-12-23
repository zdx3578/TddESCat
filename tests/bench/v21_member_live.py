"""Read sealed membership decisions without issuing a command or refitting a model."""
import argparse
import json
from pathlib import Path

from scripts.check_v13_process import check_command_binding, public_response
from scripts.v20_target_audit import require
from scripts.v21_membership import MembershipAudit


def trace_identity(path):
    status = path.stat()
    return status.st_dev, status.st_ino, status.st_size, status.st_mtime_ns


def require_closed(stage, initial, current):
    require(stage == "closed" and initial == current,
            "Execution is still open or changed during verification, use --through for an explicit prefix")


def live_report(public, through=None):
    session = json.loads((public / "learning/session.json").read_bytes())
    log = public / "learning/execution.jsonl"
    initial = trace_identity(log) if through is None else None
    ledger = MembershipAudit(session, public)
    require(ledger.enabled, "This capture predates membership transactions")
    game = json.loads((public / "arc-source.json").read_bytes())["game_id"]
    previous = group = None
    last = 0
    for path in sorted((public / "events").glob("*.json")):
        event = json.loads(path.read_bytes())
        if through is not None and event["sequence"] > through:
            break
        check_command_binding(public, event, game, previous=previous)
        last = event["sequence"]
        if event["action"]["id"]:
            file = event["command_ref"] + ".json"
            check = json.loads((public / "checks" / file).read_bytes())
            record = json.loads((public / "decisions" / file).read_bytes())
            require(record["before_ref"] == event["before_ref"] and check["event_ref"] == event["event_id"],
                    "Different receipt or scope")
            ledger.verify(event, record.get("member_observer"), group, previous[0])
            group = (check.get("repeat_confirmation") or {}).get("group")
        else:
            group = None
        previous = (event, public_response(public, event))
    require(through is None or last == through, "Unreached cutoff")
    result = ledger.report()
    if through is not None:
        # Whole-session counter totals would include later requests.
        result.pop("execution_counters")
        if not result["counts"]["eligible"]:
            result["entry_status"] = "no_truth_only_consumer_in_prefix"
    else:
        require_closed(ledger.last_stage, initial, trace_identity(log))
        require(result["unused_activity"] == 0, "Unsettled observation outside the command chain")
    return dict(game=game, through=last, **result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("public", type=Path)
    parser.add_argument("--through", type=int)
    args = parser.parse_args()
    print(json.dumps(live_report(args.public, args.through), sort_keys=True, indent=2))
