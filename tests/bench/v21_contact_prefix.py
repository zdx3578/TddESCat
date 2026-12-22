"""Reread paid public commands with current click distinctions, without dispatch."""
import argparse
import json
from collections import Counter
from pathlib import Path

from scripts.check_v13_process import check_command_binding, public_response
from scripts.v14_public_prefix import continuous_history, ordered_event_paths
from scripts.v21_response_operator import Screen, clocks, forecast, pulse_bounds
from scripts.v21_scoped_claims import receipt_root


def contacts(public):
    previous = None
    history, queries = [], []
    for path in ordered_event_paths(public):
        event = json.loads(path.read_bytes())
        answer = public_response(public, event)
        check_command_binding(public, event, answer["game_id"], previous=previous)
        action = event["action"]
        command = (action["id"], action.get("x", -1), action.get("y", -1))
        if action["id"] == 0:
            history.clear()
        else:
            prior = previous[1]
            screen = history[-1][3] if history else Screen(prior["frame"][-1])
            screen.available_actions = prior.get("available_actions")
            if action["id"] == 6:
                op = forecast(history, event["before_ref"], screen, command, version=49)
                queries.append(dict(event=event["event_id"], root=receipt_root(event), domain=op.get("domain")))
            if continuous_history(event, prior, answer):
                after = Screen(answer["frame"][-1])
                if len(answer["frame"]) > 1:
                    after.phases = clocks.phase_changes(prior, answer)
                    after.pulse = pulse_bounds(prior, answer)
                history.append((event["event_id"], command, screen, after))
            else:
                history.clear()
        previous = event, answer
    return dict(public=str(public), queries=queries)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("public", type=Path, nargs="+")
    args = parser.parse_args()
    runs = [contacts(path) for path in args.public]
    for run in runs:
        domains = [r["domain"] for r in run["queries"] if r["domain"]]
        print(run["public"], len(run["queries"]), Counter(d["reason"] for d in domains),
              sum(len(d.get("separation", {}).get("deletions", ())) for d in domains))
    with args.report.open("x") as f:
        json.dump(runs, f, separators=(",", ":"))
