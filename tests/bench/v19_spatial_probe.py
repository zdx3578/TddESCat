"""Native, non-coordinate spatial + visual ablation and fresh official replay.

This isolates the online route planner. It neither loads V19's policy and
arbitration services nor issues evidence for their acceptance.
"""
import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import time

import requests

from scripts.v18_public_pair import installed_source
from tddesc_tools.isolation import environment_server, prepare_native_case
from tddesc_tools.run import julia_command, julia_environment, read_task, runtime_paths
from tests.bench.check_public25 import source_manifest

ROOT = Path(__file__).resolve().parents[2]
READER = Path(__file__).resolve().with_suffix(".jl")


def digest(raw):
    return sha256(raw).hexdigest()


def check(condition, message):
    if not condition:
        raise ValueError(message)


def projection(raw):
    # The official server assigns a fresh session ID. Check everything else,
    # including intermediate frames, input, available commands and level.
    return {k: v for k, v in json.loads(raw).items() if k != "guid"}


def next_action(raw, decision, step, game, *, all_levels=False):
    obs = json.loads(raw)
    check(obs["game_id"] == game and decision["ref"] == f"{step + 1}-{digest(raw)}",
          "Decision belongs to a different observation")
    if all_levels and obs["state"] == "GAME_OVER" and "id" in decision:
        check(type(decision["id"]) is int and decision["id"] == 0
              and type(decision["revisions"]) is int and decision["revisions"] > 0
              and decision["levels_completed"] == obs["levels_completed"]
              and decision["reason"] == "retry_with_new_evidence", "Invalid failure retry")
        return 0
    if obs["state"] != "NOT_FINISHED" or (not all_levels and obs["levels_completed"] > 0):
        check("id" not in decision and decision["levels_completed"] == obs["levels_completed"]
              and decision["state"] == obs["state"], "Blind continuation after a boundary")
        return None
    if all_levels:
        check(decision["levels_completed"] == obs["levels_completed"], "Stale level binding")
    action = decision["id"]
    check(type(action) is int and action not in (0, 6) and action in obs["available_actions"],
          "Unavailable or coordinate action")
    if decision["choice"]:
        check(decision["choice"]["id"] == action, "Proposal differs from selected action")
    return action


@contextmanager
def episode(runtime, games, case, game):
    case.mkdir()
    prepare_native_case(ROOT, runtime, case)
    public = case / "public"
    with environment_server(ROOT, runtime, ROOT / "config/bench_server.toml", games,
                            case / "private/server", case / "grade/environment.log") as (url, _), \
            requests.Session() as client, (public / "requests.jsonl").open("x") as log:
        client.trust_env = False
        index = 0

        def post(path, body, decision=None):
            nonlocal index
            response = client.post(url + path, json=body, allow_redirects=False, timeout=60)
            response.raise_for_status()
            check(response.status_code == 200, "Unexpected HTTP response")
            raw = response.content
            target = public / f"{index:04d}.json"
            target.write_bytes(raw)
            record = dict(path=path, body=body, response_sha256=digest(raw), file=target.name,
                          decision_sha256=decision)
            print(json.dumps(record), file=log, flush=True)
            index += 1
            return raw

        card = json.loads(post("/api/scorecard/open", {}))["card_id"]
        try:
            reset = post("/api/cmd/RESET", dict(game_id=game, card_id=card))
            guid = json.loads(reset)["guid"]

            def execute(action, decision_hash, *, coordinates=None):
                # The spatial ablation still rejects clicks in next_action.
                # Other public replay callers may need the exact recorded point.
                check((action == 6 and isinstance(coordinates, dict) and set(coordinates) == {"x", "y"}
                       and all(type(v) is int and 0 <= v < 64 for v in coordinates.values()))
                      or (action != 6 and coordinates is None), "Invalid coordinates")
                raw = (post("/api/cmd/RESET", dict(game_id=game, guid=guid, card_id=card), decision_hash)
                       if action == 0 else post(f"/api/cmd/ACTION{action}",
                                               dict(game_id=game, guid=guid, **(coordinates or {})), decision_hash))
                obs = json.loads(raw)
                check(obs["action_input"]["id"] == action and obs["guid"] == guid and obs["game_id"] == game,
                      "Command and receipt disagree")
                if coordinates:
                    check(all(obs["action_input"]["data"].get(k) == v for k, v in coordinates.items()),
                          "Click and receipt disagree")
                return raw

            yield reset, execute
        finally:
            result = json.loads(post("/api/scorecard/close", dict(card_id=card)))
        env, = result["environments"]
        run, = env["runs"]
        check(result["card_id"] == card and env["id"] == game and run["guid"] == guid
              and run["actions"] == index - 3 and run["levels_completed"] == env["levels_completed"]
              == json.loads((public / f"{index - 2:04d}.json").read_bytes())["levels_completed"],
              "Scorecard disagrees with recorded gameplay")
        final = json.loads((public / f"{index - 2:04d}.json").read_bytes())
        validate_win(env, run, final)


def validate_win(env, run, obs):
    if obs["state"] == "WIN" or run["state"] == "WIN" or run["completed"] or env["completed"]:
        check(run["state"] == obs["state"] == "WIN" and run["completed"] is True and env["completed"] is True
              and env["levels_completed"] == run["levels_completed"] == obs["levels_completed"] == obs["win_levels"],
              "Unconfirmed victory")


def collect(runtime, games, case, game, budget, *, all_levels=False):
    command = julia_command(ROOT, runtime, READER, game)
    if all_levels:
        command.append("--all-levels")
    command[1:1] = ["-t1", "-O0"]
    with episode(runtime, games, case, game) as (raw, execute), \
            subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             env=julia_environment(runtime)) as reader:
        try:
            for step in range(budget + 1):
                reader.stdin.write(f"{len(raw)}\n".encode() + raw)
                reader.stdin.flush()
                line = reader.stdout.readline()
                check(line, "Julia reader terminated before the receipt")
                decision = json.loads(line)
                action = next_action(raw, decision, step, game, all_levels=all_levels)
                (case / "public" / f"decision-{step:04d}.json").write_bytes(line)
                if action is None or step == budget:
                    break
                print(step + 1, action, (decision.get("choice") or {}).get("reason"), flush=True)
                raw = execute(action, digest(line))
        finally:
            reader.stdin.close()
        check(reader.wait() == 0, "Spatial reader failed")


def replay(runtime, games, root, game, budget, *, all_levels=False):
    public = root / "live/public"
    log = (public / "requests.jsonl").read_bytes()
    rows = [json.loads(line) for line in log.splitlines()]
    count = len(rows) - 3
    check(0 < count <= budget, "Invalid action count")

    def receipt(i, endpoint):
        row = rows[i]
        check(row["path"] == "/api/" + endpoint and row["file"] == f"{i:04d}.json", "Wrong command order")
        raw = (public / row["file"]).read_bytes()
        check(digest(raw) == row["response_sha256"], "Modified public receipt")
        return raw

    card = json.loads(receipt(0, "scorecard/open"))["card_id"]
    expected = receipt(1, "cmd/RESET")
    guid = json.loads(expected)["guid"]
    check(rows[1]["body"] == dict(game_id=game, card_id=card), "Changed reset")
    trajectory = []
    with episode(runtime, games, root / "replay", game) as (actual, execute):
        for step in range(count + 1):
            check(projection(actual) == projection(expected), f"Replay mismatch at step {step}")
            line = (public / f"decision-{step:04d}.json").read_bytes()
            decision = json.loads(line)
            action = next_action(expected, decision, step, game, all_levels=all_levels)
            obs = json.loads(actual)
            choice = decision.get("choice") or {}
            trajectory.append(dict(step=step, levels=obs["levels_completed"], state=obs["state"],
                                   action=obs["action_input"]["id"], role=decision.get("here"),
                                   signal=decision.get("signal"), contact=decision.get("outcome"),
                                   next_reason=choice.get("reason"), frontier=choice.get("frontier")))
            if step == count:
                check(action is None or step == budget, "Prematurely closed experiment")
                break
            check(action is not None, "Action after episode boundary")
            row = rows[step + 2]
            body = dict(game_id=game, guid=guid)
            if action == 0:
                body.update(card_id=card)
            check(row["decision_sha256"] == digest(line) and row["body"] == body,
                  "Command lost its frozen decision or GUID")
            expected = receipt(step + 2, f"cmd/ACTION{action}" if action else "cmd/RESET")
            check(json.loads(expected)["guid"] == guid, "Changed session")
            actual = execute(action, digest(line))
    score = json.loads(receipt(count + 2, "scorecard/close"))
    env, = score["environments"]
    run, = env["runs"]
    check(score["card_id"] == card and env["id"] == game and run["guid"] == guid
          and run["actions"] == count and run["levels_completed"] == obs["levels_completed"], "Changed score")
    retries = sum(row["action"] == 0 for row in trajectory[1:])
    check(run["resets"] == retries, "Changed retry count")
    # An intermediate failed attempt may remain the card's last completed state.
    # A victory requires both the final observation and the original scorecard.
    validate_win(env, run, obs)
    return dict(actions=count, ordinary=count-retries, resets=retries, card_state=run["state"],
                score=run["score"], level_actions=run["level_actions"], levels=obs["levels_completed"],
                win_levels=obs["win_levels"], state=obs["state"],
                matching_observations=count + 1, log_sha256=digest(log), trajectory=trajectory)


def source_identity():
    files = sorted((ROOT / "julia/TddESCat/src").glob("*.jl")) + [READER, Path(__file__).resolve()]
    payload = {str(p.relative_to(ROOT)): digest(p.read_bytes()) for p in files}
    return dict(solver_sha256=digest(json.dumps(payload, sort_keys=True).encode()),
                commit=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
                clean=not subprocess.check_output(["git", "status", "--porcelain", "--",
                    "julia/TddESCat/src", str(READER), str(Path(__file__).resolve())], cwd=ROOT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--game", required=True)
    parser.add_argument("--budget", type=int, required=True)
    parser.add_argument("--all-levels", action="store_true", help="Rebind roles on public level transitions")
    args = parser.parse_args()
    suite = read_task(ROOT / "config/acceptance/arc_public25.toml")
    check(args.game in suite["game_ids"] and args.budget > 0, "Invalid game or budget")
    bundle = args.bundle.resolve()
    games = bundle / "environment_files"
    official = source_manifest(bundle / "offline_public_games_manifest.json", games, suite["game_ids"])
    runtime = runtime_paths(ROOT)
    root = args.output.resolve()
    root.mkdir(parents=True)
    source = installed_source(official, args.game)
    identity = source_identity()
    manifest = dict(protocol="spatial_visual_levels_v3" if args.all_levels else "spatial_visual_ablation_v1",
                    source=source, budget=args.budget, **identity,
                    reader_sha256=digest(READER.read_bytes()), runner_sha256=digest(Path(__file__).read_bytes()))
    (root / "identity.json").write_text(json.dumps(manifest, indent=2))
    started = time.monotonic()
    collect(runtime, games, root / "live", args.game, args.budget, all_levels=args.all_levels)
    seconds = time.monotonic() - started
    report = replay(runtime, games, root, args.game, args.budget, all_levels=args.all_levels)
    check(identity == source_identity(), "Solver sources changed during the episode")
    report.update(manifest, live_seconds=seconds, total_seconds=time.monotonic() - started)
    (root / "verified.json").write_text(json.dumps(report, indent=2))
    print(json.dumps({k: v for k, v in report.items() if k != "trajectory"}))


if __name__ == "__main__":
    main()
