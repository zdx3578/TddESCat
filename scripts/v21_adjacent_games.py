"""Cold Public25 SDK experiment. Only the confirmed public frame stream enters Julia."""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
import subprocess
import time
import tomllib

import numpy as np
from arc_agi import Arcade, OperationMode
from arcengine import GameAction


ROOT = Path(__file__).resolve().parents[1]
SUITE = ROOT / "config/acceptance/arc_public25.toml"
PROFILE = ROOT / "config/v21_diagnostic.toml"
WORKER = ROOT / "scripts/v21_adjacent_games.jl"
COUNT_FIELDS = ("changed", "windows", "pairs", "abstractions", "revisions", "predicted", "hits")
FLAG_FIELDS = ("continuous", "exact", "covered", "adopted", "target_hit")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def save(path, value):
    temporary = path.with_suffix(".pending")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    temporary.replace(path)


def append(stream, kind, number, value):
    event = dict(kind=kind, number=number, time_ns=time.time_ns(), value=value)
    stream.write(json.dumps(event, separators=(",", ":"), allow_nan=False) + "\n")
    # The forecast and action must be on disk before the SDK receives the command.
    stream.flush()


def exchange(worker, message):
    worker.stdin.write(message + "\n")
    worker.stdin.flush()
    if message == "start":
        return None
    answer = worker.stdout.readline()
    if not answer:
        raise RuntimeError(f"Julia ended while processing {message.split()[0]} (exit={worker.poll()})")
    result = json.loads(answer)
    require(isinstance(result, dict), "Expected a Julia response object")
    return result


def observation(worker, response, number, previous, command, stream):
    require(response is not None, "SDK returned no public receipt")
    frames = response.frame
    state = response.state.name
    menu = response.available_actions
    level = response.levels_completed
    echoed = response.action_input
    receipt = dict(state=state, levels_completed=level, win_levels=response.win_levels,
                   full_reset=response.full_reset, available_actions=menu,
                   action_input=dict(id=echoed.id.value, data=echoed.data),
                   frame=[frame.tolist() for frame in frames])
    append(stream, "receipt", number, receipt)
    require(frames and echoed.id.value == command[0], "Empty receipt or mismatched command")
    if command[0] == 6:
        require([echoed.data.get("x"), echoed.data.get("y")] == command[1:], "Click echo mismatch")
    height, width = frames[-1].shape
    require(all(frame.shape == (height, width) and frame.dtype.kind in "iu"
                and 0 <= frame.min() and frame.max() <= 255 for frame in frames), "Incompatible frame")
    continuous = (1 <= command[0] <= 6 and not response.full_reset and state == "NOT_FINISHED"
                  and previous == (state, level, height, width))
    offered = ",".join(map(str, menu)) or "-"
    pixels = "".join(frame.astype(np.uint8, copy=False).tobytes(order="C").hex() for frame in frames)
    answer = exchange(worker, f"observe {number} {int(continuous)} {height} {width} {level} {state} {offered} {pixels}")
    append(stream, "settlement", number, answer)
    if command[0]:
        require(all(type(answer.get(field)) is int and answer[field] >= 0 for field in COUNT_FIELDS)
                and all(type(answer.get(field)) is bool for field in FLAG_FIELDS)
                and answer["continuous"] == continuous and answer["hits"] <= answer["predicted"],
                "Unexpected settlement accounting")
    return (state, level, height, width), answer


def choose(worker, menu):
    choice = exchange(worker, "choose")
    command = choice["action"]
    require(isinstance(command, list) and len(command) == 3
            and all(type(value) is int for value in command), "Invalid action tuple")
    action, column, row = command
    require(action in menu and 1 <= action <= 7, "Command outside public menu")
    if action == 6:
        require(0 <= column <= 63 and 0 <= row <= 63, "Screen coordinate out of range")
    else:
        require(column == row == -1, "Unexpected parameters on simple action")
    require(isinstance(choice.get("forecast"), dict) and isinstance(choice.get("route"), dict),
            "Missing forecast or routing record")
    return choice


def measures(answer):
    result = Counter({field: int(answer[field]) for field in COUNT_FIELDS + FLAG_FIELDS})
    result.update(actions=1, changed_steps=int(answer["changed"] > 0),
                  predicted_steps=int(answer["predicted"] > 0),
                  exact_changed=int(answer["exact"] and answer["changed"] > 0),
                  covered_changed=int(answer["covered"] and answer["changed"] > 0),
                  adopted_target_hit=int(answer["adopted"] and answer["target_hit"]))
    return result


def window(summary, stream, counts):
    last = summary["totals"]["actions"]
    item = dict(first=last - counts["actions"] + 1, last=last, counts=dict(counts))
    summary["five_steps"].append(item)
    append(stream, "window", last, item)
    counts.clear()


def run_game(worker, arcade, game, directory, limit):
    result = dict(status="incomplete", issued=0, resets=0, peak_levels=0, state=None,
                  totals=Counter(), by_action={}, menu_opportunities=Counter(), five_steps=[])
    pending = Counter()
    number = 0
    with gzip.open(directory / f"{game}.jsonl.gz", "xt", compresslevel=3, encoding="utf-8") as stream:
        try:
            exchange(worker, "start")
            # Arcade.make already issues RESET. An extra reset would alter the trajectory.
            append(stream, "reset", number, {"initial": True})
            environment = arcade.make(game)
            require(environment is not None, "SDK could not open the requested game")
            response = environment.observation_space
            previous = None
            command = [0, -1, -1]
            while True:
                previous, answer = observation(worker, response, number, previous, command, stream)
                state, level, _, _ = previous
                result["state"] = state
                result["peak_levels"] = max(result["peak_levels"], level)
                result["levels_completed"] = level
                if command[0] == 0:
                    result["resets"] += 1
                    require(state != "GAME_OVER", "Reset did not expose a playable public frame")
                else:
                    counts = measures(answer)
                    result["totals"].update(counts)
                    result["by_action"].setdefault(str(command[0]), Counter()).update(counts)
                    pending.update(counts)
                    if number % 5 == 0:
                        window(result, stream, pending)
                if state == "WIN" or number == limit:
                    result["status"] = "complete"
                    break
                if state == "GAME_OVER":
                    command = [0, -1, -1]
                    append(stream, "reset", number, {"initial": False})
                    response = environment.reset()
                    continue
                require(state == "NOT_FINISHED", f"Unexpected game state {state}")
                menu = response.available_actions
                result["menu_opportunities"].update(map(str, menu))
                choice = choose(worker, menu)
                command = choice["action"]
                action, column, row = command
                data = {"x": column, "y": row} if action == 6 else {}
                number += 1
                append(stream, "dispatch", number, choice)
                result["issued"] += 1
                response = environment.step(GameAction.from_id(action), data=data)
        except Exception as error:
            result["error"] = f"{type(error).__name__}: {error}"
            append(stream, "failure", number, result["error"])
        if pending:
            window(result, stream, pending)
    return result


def combine(games, expected):
    totals = Counter()
    actions = {}
    menus = Counter()
    completed = 0
    for row in games.values():
        totals.update(row["totals"])
        menus.update(row["menu_opportunities"])
        completed += row["status"] == "complete"
        for name, counts in row["by_action"].items():
            actions.setdefault(name, Counter()).update(counts)
    return dict(required=len(expected), complete=completed, missing=[game for game in expected if game not in games],
                unfinished=[game for game, row in games.items() if row["status"] != "complete"],
                wins=sum(row["state"] == "WIN" for row in games.values()),
                peak_levels=sum(row["peak_levels"] for row in games.values()),
                issued=sum(row["issued"] for row in games.values()),
                resets=sum(row["resets"] for row in games.values()), totals=totals,
                by_action=actions, menu_opportunities=menus)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--julia", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--gap", type=Path, required=True)
    parser.add_argument("--gap-root", type=Path, required=True)
    options = parser.parse_args()
    games = tomllib.loads(SUITE.read_text())["game_ids"]
    limit = tomllib.loads(PROFILE.read_text())["ordinary_actions"]
    pin = json.loads((ROOT / "config/official-public25-sources.json").read_bytes())
    bundle, output = options.bundle.resolve(), options.output.resolve()
    catalog = bundle / "offline_public_games_manifest.json"
    require(len(games) == len(set(games)) == 25 and set(games) == set(pin["games"])
            and sha256(catalog.read_bytes()).hexdigest() == pin["catalog_sha256"],
            "Public suite or catalog differs from the pinned bundle")
    for game in games:
        name, revision = game.split("-")
        directory = bundle / "environment_files" / name / revision
        for label, leaf in (("source_sha256", name + ".py"), ("metadata_sha256", "metadata.json")):
            require(sha256((directory / leaf).read_bytes()).hexdigest() == pin["games"][game][label],
                    "Game build differs from the pinned game")
    require(type(limit) is int and limit > 0, "Invalid diagnostic configuration")
    output.mkdir(parents=True, exist_ok=False)
    identity = dict(experiment="public_progress_native_cap", games=games, ordinary_actions=limit,
                    catalog_sha256=pin["catalog_sha256"],
                    sdk={name: version(name) for name in ("arc-agi", "arcengine", "numpy")},
                    sources={str(path.relative_to(ROOT)): sha256(path.read_bytes()).hexdigest()
                             for path in (Path(__file__).resolve(), WORKER, ROOT / 'scripts/v21_relational_goals.jl',
                                          ROOT / 'scripts/v21_native_solver.jl', ROOT / 'scripts/v21_progress.jl',
                                          ROOT / 'tests/bench/v21_cap_fibers.g', ROOT / 'julia/TddESCat/src/AdjacentEffects.jl',
                                          ROOT / 'julia/TddESCat/src/DistinctionCover.jl',
                                          ROOT / 'julia/TddESCat/src/FrameFibers.jl',
                                          ROOT / 'julia/TddESCat/src/EffectTransfer.jl',
                                          ROOT / 'julia/TddESCat/src/ContextEffects.jl', PROFILE, SUITE)})
    save(output / "identity.json", identity)
    arcade = Arcade(operation_mode=OperationMode.OFFLINE, environments_dir=str(bundle / "environment_files"),
                    recordings_dir=str(output / "sdk"))
    require(arcade.operation_mode == OperationMode.OFFLINE, "Offline public SDK required")
    results = {}
    with (output / "julia.log").open("xb") as log, subprocess.Popen(
        [str(options.julia.resolve()), "--startup-file=no", str(WORKER), str(options.gap.resolve()),
         str(options.gap_root.resolve()), str(output)], cwd=ROOT, text=True,
        encoding="utf-8", stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log,
    ) as worker:
        try:
            for game in games:
                row = run_game(worker, arcade, game, output, limit)
                results[game] = row
                save(output / f"{game}.json", row)
                summary = combine(results, games)
                save(output / "summary.json", summary)
                print(game, row["status"], row["issued"], row.get("error", ""), flush=True)
                if worker.poll() is not None:
                    break
        finally:
            worker.stdin.close()
    summary["worker_exit"] = worker.returncode
    save(output / "summary.json", summary)
    return 0 if summary["complete"] == len(games) and worker.returncode == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
