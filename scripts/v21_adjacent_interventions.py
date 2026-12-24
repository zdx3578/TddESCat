"""Intervene on a single public command after physically reproducing the exact SDK prefix."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import gzip
from hashlib import sha256
from importlib.metadata import version
import json
import logging
from pathlib import Path
import time
import tomllib

from arc_agi import Arcade, OperationMode
from arcengine import GameAction
import numpy as np


ROOT = Path(__file__).resolve().parents[1]
OUTCOMES = ("selected_only", "both", "baseline_only", "neither", "divergence", "boundary", "failure")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def load(path):
    return json.loads(path.read_bytes())


def archive(ledger, kind, **data):
    ledger.write(json.dumps(dict(kind=kind, time_ns=time.time_ns(), **data), separators=(",", ":")) + "\n")
    ledger.flush()


def unpack(receipt):
    schema = ("state", "levels_completed", "win_levels", "full_reset", "available_actions", "action_input")
    return ({key: receipt[key] for key in schema}, np.asarray(receipt["frame"], dtype=np.uint8))


def observations(path):
    rows = []
    pending = None
    with gzip.open(path, "rb") as records:
        for line in records:
            entry = json.loads(line)
            kind, number, value = entry["kind"], entry["number"], entry["value"]
            if kind in ("reset", "dispatch"):
                require(pending is None, "overlapping commands")
                pending = entry
            elif kind == "receipt":
                require(number == pending["number"] and pending["time_ns"] < entry["time_ns"], "bad source order")
                action = [0, -1, -1] if pending["kind"] == "reset" else pending["value"]["action"]
                route = pending["value"].get("route", {})
                baseline = route.get("baseline", action)
                require((action != baseline) == route.get("changed", False), "adoption mismatch")
                if action != baseline:
                    require(route["target"] and all(edit[0] == 0 for edit in route["target"]),
                            "empty or non-endpoint target")
                header, images = unpack(value)
                rows.append(dict(number=number, action=action, baseline=baseline, target=route.get("target", []),
                                 header=header, images=images))
                pending = None
    require(rows and not rows[0]["action"][0] and pending is None, "incomplete source")
    return rows


def public_data(response):
    require(response is not None and response.frame, "missing public reply")
    command = response.action_input
    header = dict(state=response.state.name, levels_completed=response.levels_completed,
                  win_levels=response.win_levels, full_reset=response.full_reset,
                  available_actions=response.available_actions, action_input=dict(id=command.id.value, data=command.data))
    return header, np.asarray(response.frame)


def issue(environment, action, costs, side):
    code, column, row = action
    if code == 0:
        costs[side + "_resets"] += 1
        return public_data(environment.reset())
    require(code in environment.observation_space.available_actions, "action unavailable")
    costs[side + "_actions"] += 1
    data = {"x": column, "y": row} if code == 6 else {}
    response = environment.step(GameAction.from_id(code), data=data)
    header, images = public_data(response)
    require(header["action_input"] == dict(id=code, data=data), "wrong public echo")
    return header, images


def replay(arcade, game, rows, stop, side, costs):
    costs[side + "_sessions"] += 1
    costs[side + "_resets"] += 1
    environment = arcade.make(game)
    require(environment is not None, "game failed to initialize")
    for index in range(stop):
        row = rows[index]
        if index:
            header, images = issue(environment, row["action"], costs, side)
        else:
            header, images = public_data(environment.observation_space)
        if header != row["header"] or not np.array_equal(images, row["images"]):
            return None, index, dict(header=header, frame=images.tolist())
        costs[side + "_matched_receipts"] += 1
    return environment, stop, None


def outcome(previous, command, header, images, targets):
    old = previous["images"][-1]
    valid = (1 <= command[0] <= 6 and not header["full_reset"] and header["state"] == "NOT_FINISHED"
             and header["levels_completed"] == previous["header"]["levels_completed"]
             and images[-1].shape == old.shape)
    if not valid:
        return None
    require(all(old[row, column] == prior for _, column, row, prior, _ in targets), "unbound target")
    return sum(int(images[-1, row, column] == new) for _, column, row, _, new in targets)


def run_game(args):
    game, batch, bundle, out = args
    source = batch / f"{game}.jsonl.gz"
    rows = observations(source)
    costs = Counter()
    counts = Counter({label: 0 for label in OUTCOMES})
    examples = {}
    changed = [index for index, row in enumerate(rows) if row["action"] != row["baseline"]]
    require(len(changed) == load(batch / f"{game}.json")["totals"]["adopted"], "incomplete changed-command set")
    arcade = Arcade(operation_mode=OperationMode.OFFLINE, environments_dir=str(bundle / "environment_files"),
                    recordings_dir=str(out / "sdk" / game), logger=logging.getLogger("interventions"))
    require(arcade.operation_mode == OperationMode.OFFLINE, "offline SDK required")
    path = out / f"{game}.jsonl.gz"
    with gzip.open(path, "xt", encoding="utf-8", compresslevel=3) as ledger:
        archive(ledger, "start", game=game, source_sha256=sha256(source.read_bytes()).hexdigest(), count=len(changed))
        try:
            _, matched, mismatch = replay(arcade, game, rows, len(rows), "selected", costs)
            archive(ledger, "selected", matched=matched, expected=len(rows), mismatch=mismatch)
        except Exception as error:
            matched = 0
            archive(ledger, "selected_error", reason=str(error))
        for index in changed:
            row, previous = rows[index], rows[index - 1]
            trial = dict(step=row["number"], action=row["action"], baseline=row["baseline"],
                         target_count=len(row["target"]), target_example=row["target"][0])
            archive(ledger, "commit", **trial, targets=row["target"])
            result = "failure"
            try:
                if index >= matched:
                    result = "divergence" if matched else "failure"
                    archive(ledger, "unverified_selected", step=row["number"], status=result)
                else:
                    env, reached, difference = replay(arcade, game, rows, index, "baseline", costs)
                    if difference:
                        result = "divergence"
                        archive(ledger, "prefix_diverged", step=row["number"], matched=reached, mismatch=difference)
                    else:
                        require(row["baseline"][0] > 0, "reset baseline excluded")
                        header, images = issue(env, row["baseline"], costs, "baseline")
                        costs["baseline_interventions"] += 1
                        selected = outcome(previous, row["action"], row["header"], row["images"], row["target"])
                        baseline = outcome(previous, row["baseline"], header, images, row["target"])
                        trial.update(selected_hits=selected, baseline_hits=baseline)
                        if selected is None or baseline is None:
                            result = "boundary"
                        else:
                            selected_hit = selected == len(row["target"])
                            baseline_hit = baseline == len(row["target"])
                            result = ("both" if baseline_hit else "selected_only") if selected_hit else (
                                "baseline_only" if baseline_hit else "neither")
                        archive(ledger, "intervention", **trial, status=result, prefix_receipts=reached,
                                header=header, frame=images.tolist())
            except Exception as error:
                result = "failure"
                archive(ledger, "intervention_error", step=row["number"], reason=str(error))
            counts[result] += 1
            examples.setdefault(result, trial)
    return game, dict(counts=counts, costs=costs, examples=examples, matched=matched, expected=len(rows),
                      ledger_sha256=sha256(path.read_bytes()).hexdigest(), source_sha256=sha256(source.read_bytes()).hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--bundle", type=Path, required=True)
    options = parser.parse_args()
    batch, output, bundle = (value.resolve() for value in (options.batch, options.output, options.bundle))
    identity = load(batch / "identity.json")
    games = identity["games"]
    require(games == tomllib.loads((ROOT / "config/acceptance/arc_public25.toml").read_text())["game_ids"]
            and len(set(games)) == 25, "wrong suite")
    require(sha256((bundle / "offline_public_games_manifest.json").read_bytes()).hexdigest()
            == identity["catalog_sha256"], "wrong catalog")
    require({key: version(key) for key in identity["sdk"]} == identity["sdk"], "wrong SDK")
    output.mkdir(parents=True, exist_ok=False)
    cases = sorted(games, key=lambda game: -load(batch / f"{game}.json")["totals"]["adopted"])
    details, counts, costs = {}, Counter(), Counter()
    with ProcessPoolExecutor(max_workers=4) as pool:
        for game, row in pool.map(run_game, [(game, batch, bundle, output) for game in cases]):
            details[game] = row
            counts.update(row["counts"])
            costs.update(row["costs"])
            print(game, row["counts"], flush=True)
    require(sum(counts.values()) == load(batch / "summary.json")["totals"]["adopted"], "missing cases")
    costs["ordinary_actions"] = costs["selected_actions"] + costs["baseline_actions"]
    costs["resets"] = costs["selected_resets"] + costs["baseline_resets"]
    report = dict(identity=identity, costs=costs, counts=counts, games=details)
    (output / "summary.json").write_text(json.dumps(report, separators=(",", ":")) + "\n")
    print(counts, costs, flush=True)


if __name__ == "__main__":
    main()
