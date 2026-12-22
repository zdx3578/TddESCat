"""Read-only opportunity census over the same sealed public prefixes as the scope checks."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from scripts.check_v13_process import check_command_binding, public_response
from scripts.v14_public_prefix import ordered_event_paths, read_public_file
from scripts.v21_phase_partitions import phase_partitions
from scripts.v21_scoped_claims import receipt_root


def compare(public):
    previous = None
    rows = []
    for path in ordered_event_paths(public):
        event = json.loads(path.read_bytes())
        answer = public_response(public, event)
        check_command_binding(public, event, answer["game_id"], previous=previous)
        if event["action"]["id"] != 0:
            name = event["command_ref"] + ".json"
            data, _ = read_public_file(public, Path("decisions") / name)
            if sha256(data).hexdigest() != event["dispatch"]["decision_sha256"]:
                raise ValueError("Changed pre-action evidence")
            isolated = b'"isolated_probe"' in data and "isolated_probe" in json.loads(data)
            recorded = phase_partitions(event, previous[1], answer, isolated=isolated)
            rows.append(dict(event=event["event_id"], root=receipt_root(event), isolated=isolated, partitions=recorded))
        previous = event, answer
    return dict(public=str(public), actions=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("public", type=Path, nargs="+")
    args = parser.parse_args()
    runs = [compare(folder) for folder in args.public]
    for run in runs:
        entries = [p for r in run["actions"] for p in r["partitions"]]
        print(run["public"], len(run["actions"]), sum(bool(r["partitions"]) for r in run["actions"]),
              Counter((e["witness"]["evidence"]["origin"], e["witness"]["side"]) for e in entries),
              sum(len(e["members"]) for e in entries))
    with args.report.open("x") as f:
        json.dump(runs, f, separators=(",", ":"))
