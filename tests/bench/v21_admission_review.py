"""Attribute a common primitive to its pre-dispatch schedule on the public ledger."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from scripts.v14_public_prefix import ordered_event_paths, public_blob, read_public_file
from scripts.v21_common_actions import binding, require, verify_selection
from scripts.v21_operator_monitor import check_common_admission, reset_primitive_schedule


def inspect_admission(event, prior, decision, check, deadlines):
    """Never let the current action's feedback justify that action."""
    arb = decision.get("task_arbitration") or {}
    ticket = decision.get("adjacent_effect") or {}
    control = ticket.get("control") or {}
    check_common_admission(decision, prior, deadlines)
    command = binding(event["action"])
    row = dict(event=event["event_id"], before=event["before_ref"], command=command,
               sequence=event["sequence"], level=prior["levels_completed"], legal=prior["available_actions"],
               decision=event["dispatch"]["decision_sha256"], status=control.get("status"),
               version=ticket.get("version"), ordinal=arb.get("service_index"))
    menu = decision.get("primitive_menu")
    if menu:
        scheduled = [i for i in sorted(set(row["legal"]).intersection(range(1, 6)))
                     if row["ordinal"] >= deadlines.get((row["level"], i), (0, 0))[1]]
        require(menu["scheduled"] == scheduled and menu["ordinal"] == row["ordinal"], "changed deadline")
        row.update(menu=menu)
    if control.get("status") == "offered":
        verify_selection(decision, event)
        probe = control["probe"]
        aid = control["command"][0]
        repeats, due = deadlines.get((row["level"], aid), (0, 0))
        route = arb.get("common_route")
        comparison = route and route["without"]["choice"]
        released = bool(menu and aid in menu["presented"] and row["ordinal"] < due)
        require(aid in row["legal"] and (not menu or probe["supplied"] is (aid not in menu["presented"])),
                "lost or duplicated primitive offer")
        if comparison:
            require(route["changed_command"] is (binding(comparison["action"]) != command),
                    "detached change-of-command record")
        row.update(proposal=control["command"], purpose=control["purpose"], supplied=probe["supplied"],
                   adopted=control["adopted"], matched=control["matched"],
                   repeats=repeats, due=due, released=released,
                   premature=bool(1 <= aid <= 5 and row["ordinal"] < due and not released),
                   without=binding(comparison["action"]) if comparison else None,
                   changed=route["changed_command"] if route else None)
    schedule = (check.get("intervention_feedback") or {}).get("schedule")
    if schedule:
        require(command[0] != 6 and schedule["eligible_at"] >= row["ordinal"], "unattached schedule")
        deadlines[row["level"], command[0]] = (schedule["repeats"], schedule["eligible_at"])
        row.update(schedule=schedule)
    return row


def tally(rows):
    result = Counter()
    for row in rows:
        result["actions"] += 1
        result["ordinary"] += 1 <= row["command"][0] <= 6
        result["scheduled_updates"] += "schedule" in row
        if "proposal" not in row:
            continue
        result["proposed"] += 1
        for key in ("supplied", "adopted", "matched", "released", "premature"):
            result[key] += row[key]
        result["compared"] += row["changed"] is not None
        result["changed"] += row["changed"] is True
        result["premature_adopted"] += row["premature"] and row["adopted"]
        result["premature_changed"] += row["premature"] and row["changed"] is True
        result["premature_changed_adopted"] += row["premature"] and row["adopted"] and row["changed"] is True
    return dict(result)


def review(public):
    session = json.loads((public/"learning/session.json").read_bytes())
    rows, deadlines = [], {}
    prior = previous = None
    for entry in ordered_event_paths(public):
        event = json.loads(entry.read_bytes())
        require(event["completion"] == "confirmed" and entry.stem == event["event_id"], "unconfirmed receipt")
        response = json.loads(public_blob(public, event["response_blob"]))
        if event["action"]["id"]:
            require(previous == event["before_ref"] and event["action"]["id"] in prior["available_actions"],
                    "unbound command")
            name = event["command_ref"] + ".json"
            dispatch, _ = read_public_file(public, Path("decisions")/name)
            require(sha256(dispatch).hexdigest() == event["dispatch"]["decision_sha256"], "changed dispatch")
            # The schedule is an inline top-level field, independent of the
            # potentially large effect-query table checked by audit_game.
            raw, _ = read_public_file(public, Path("checks")/name)
            row = inspect_admission(event, prior, json.loads(dispatch), json.loads(raw), deadlines)
            row.update(response=event["response_blob"], check=sha256(raw).hexdigest())
            rows.append(row)
        else:
            reset_primitive_schedule(deadlines, prior, response)
        previous, prior = entry.stem, response
    return dict(game=prior["game_id"], protocol=session["common_action_version"], totals=tally(rows), rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("public", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = review(args.public)
    with args.output.open("x") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")
    print(result["game"], result["totals"])
