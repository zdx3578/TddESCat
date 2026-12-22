"""Rebuild competing timing forecasts from confirmed original public prefixes."""

import argparse
import json
from pathlib import Path

from scripts.check_v13_process import public_response, check_command_binding
from scripts.v14_effect_alternatives import confirmation_groups, record_confirmation_group
from scripts.v14_public_prefix import continuous_history
from scripts.v21_response_operator import Screen, primary_parts
from scripts.v21_response_clocks import phase_changes, trace
from scripts.v21_timing_effects import TimingAudit


def verify_step(audit, history, screen, evidence, event, prior, response, groups):
    if evidence.get("event", event["event_id"]) != event["event_id"]:
        raise ValueError("Timing result changed its public source")
    a = event["action"]
    command = (a["id"], a.get("x", -1), a.get("y", -1))
    rows = [row for row in history if row[1] == command and 1 <= command[0] <= 6]
    parts = primary_parts(history, rows, screen, True, 50)
    audit.verify(history, screen, parts, command, dict(timing_effects=evidence["contract"]),
                 dict(timing_effects=evidence["judgment"]), event, prior, response, groups)
    if continuous_history(event, prior, response):
        screen.origin = event["before_ref"]
        after = Screen(response["frame"][-1])
        if len(response["frame"]) > 1:
            after.timing = []
            phase_changes(prior, response, archive=after.timing)
        after.ticks = trace(screen, after)
        history.append((event["event_id"], command, screen, after))
    else:
        history.clear()


def recheck(public, report):
    received = {}
    history = []
    audit = TimingAudit()
    groups = confirmation_groups(json.loads((public / "learning" / "session.json").read_bytes()))
    previous = None
    rows = iter(report["rows"])
    for event in sorted((json.loads(f.read_bytes()) for f in (public / "events").glob("*.json")),
                        key=lambda e: e["sequence"]):
        ref = event["event_id"]
        response = public_response(public, event)
        if (ref in received or (previous[0]["event_id"] if previous else None) != event["before_ref"]
                or response["game_id"] != report["game"]):
            raise ValueError("Different timing prefix")
        check_command_binding(public, event, report["game"], previous=previous)
        if event["action"]["id"]:
            f = event["command_ref"] + ".json"
            decision, check = (json.loads((public / sub / f).read_bytes()) for sub in ("decisions", "checks"))
            record_confirmation_group(groups, event, decision, check, received.__getitem__)
            prior = previous[1]
            screen = history[-1][3] if history else Screen(prior["frame"][-1])
            row = next(rows, None)
            if row is None or row.get("event") != ref:
                raise ValueError("Missing timing row at " + ref)
            verify_step(audit, history, screen, row, event, prior, response, groups)
        else:
            history.clear()
        previous = event, response
        received[ref] = previous
    if next(rows, None) is not None:
        raise ValueError("Excess timing row")
    return audit.report()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("report", type=Path)
    parser.add_argument("public", nargs="+", type=Path)
    args = parser.parse_args()
    reports = json.loads(args.report.read_bytes())
    for public, report in zip(args.public, reports, strict=True):
        print(report["game"], json.dumps(recheck(public, report), ensure_ascii=False))


if __name__ == "__main__":
    main()
