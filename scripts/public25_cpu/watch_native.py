"""Follow confirmed Public25 receipts in an existing native campaign, without SDK calls."""
import argparse
from datetime import datetime, timezone
import fcntl
import json
from pathlib import Path
import time

from scripts.check_v13_process import audit_campaign, check_command_binding, load, public_response, require
from tests.bench.public_coverage import parameter_key


def now():
    return datetime.now(timezone.utc).isoformat()


def write_snapshot(path, value):
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False) + "\n", encoding="utf-8")
    temp.replace(path)


def empty_prefix():
    return dict(actions=0, resets=0, peak=0, first_action=None, latest=None, previous=None, ordinal=0)


def advance(public, game, state, *, live):
    """Events become visible just before the recorder marks the command confirmed."""
    events = sorted((public / "events").glob("*.json"), key=lambda p: int(p.stem.rsplit("-c", 1)[1]))
    state.pop("awaiting_confirmation", None)
    for path in events:
        ordinal = int(path.stem.rsplit("-c", 1)[1])
        if ordinal <= state["ordinal"]:
            continue
        event = load(path)
        require(event["event_id"] == path.stem and event["command_ref"] == f"c{ordinal:09d}"
                and event["sequence"] == ordinal and event["before_ref"] == state["previous"]
                and event["completion"] == "confirmed", f"Broken receipt chain at {path}")
        command = load(public / "commands" / (event["command_ref"] + ".json"))
        if live and path == events[-1] and command["completion"] == "sent":
            state["awaiting_confirmation"] = event["event_id"]
            break
        check_command_binding(public, event, game)
        obs = public_response(public, event)
        action = parameter_key(event["action"])
        require(obs["game_id"] == game and parameter_key(obs["action_input"]) == action
                and command.get("expected_guid") in (None, obs["guid"]), f"Response identity differs at {path}")
        if state["previous"] is None:
            require(action == (0,) and obs["levels_completed"] == 0, f"Missing cold opening RESET in {public}")
        if action[0]:
            state["actions"] += 1
            if state["first_action"] is None:
                stamp = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
                state["first_action"] = dict(event=event["event_id"], file_mtime_utc=stamp.isoformat())
        else:
            state["resets"] += 1
        state.update(previous=event["event_id"], ordinal=ordinal, latest=obs["state"],
                     peak=max(state["peak"], obs["levels_completed"]))
    return state


def snapshot(campaign, revision, prefixes):
    manifest = load(campaign / "manifest.json")
    report = load(campaign / "public25.json")
    require(manifest["commit"] == revision and manifest["execution_mode"] == "native_docker"
            and manifest["command_budget"] == "unlimited", "Unexpected campaign or budget")
    require([r["game_id"] for r in report["games"]] == manifest["game_ids"], "Game roster differs")
    cases = {}
    for row in report["games"]:
        game = row["game_id"]
        case = campaign / game
        paths = [case / "public"]
        if (case / "transport-retry/public").is_dir():
            paths.append(case / "transport-retry/public")
        attempts = []
        for path in paths:
            state = prefixes.setdefault(path, empty_prefix())
            live = row["verdict"] == "PENDING" and path == paths[-1]
            attempts.append(advance(path, game, state, live=live))
        cases[game] = attempts
    all_attempts = [s for group in cases.values() for s in group]
    return dict(time=now(), revision=revision, phase=report["status"], workers=manifest["workers"],
                cpus=manifest["cpu_assignment"], started=sum(any(s["actions"] for s in g) for g in cases.values()),
                actions=sum(s["actions"] for s in all_attempts), resets=sum(s["resets"] for s in all_attempts),
                peak_sum=sum(max(s["peak"] for s in g) for g in cases.values()), finished=report["finished"],
                reported_wins=report["wins"], cases=cases)


def watch(campaign, revision, evaluator, output, interval):
    prefixes = {}
    with output.with_suffix(".watch.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        while True:
            try:
                result = snapshot(campaign, revision, prefixes)
                if result["phase"] in ("PASS", "FAIL"):
                    audit = audit_campaign(campaign, revision)
                    write_snapshot(output.with_suffix(".audit.json"), audit)
                    result["P44"] = audit["P44"]
                elif not Path("/proc", str(evaluator)).exists():
                    result["error"] = "Evaluator exited before a final campaign report"
                write_snapshot(output, result)
            except Exception as exc:
                # Keep the last successful evidence, report errors separately.
                write_snapshot(output.with_suffix(".error.json"), dict(time=now(), error=repr(exc)))
                raise
            if "P44" in result or "error" in result:
                return
            time.sleep(interval)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign", type=Path)
    parser.add_argument("revision")
    parser.add_argument("evaluator", type=int)
    parser.add_argument("output", type=Path)
    parser.add_argument("--interval", type=int, default=60)
    args = parser.parse_args()
    if args.interval < 1:
        parser.error("interval must be positive")
    watch(args.campaign, args.revision, args.evaluator, args.output, args.interval)
