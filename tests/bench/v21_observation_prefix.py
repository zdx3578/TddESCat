"""Read potential questions on paid prefixes. Never score retrospective reads as solver use."""
import argparse
import json
from hashlib import sha256
from pathlib import Path

from scripts.check_v13_process import check_command_binding, public_response
from scripts.v14_public_prefix import ordered_event_paths, read_public_file
from scripts.v21_unclaimed import ObservationAudit


def census(public, *, role_questions=False):
    audit = ObservationAudit()
    previous = None
    rows = []
    for path in ordered_event_paths(public):
        event = json.loads(path.read_bytes())
        response = public_response(public, event)
        check_command_binding(public, event, response["game_id"], previous=previous)
        if event["action"]["id"]:
            name = event["command_ref"] + ".json"
            data, _ = read_public_file(public, Path("decisions") / name)
            if sha256(data).hexdigest() != event["dispatch"]["decision_sha256"]:
                raise ValueError("Missing public decision")
            decision = json.loads(data)
            if role_questions:
                decision["unclaimed_version"] = 2
            before = previous[1]
            pending = [] if "isolated_probe" in decision else audit.pending(before, event["before_ref"])
            selected = [(None, p) for p in pending if p["action"] == event["action"]]
            check = json.loads(read_public_file(public, Path("checks") / name)[0])
            expected = audit.settle(before, response, event, decision, check, selected)
            rows.append(dict(event=event["event_id"], pending=pending, expected=expected))
        previous = event, response
    print(public, len(rows), sum(map(lambda x: len(x["pending"]), rows)), dict(audit.stats))
    return dict(public=str(public), rows=rows, role_questions=role_questions)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("public", type=Path, nargs="+")
    parser.add_argument("--role-questions", action="store_true")
    args = parser.parse_args()
    result = [census(p, role_questions=args.role_questions) for p in args.public]
    with args.report.open("x") as f:
        json.dump(result, f, separators=(",", ":"))
