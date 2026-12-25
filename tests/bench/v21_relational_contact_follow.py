"""Hold the next issued command fixed on both branches after a confirmed encounter."""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
from importlib.metadata import version
import json
import logging
from pathlib import Path
import sys

import numpy as np

from v21_relational_audit import geometry
from v21_relational_contact_audit import events

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from v21_adjacent_interventions import Arcade, OperationMode, archive, issue, load, observations, replay, require


def continuous(previous, header, images):
    return (header["state"] == "NOT_FINISHED" and not header["full_reset"]
            and previous["header"]["levels_completed"] == header["levels_completed"]
            and np.shape(images[-1]) == np.shape(previous["images"][-1]))


def classify(images, exposed, goal):
    values = {int(image[row][column]) for image in images for column, row in exposed}
    return bool(values - {goal["fixed"]}), bool(values - {goal["fixed"], goal["moving"]})


def follow(arcade, game, source, controls, information, evidence, costs):
    path = source / f"{game}.jsonl.gz"
    ledger = controls / path.name
    require(sha256(ledger.read_bytes()).hexdigest() == information["ledger_sha256"], "altered original comparison")
    rows = observations(path)
    trials = Counter()
    with gzip.open(ledger) as stream:
        records = map(json.loads, stream)
        require(next(records)["source_sha256"] == sha256(path.read_bytes()).hexdigest()
                and next(records)["matched"] == len(rows), "unverified public trajectory")
        for commit in records:
            trial = next(records)
            index = trial["prefix_receipts"]
            previous, selected = rows[index-1], rows[index]
            goal = commit["goal"]
            require(commit["kind"] == "commit" and trial["kind"] == "original"
                    and selected["number"] == trial["step"] == commit["step"], "trial identity")
            trials["reranked"] += 1
            if not (continuous(previous, selected["header"], selected["images"])
                    and continuous(previous, trial["header"], trial["frame"])):
                trials["boundary"] += 1
                continue
            frame = previous["images"][-1].tolist()
            regions = geometry(frame, goal, Counter(cell for row in frame for cell in row))
            hit, _, _ = events(selected["images"], goal, regions)
            if hit["first_hit"] is None:
                trials["no_contact"] += 1
                continue
            exposed = regions[1] - regions[2]
            if not exposed:
                trials["occluded"] += 1
                continue
            if not all(image[row][column] == goal["fixed"] for column, row in exposed
                       for image in (selected["images"][-1], trial["frame"][-1])):
                trials["different_initial_reference"] += 1
                continue
            if index+1 >= len(rows):
                trials["end_of_capture"] += 1
                continue
            following = rows[index+1]
            command = following["action"]
            if not (1 <= command[0] <= 6 and command[0] in trial["header"]["available_actions"]):
                trials["not_common"] += 1
                continue
            archive(evidence, "commit", game=game, step=trial["step"], original=commit["original"],
                    next_command=command, exposed=sorted(exposed))
            environment, reached, mismatch = replay(arcade, game, rows, index, "original", costs)
            require(reached == index and mismatch is None, "prefix mismatch")
            header, images = issue(environment, commit["original"], costs, "original")
            require(header == trial["header"] and np.array_equal(images, trial["frame"]), "original branch mismatch")
            extra, response = issue(environment, command, costs, "original")
            archive(evidence, "response", game=game, step=trial["step"], matched=index+1, header=extra,
                    frame=response.tolist())
            trials["issued"] += 1
            current_level = selected["header"]["levels_completed"]
            trials["selected_progress"] += int(following["header"]["levels_completed"] > current_level)
            trials["original_progress"] += int(extra["levels_completed"] > current_level)
            if not (continuous(selected, following["header"], following["images"]) and continuous(selected, extra, response)):
                trials["next_boundary"] += 1
                continue
            trials["comparable"] += 1
            selected_result = classify(following["images"], exposed, goal)
            original_result = classify(response, exposed, goal)
            for name, chosen, rival in zip(("any_change", "third_value"), selected_result, original_result):
                label = {(True, False): "selected_only", (False, True): "original_only",
                         (True, True): "both", (False, False): "neither"}[chosen, rival]
                trials[name+"_"+label] += 1
    require(trials["reranked"] == information["changes"], "missing rerank")
    return trials


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("controls", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--bundle", type=Path, required=True)
    args = parser.parse_args()
    identity = load(args.capture / "identity.json")
    report = load(args.controls / "summary.json")
    require(identity == report["identity"] and {key: version(key) for key in identity["sdk"]} == identity["sdk"],
            "mismatched control run")
    require(sha256((args.bundle / "offline_public_games_manifest.json").read_bytes()).hexdigest()
            == identity["catalog_sha256"], "wrong catalog")
    args.output.mkdir(parents=True, exist_ok=False)
    arcade = Arcade(operation_mode=OperationMode.OFFLINE, environments_dir=str(args.bundle / "environment_files"),
                    recordings_dir=str(args.output / "sdk"), logger=logging.getLogger("contact-follow"))
    require(arcade.operation_mode == OperationMode.OFFLINE, "offline SDK required")
    costs, totals, details = Counter(), Counter(), {}
    path = args.output / "follow.jsonl.gz"
    with gzip.open(path, "xt", encoding="utf-8", compresslevel=3) as evidence:
        for game in identity["games"]:
            result = follow(arcade, game, args.capture, args.controls, report["games"][game], evidence, costs)
            details[game] = result
            totals.update(result)
    require(totals["issued"] == totals["next_boundary"] + totals["comparable"], "incomplete outcome")
    for name in ("any_change", "third_value"):
        require(sum(totals[name+"_"+label] for label in ("selected_only", "original_only", "both", "neither"))
                == totals["comparable"], "incomplete outcome partition")
    summary = dict(totals=totals, costs=costs, games=details, ledger_sha256=sha256(path.read_bytes()).hexdigest())
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    print(totals)


if __name__ == "__main__":
    main()
