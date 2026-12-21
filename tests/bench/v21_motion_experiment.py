"""Reconstruct the first altered motion choice without opening its response."""
import argparse
import json
from pathlib import Path

from scripts.v20_target_audit import load, require
from scripts.v21_motion_frontier import motion_offer, motion_probes
from scripts.v21_response_operator import Screen, continuous_history
from tests.bench.check_real_public import frozen_history_priority, frozen_offer_ranking


def first_change(public):
    history = []
    ref = previous = None
    steps = 0
    for path in sorted((public / "events").glob("*.json")):
        event = load(path)
        require(event["before_ref"] == ref and event["completion"] == "confirmed", "Broken public prefix")
        action = event["action"]
        ref = event["event_id"]
        if action["id"]:
            steps += 1
            decision = load(public / "decisions" / (event["command_ref"] + ".json"))
            require(decision["action"] == action and decision["before_ref"] == event["before_ref"], "Detached action")
            arb = decision.get("task_arbitration") or {}
            current = history[-1][3] if history else Screen(previous["frame"][-1])
            candidates = arb.get("candidates", [])
            require(not any("motion_probe" in o for o in candidates), "Use a capture before motion tie-breaking")
            probes = motion_probes(history, current, candidates)
            if probes and arb.get("action_comparison_version"):
                ready = set(arb.get("ranking_ready", arb["ready"]))
                old = [p for p in candidates if p["ready"]]
                priority = frozen_history_priority(arb)

                def select(offers, *, check):
                    return frozen_offer_ranking(offers, ready, arb["service_index"], priority=priority,
                                                compatible=True, arbitration=arb, check_report=check)[0]

                require(select(old, check=True) == arb["choice"], "Original arbitration differs")
                updated = [dict(o, motion_probe=probes[o["action"]["id"]])
                           if motion_offer(o) and o["action"]["id"] in probes else o for o in old]
                new = select(updated, check=False)
                if new["action"] != action:
                    return dict(game=public.parent.name, step=steps, without=action, proposed=new["action"],
                                proofs=new["motion_probe"], unissued_outcome=None)
        blob = event["response_blob"]
        response = load(public / "blobs" / blob, blob)
        if action["id"] and continuous_history(event, previous, response):
            command = (action["id"], action.get("x", -1), action.get("y", -1))
            history.append((ref, command, current, Screen(response["frame"][-1])))
        else:
            history.clear()
        previous = response
    return dict(game=public.parent.name, step=None, through=steps)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", nargs="+", type=Path)
    for public in parser.parse_args().public:
        print(json.dumps(first_change(public)), flush=True)
