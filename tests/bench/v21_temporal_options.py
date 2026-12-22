"""Verify timing proposals on old prefixes. Unissued commands have no outcome."""

import json
import sys
from pathlib import Path

from scripts.check_v13_process import public_response, check_command_binding
from scripts.v14_effect_alternatives import confirmation_groups, record_confirmation_group
from scripts.v14_public_prefix import continuous_history
from scripts.v20_target_audit import require
from scripts.v21_operator_monitor import verify_primitive_menu
from scripts.v21_receipt_dimensions import encoded
from scripts.v21_response_clocks import trace
from scripts.v21_response_operator import Screen
from scripts.v21_timing_probes import context, settle, opportunities
from scripts.v21_timing_effects import reset_condition


def replay(public, report, *, origins=False):
    history = []
    previous = None
    received = {}
    groups = confirmation_groups(json.loads((public / "learning" / "session.json").read_bytes()))
    deadlines = {}
    checked = []
    rows = iter(report["rows"])
    for event in sorted((json.loads(f.read_bytes()) for f in (public / "events").glob("*.json")),
                        key=lambda e: e["sequence"]):
        ref, action = event["event_id"], event["action"]
        require(ref not in received and (previous[0]["event_id"] if previous else None) == event["before_ref"],
                "Temporal prefix changed")
        check_command_binding(public, event, report["game"], previous=previous)
        prior = previous[1] if previous else None
        if action["id"]:
            key = event["command_ref"] + ".json"
            decision = json.loads((public / "decisions" / key).read_bytes())
            screen = history[-1][3] if history else Screen(prior["frame"][-1])
            screen.origin = event["before_ref"]
            screen.context = context(prior)
            ordinal = decision["task_arbitration"]["service_index"]
            _, sweeps = verify_primitive_menu(decision, prior, (history, screen), deadlines, ordinal)
            menu = decision["primitive_menu"]
            options = opportunities(history, screen, menu["scheduled"])
            row = next(rows, None)
            wanted = dict(sequence=event["sequence"], before=event["before_ref"], action=action,
                          menu=menu, options=options)
            if origins:
                source = previous[0]
                screen.initial = reset_condition(source if source["action"]["id"] == 0 else None, event, prior)
                wanted["initial"] = history[0][2].initial if history else None
            require(row and encoded(wanted) == encoded({k: v for k, v in row.items() if k != "judgment"}),
                    "Temporal options changed before a response")
        response = public_response(public, event)
        require(response["game_id"] == report["game"], "Wrong game")
        if action["id"]:
            check = json.loads((public / "checks" / key).read_bytes())
            record_confirmation_group(groups, event, decision, check, received.__getitem__)
            if schedule := (check.get("intervention_feedback") or {}).get("schedule"):
                deadlines[prior["levels_completed"], action["id"]] = (schedule["repeats"], schedule["eligible_at"])
            judgment = None
            if action["id"] in options:
                ticket = dict(primary=False, question="replay", test=options[action["id"]])
                judgment = settle(ticket, event, prior, response, groups, initial=wanted.get("initial", ...))
            require("judgment" in row and encoded(judgment) == encoded(row["judgment"]), "Unissued or altered outcome")
            if options:
                checked.append((event["sequence"], sorted(options.keys()-sweeps.keys()), action["id"],
                                (judgment or {}).get("matches"), (judgment or {}).get("origin"),
                                (judgment or {}).get("intervention"), (judgment or {}).get("conditional_excluded")))
            if continuous_history(event, prior, response):
                after = Screen(response["frame"][-1])
                after.timing = len(response["frame"]) > 1
                after.ticks = trace(screen, after)
                history.append((ref, (action["id"], action.get("x", -1), action.get("y", -1)), screen, after))
            else:
                history.clear()
        else:
            history.clear()
            if prior is None or prior["state"] == "GAME_OVER" or prior["levels_completed"] != response["levels_completed"]:
                deadlines.clear()
        received[ref] = previous = (event, response)
    require(next(rows, None) is None, "Extra temporal option")
    return checked


if __name__ == "__main__":
    origins = sys.argv[1] == "--check-reset"
    args = sys.argv[2:] if origins else sys.argv[1:]
    for directory, item in zip(args[1:], json.loads(Path(args[0]).read_bytes()), strict=True):
        print(Path(directory).name, replay(Path(directory), item, origins=origins))
