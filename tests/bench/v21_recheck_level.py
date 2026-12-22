"""Reconstruct an unbroken public receipt prefix before auditing level handoffs."""

import argparse
import json
from pathlib import Path

from scripts.check_v13_process import check_command_binding, parameter_key, public_response
from scripts.v21_level_handoffs import LevelHandoffs, require
from scripts.v21_scoped_claims import dispatch_uses


def read(public):
    events = sorted((json.loads(p.read_bytes()) for p in (public / "events").glob("*.json")),
                    key=lambda e: e["sequence"])
    actual = sorted(entry["sequence"] for f in (public / "commands").glob("*.json")
                    if (entry := json.loads(f.read_bytes()))["kind"] in ("reset", "action")
                    and entry["completion"] == "confirmed")
    require(actual == [e["sequence"] for e in events] and events, "incomplete event chain")
    session = json.loads((public / "learning" / "session.json").read_bytes())
    require(session["scoped_use_version"] >= 2 and session["raw_action_dispatch_version"] == 1,
            "requires sealed scoped dispatches")
    known = {}
    previous = None
    handoffs = LevelHandoffs()
    for event in events:
        name = event["command_ref"] + ".json"
        ref = event["event_id"]
        prior = previous[1] if previous else None
        response = public_response(public, event)
        game = events[0]["version_refs"]["game"]
        require(ref not in known and event["before_ref"] == (previous[0]["event_id"] if previous else None)
                and event["version_refs"]["game"] == response["game_id"] == game
                and parameter_key(response["action_input"]) == parameter_key(event["action"]),
                "wrong echo, session or predecessor")
        check_command_binding(public, event, game, previous=previous)
        if event["action"]["id"]:
            require(event.get("dispatch") and prior and event["action"]["id"] in prior["available_actions"],
                    "missing pre-dispatch seal or illegal command")
        data = {}
        if handoffs.pending and event["action"]["id"]:
            decision = json.loads((public / "decisions" / name).read_bytes())
            check = json.loads((public / "checks" / name).read_bytes())
            # This narrow reader has no publication catalog. Do not infer
            # constructed-proof ownership from a claim about the dispatch.
            require(not any(q.get("output_reads") and q.get("qualification_origin")
                            for q in decision.get("effect_declarations", ())),
                    "constructed proof requires full diagnostic verification")
            uses = dispatch_uses(decision)
            require(uses == decision["scoped_uses"], "changed first readers")
            data = dict(decision=decision, check=check, uses=uses)
        handoffs.observe(event, prior, response, known.__getitem__, **data)
        previous = event, response
        known[ref] = previous
    return dict(game=game, events=len(events), **handoffs.report())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("public", type=Path, nargs="+")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    results = [read(public) for public in args.public]
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(results, out, ensure_ascii=False, sort_keys=True, indent=2)
    for result in results:
        print(result["game"], result["boundaries"], result["paid"], result["waiting"])


if __name__ == "__main__":
    main()
