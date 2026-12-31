"""Read-only receipt audit with an independently reconstructed frozen input."""

import argparse
import json
from pathlib import Path

from scripts.check_v13_process import check_command_binding, public_response
from scripts.v21_effect_tasks import EffectAudit, require


def recheck(public, report=None, *, audit=None):
    audit = audit or EffectAudit(public)
    game = json.loads((public / "arc-source.json").read_bytes())["game_id"]
    previous = None
    if report is not None:
        require(report["game"] == game, "Unexpected game")
        rows = iter(report["rows"])
        session = dict(action_effect_task_version=1, frozen=False)
    else:
        session = json.loads((public / "learning/session.json").read_bytes())
    for path in sorted((public / "events").glob("*.json"), key=lambda p: int(p.stem.split("-c")[-1])):
        event = json.loads(path.read_bytes())
        require(event["before_ref"] == (previous[0]["event_id"] if previous else None), "Broken prefix")
        check_command_binding(public, event, game, previous=previous)
        response = public_response(public, event)
        require(response["game_id"] == game, "Wrong game")
        if not event["action"]["id"]:
            audit.reset()
        else:
            if report is None:
                f = event["command_ref"] + ".json"
                decision, check = (json.loads((public / sub / f).read_bytes()) for sub in ("decisions", "checks"))
            else:
                row = next(rows, None)
                require(row is not None, "Missing pre-action prediction")
                decision, check = dict(action_effect_task=row["contract"]), dict(action_effect_task=row["judgment"])
            audit.verify(session, decision, check, event, previous, response)
        previous = event, response
    require(report is None or next(rows, None) is None, "Unexpected action")
    return dict(game=game, **audit.report())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--replay", type=Path)
    parser.add_argument("public", type=Path, nargs="+")
    args = parser.parse_args()
    images = json.loads(args.replay.read_bytes()) if args.replay else [None] * len(args.public)
    for public, image in zip(args.public, images, strict=True):
        print(json.dumps(recheck(public, image), sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
