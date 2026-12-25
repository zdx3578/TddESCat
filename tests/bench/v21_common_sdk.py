"""Execute sealed experiments through the public SDK, without a solver loop."""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
from importlib.metadata import version
import json
import logging
from pathlib import Path
import subprocess
import time

from arc_agi import Arcade, OperationMode
import numpy as np

from scripts.v21_adjacent_interventions import archive, issue, public_data, require, unpack


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def source_prefix(path, stop):
    expected = []
    with gzip.open(path, "rt") as source:
        for line in source:
            item = json.loads(line)
            if item["kind"] != "receipt":
                continue
            header, images = unpack(item["value"])
            action = header["action_input"]
            binding = [action["id"], action["data"].get("x", -1), action["data"].get("y", -1)]
            expected.append((binding, header, images))
            if item["number"] == stop:
                return expected
    raise ValueError("missing prefix")


def initial(stage):
    return np.array(stage["reference"], dtype=np.uint8).reshape(stage["extent"], order="F")


def evaluate(image, prediction, stage, step, positions):
    model = stage["members"]
    roles = stage["question"].get("components", [stage["question"]])
    by_role = [[i for i, (x, y) in enumerate(stage["sites"], start=1)
                if image[y, x] == role["color"]] for role in roles]
    observed = [i for part in by_role for i in part]
    assigned = "purpose" not in stage or all(len(s) == len(c["start"]) for s, c in zip(by_role, roles))
    complete = True
    mismatches = 0
    for cells, value in zip(model, step["values"], strict=True):
        values = set()
        for x, y in cells:
            require(prediction[y, x] == value, "forecast disagrees with position map")
            values.add(int(image[y, x]))
            mismatches += int(image[y, x] != value)
        complete &= len(values) == 1
    refs = all(image[y, x] == row.get("color", role["color"])
               for role in roles for row in role["refs"] for x, y in row["pixels"])
    goal = bool(assigned and refs and complete and observed == stage["question"]["targets"])
    screen = int(np.count_nonzero(image != prediction))
    return dict(observed=observed, goal=goal, references=refs, complete=complete,
                projected=assigned and observed == positions, members=mismatches,
                screen=screen, outside=screen - mismatches, covered=step["side"] != "unknown")


def receipt(log, name, index, side, header, images):
    archive(log, "receipt", trial=name, index=index, side=side, header=header, frames=images.tolist())


def run(args):
    args.output.mkdir(parents=True, exist_ok=False)
    manifest = args.bundle / "offline_public_games_manifest.json"
    identity = json.loads((args.capture.parent / "identity.json").read_text())
    require(digest(manifest) == identity["catalog_sha256"], "different bundle")
    require({k: version(k) for k in identity["sdk"]} == identity["sdk"], "different SDK")
    frozen = json.loads(args.forecast.read_bytes())
    seal = digest(args.forecast)
    require(frozen["source"] == digest(args.capture), "wrong public source")
    stages = frozen["stages"]
    prefix = source_prefix(args.capture, int(stages["joint"]["before"]))
    game = args.capture.name.split(".")[0]
    arcade = Arcade(operation_mode=OperationMode.OFFLINE,
                    environments_dir=str(args.bundle / "environment_files"),
                    recordings_dir=str(args.output / "sdk"), logger=logging.getLogger("common"))
    require(arcade.operation_mode == OperationMode.OFFLINE, "require official offline API")
    costs = Counter()
    results = {}
    outcomes = {}
    terminals = {}
    ledger = args.output / "interventions.jsonl.gz"
    with gzip.open(ledger, "xt", compresslevel=4) as log:
        def experiment(name, count, segments):
            require(seal == digest(args.forecast), "a frozen prediction changed")
            archive(log, "start", trial=name, prefix=count, sealed=seal)
            env = arcade.make(game)
            require(env is not None, "SDK start failed")
            costs["sessions"] += 1
            header, images = public_data(env.observation_space)
            for n, (command, expected, observed) in enumerate(prefix[:count + 1]):
                if n:
                    archive(log, "dispatch", side="prefix", trial=name, index=n, command=command)
                    header, images = issue(env, command, costs, "prefix")
                receipt(log, name, n, "prefix", header, images)
                require(header == expected and np.array_equal(images, observed), f"different prefix at {name}/{n}")
                costs["verified_prefix_receipts"] += 1
            checks = []
            for stage, trial in segments:
                require(np.array_equal(images[-1], initial(stage)), f"unmatched start for {name}")
                require(sorted(header["available_actions"]) == sorted(stage["menu"]), "menu changed")
                level = header["levels_completed"]
                prior = initial(stage)
                prediction = prior.copy()
                cumulative = 0
                scores = []
                for distance, (key, step, positions) in enumerate(zip(
                        trial["path"], trial["steps"], trial["trace"], strict=True), 1):
                    command = step["command"]
                    require(stage["bindings"][key-1] == command, "binding changed")
                    require(header["levels_completed"] == level and header["state"] == "NOT_FINISHED",
                            "unexpected boundary before action")
                    for x, y, old, new in step["writes"]:
                        require(prediction[y, x] == old and new != old, "stale edit")
                        prediction[y, x] = new
                    index = count + distance
                    archive(log, "dispatch", side="tested", trial=name, index=index, command=command, distance=distance)
                    header, images = issue(env, command, costs, "tested")
                    receipt(log, name, index, "tested", header, images)
                    windows = [evaluate(frame, prediction, stage, step, positions) for frame in images]
                    advanced = header["levels_completed"] > level
                    endpoint = 0 if advanced else len(images) - 1
                    cumulative += int(np.count_nonzero(prior != images[endpoint]))
                    prior = images[endpoint].copy()
                    scores.append(dict(distance=distance, windows=windows, checked=endpoint,
                                       progress=header["levels_completed"], advanced=advanced))
                count += len(scores)
                terminals[name] = prior
                target = scores[-1]["windows"][scores[-1]["checked"]]["goal"]
                checks.append(dict(start_level=level, actions=len(scores), scores=scores,
                                   forecast=trial["goal"], reached=target,
                                   advanced=scores[-1]["advanced"], edits=cumulative,
                                   net=int(np.count_nonzero(initial(stage) != prior))))
            results[name] = checks
            archive(log, "finish", trial=name, checks=checks)

        experiment("first", int(stages["initial"]["before"]), [(stages["initial"], stages["initial"])])
        for trial in frozen["probes"]:
            experiment(trial["name"], int(stages["joint"]["before"]), [(stages["joint"], trial)])
        for attempt in range(1, 4):
            bound = (stages["initial_rebound"], stages["joint_rebound"])
            experiment(f"rebind-{attempt}", 0, [(x, x) for x in bound])
        for trial in frozen["probes"]:
            name = trial["name"]
            if trial["kind"] == "pair":
                _, a, b = name.split("-")
                if int(a) < int(b):
                    reverse = f"pair-{b}-{a}"
                    outcomes[name] = dict(reverse=reverse,
                                          different_pixels=int(np.count_nonzero(terminals[name] != terminals[reverse])))
            if trial["kind"] in ("swap", "one_binding"):
                compare = {}
                for field in ("reached", "advanced"):
                    a, b = (results[t][0][field] for t in ("selected", name))
                    compare[field] = ("neither", "alternative_only", "selected_only", "both")[2*int(a)+int(b)]
                outcomes[name] = compare
    report = dict(game=game, sdk=identity["sdk"], catalog=digest(manifest), sealed=seal,
                  commit=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
                  script=digest(Path(__file__)), ledger=digest(ledger), costs=costs,
                  elapsed=time.monotonic()-args.started, trials=results, comparisons=outcomes)
    (args.output / "summary.json").write_text(json.dumps(report, indent=2)+"\n")
    print(json.dumps(dict(costs=costs, comparisons=outcomes,
                          levels={key: [r["scores"][-1]["progress"] for r in checks]
                                  for key, checks in results.items()})))
    require(all(s["forecast"] == s["reached"] for checks in results.values() for s in checks), "target refuted")
    require(all(s["advanced"] for name, checks in results.items() if name.startswith("rebind-")
                for s in checks), "rebound progress failed")
    require(all(s["windows"][s["checked"]]["screen"] == 0 for s in results["repeat"][0]["scores"]),
            "repetition error")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for key in ("capture", "forecast", "bundle", "output"):
        parser.add_argument(key, type=Path)
    arguments = parser.parse_args()
    arguments.started = time.monotonic()
    run(arguments)
