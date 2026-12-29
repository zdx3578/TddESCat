"""Read confirmed Public25 transactions and check the formal completion gate."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import tomllib

from scripts.evaluate_public25 import ROOT, charged_ordinary_actions
from tddesc_tools.run import read_task
from tests.bench.check_real_public import public_scorecard_win
from tests.bench.public_coverage import PublicCoverage, parameter_key


def load(path):
    return json.loads(path.read_bytes())


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def public_response(public, event):
    digest = event["response_blob"]
    raw = (public / "blobs" / digest).read_bytes()
    require(
        sha256(raw).hexdigest() == digest, f"Corrupted response for {event['event_id']}"
    )
    return json.loads(raw)


def check_receipt_command(command, event, game, *, allow_sent=False):
    ref = event["command_ref"]
    action = parameter_key(event["action"])
    digest = sha256(command["request_body"].encode()).hexdigest()
    body = json.loads(command["request_body"])
    action_name = "RESET" if action == (0,) else f"ACTION{action[0]}"
    completion = command["completion"]
    originally_sealed = completion == "confirmed" and command.get("event_id") == event["event_id"]
    event_committed_first = (allow_sent and completion == "sent" and command.get("event_id") in (None,event["event_id"])
                             and 200 <= command.get("http_status",0) < 300)
    require(
        (originally_sealed or event_committed_first) and event["completion"] == "confirmed"
        and command["command_id"] == ref
        and command["before_ref"] == event["before_ref"] and command["sequence"] == event["sequence"]
        and command["response_blob"] == event["response_blob"]
        and command["request_sha256"] == digest == event["request_sha256"]
        and command["expected_game_id"] == body["game_id"] == game
        and command["path"] == f"/api/cmd/{action_name}"
        and command["kind"] == ("reset" if action == (0,) else "action")
        and command.get("dispatch") == event.get("dispatch"),
        f"Command binding differs at {ref}",
    )
    if action[0] == 6:
        require(parameter_key({"id": 6, "data": body}) == action, f"Request coordinates differ at {ref}")


def check_dispatch_seal(public, event, command, previous=None):
    seal = command.get("dispatch")
    if seal is None:
        return
    from scripts.v14_public_prefix import (
        check_effect_claim_source, check_effect_question_list_blobs, effect_declarations_storage, read_public_file,
    )
    if previous is None:
        before = json.loads(read_public_file(public,Path("events")/(event["before_ref"]+".json"))[0])
        previous = before, public_response(public,before)
    before,response = previous
    frame = response["frame"][-1]
    pixels = bytes(row[x] for x in range(len(frame[0])) for row in frame)
    ref = command["command_id"]
    pred = read_public_file(public,Path("predictions")/(ref+".json"))[0]
    decision = read_public_file(public,Path("decisions")/(ref+".json"))[0]
    prediction, chosen = json.loads(pred),json.loads(decision)
    decision_digest=sha256(decision).hexdigest()
    require(event["action"]["id"] != 0 and before["event_id"] == event["before_ref"]
            and chosen["command_id"] == ref and chosen["before_ref"] == event["before_ref"]
            and chosen["action"] == prediction["action"] == event["action"]
            and prediction["created_before_command"] == {"command_id":ref,"sequence":event["sequence"]}
            and seal == {"format":"public-action-dispatch/v1","decision_sha256":decision_digest,
                         "prediction_sha256":sha256(pred).hexdigest(),"before_response":before["response_blob"],
                         "before_frame_sha256":sha256(pixels).hexdigest()},
            f"Frozen public dispatch changed its decision, prediction or preceding frame at {ref}")
    if "effect_claim_view" in prediction:
        check_effect_claim_source(prediction, chosen, command, decision_digest)
    check_effect_question_list_blobs(public, chosen)
    storage = effect_declarations_storage(chosen)
    if storage is not None:
        for chunk in storage["chunks"]:
            digest = chunk["sha256"]
            require(read_public_file(public, Path("blobs") / digest, digest=True)[0] == digest,
                    f"Frozen effect declaration blob changed at {ref}")
    # The supervisor can reuse the exact bytes checked above without reopening a mutable path.
    return chosen


def check_command_binding(public, event, game, *, previous=None, reopen=False):
    """Validate the dispatch and optionally retain its private parse for one second read."""
    ref = event["command_ref"]
    command = load(public / "commands" / (ref + ".json"))
    check_receipt_command(command,event,game)
    chosen = check_dispatch_seal(public,event,command,previous)
    if not reopen or not event["action"]["id"]:
        return None

    # Nobody receives the parsed decision before the independent byte check.
    # Capture the original identity by value, including the complete seal,
    # coordinates, response and predecessor, without retaining a mutable event.
    identity = json.dumps(event, sort_keys=True, allow_nan=False)
    expected = (command.get("dispatch") or {}).get("decision_sha256")
    forecast_sha = (command.get("dispatch") or {}).get("prediction_sha256")
    consumed = False

    def read_again(root, receipt, *, prediction=False):
        nonlocal chosen, consumed
        from scripts.v14_public_prefix import _decision_and_prediction, read_public_file

        require(not consumed, "Dispatch reading already consumed")
        consumed = True
        record, chosen = chosen, None
        require(root == public and json.dumps(receipt, sort_keys=True, allow_nan=False) == identity,
                "Foreign dispatch reading")
        name = ref + ".json"
        raw = read_public_file(root, Path("decisions") / name)[0]
        digest = sha256(raw).hexdigest()
        if expected is None:
            # Pre-seal archives have no authenticated first decision to reuse.
            record = json.loads(raw)
        else:
            require(record is not None and digest == expected, "Changed dispatch or observation")
        if prediction:
            decision, forecast = _decision_and_prediction(root, name, raw, record, forecast_sha=forecast_sha)
            return decision, forecast, digest
        return record, digest

    return read_again


def replay_matches(public, receipts):
    path = public / "replay.json"
    if not path.is_file() or not receipts:
        return False
    replay = load(path)
    rows = [
        (row["event_id"], row["response_blob"], row["frame_count"])
        for row in replay["applied_events"]
    ]
    return rows == receipts and replay["through_event"] == receipts[-1][0]


def audit_case(public, game, report):
    coverage = PublicCoverage()
    counts = Counter()
    receipts = []
    guids = set()
    previous = None
    cold_start = False
    peak = 0
    # Command ordinals order receipts across every public RESET.
    paths = sorted(
        (public / "events").glob("*.json"),
        key=lambda p: int(p.stem.rsplit("-c", 1)[-1]),
    )
    for path in paths:
        event = load(path)
        ref = event["event_id"]
        parent = previous[0]["event_id"] if previous else None
        require(
            event["completion"] == "confirmed" and event["before_ref"] == parent,
            f"Broken confirmation chain at {ref}",
        )
        check_command_binding(public, event, game)
        response = public_response(public, event)
        action = parameter_key(event["action"])
        require(
            response["game_id"] == game
            and parameter_key(response["action_input"]) == action,
            f"Public game or action differs at {ref}",
        )
        frames = response["frame"]
        shapes = [[len(frame), len(frame[0])] for frame in frames]
        require(
            event["frame_count"] == len(frames) and event["frame_shapes"] == shapes,
            f"Frame coverage differs at {ref}",
        )
        if not previous:
            require(action == (0,), f"{game} has no opening RESET")
            cold_start = response["levels_completed"] == 0
        counts["frames"] += len(frames)
        receipts.append((ref, event["response_blob"], len(frames)))
        peak = max(peak, response["levels_completed"])
        guids.add(response["guid"])
        coverage.observe(event, response)
        if action[0]:
            require(
                action[0] in previous[1]["available_actions"],
                f"Unavailable action at {ref}",
            )
            counts["actions"] += 1
            command = event["command_ref"] + ".json"
            decision_path = public / "decisions" / command
            check_path = public / "checks" / command
            if decision_path.is_file() and check_path.is_file():
                decision, check = load(decision_path), load(check_path)
                require(
                    decision["action"] == check["action"] == event["action"]
                    and decision["before_ref"] == parent
                    and check["event_ref"] == ref,
                    f"Decision or feedback differs at {ref}",
                )
                coverage.confirm(previous, event, response, decision, check)
                counts["decisions_checked"] += 1
            else:
                coverage.confirm(previous, event, response, None, None)
                counts["pending_checks"] += 1
        else:
            counts["resets"] += 1
        previous = event, response

    terminal = previous[1] if previous else {}
    replay_verified = replay_matches(public, receipts)
    card_win, card = (
        public_scorecard_win(public, game, terminal)
        if terminal.get("state") == "WIN"
        else (False, None)
    )
    verified_win = (
        cold_start
        and len(guids) == 1
        and counts["actions"] > 0
        and not counts["pending_checks"]
        and not (public / "prior-events.json").exists()
        and terminal.get("state") == "WIN"
        and terminal["levels_completed"] == terminal["win_levels"] > 0
        and replay_verified
        and card_win
        and report.get("verdict") == "WIN"
        and report.get("verified") is True
        and report.get("worker_exit") == report.get("replay_exit") == 0
        and report.get("scorecard_sha256") == card
    )
    require(
        report.get("verdict") != "WIN" or verified_win, f"Unsupported WIN for {game}"
    )
    return {
        "game_id": game,
        "states": dict(counts),
        "peak_levels": peak,
        "latest_event": previous[0]["event_id"] if previous else None,
        "public_state": terminal.get("state"),
        "win_levels": terminal.get("win_levels"),
        "worker_verdict": report.get("verdict", "PENDING"),
        "replay_verified": replay_verified,
        "scorecard_win": card_win,
        "verified_win": verified_win,
        "causal_coverage": coverage.report(),
    }


def check_profile(path, game, ordinary_limit=None):
    profile = tomllib.loads(path.read_text(encoding="utf-8"))
    require(
        profile["environment"]["game_id"] == game
        and profile["execution"]["max_public_commands"] == "unlimited"
        and profile["execution"].get("max_ordinary_actions") == ordinary_limit
        and not profile["execution"].get("frozen_evaluation", False)
        and profile["planning"]["autonomous"] is True
        and "goal" not in profile["planning"]
        and "prior_evidence" not in profile["learning"],
        f"Public25 profile differs for {game}",
    )


def audit_campaign(directory, expected_revision):
    manifest = load(directory / "manifest.json")
    report = load(directory / "public25.json")
    catalog = read_task(ROOT / "config/acceptance/arc_public25.toml")["game_ids"]
    require(
        manifest["game_ids"] == catalog, "Public25 catalog differs from the fixed suite"
    )
    require(manifest["command_budget"] == "unlimited", "Public25 action budget differs")
    require(manifest["commit"] == expected_revision, "Public25 source revision differs")
    require(
        [row["game_id"] for row in report["games"]] == catalog,
        "Public25 report game IDs differ from its manifest",
    )
    campaign_limit = manifest.get("ordinary_action_budget")
    if campaign_limit is not None:
        public25 = tomllib.loads((ROOT / "config/v13_public25.toml").read_text())
        require(type(campaign_limit) is int and campaign_limit == public25["execution"]["max_ordinary_actions"],
                "Public25 ordinary action budget differs from the suite")
    results = []
    verified_attempts = []
    for game, verdict in zip(catalog, report["games"], strict=True):
        case = directory / game
        attempt = verdict.get("selected_attempt")
        require(attempt in (None, "transport-retry"), f"Unsupported attempt for {game}")
        ordinary_limit = campaign_limit
        discarded = []
        if attempt:
            check_profile(case / "agent.toml", game, ordinary_limit)
            original_profile = case / "public/agent.toml"
            if original_profile.is_file():
                check_profile(original_profile, game, ordinary_limit)
            original = verdict.get("discarded_transport_attempt")
            require(
                isinstance(original, dict),
                f"Missing original attempt verdict for {game}",
            )
            discarded.append(audit_case(case / "public", game, original))
            if ordinary_limit is not None:
                ordinary_limit -= charged_ordinary_actions(case / "public")
                require(ordinary_limit > 0, f"No remaining budget for retry of {game}")
            case = case / attempt
        check_profile(case / "agent.toml", game, ordinary_limit)
        actual_profile = case / "public/agent.toml"
        if actual_profile.is_file() or verdict.get("verdict") == "WIN":
            check_profile(actual_profile, game, ordinary_limit)
        if ordinary_limit is not None:
            require(charged_ordinary_actions(case / "public") <= ordinary_limit,
                    f"Ordinary action budget exceeded for {game}")
        selected = audit_case(case / "public", game, verdict)
        if discarded:
            selected["discarded_attempts"] = discarded
        attempts = [*discarded, selected]
        verified_attempts.extend(attempts)
        selected["observed_peak_levels"] = max(run["peak_levels"] for run in attempts)
        selected["any_attempt_started"] = any(
            run["states"].get("actions", 0) > 0 for run in attempts
        )
        results.append(selected)
    wins = sum(case["verified_win"] for case in results)
    complete = wins == len(catalog) and report["status"] == "PASS"
    return {
        "revision": expected_revision,
        "solver_source_sha256": manifest["solver_source_sha256"],
        "P44": "PASS"
        if complete
        else "PENDING"
        if report["status"] == "IN_PROGRESS"
        else "FAIL",
        "verified_wins": wins,
        "games_started": sum(case["any_attempt_started"] for case in results),
        "confirmed_actions": sum(
            case["states"].get("actions", 0) for case in verified_attempts
        ),
        "confirmed_resets": sum(
            case["states"].get("resets", 0) for case in verified_attempts
        ),
        "games": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign", type=Path)
    parser.add_argument("--revision", required=True)
    args = parser.parse_args()
    report = audit_campaign(args.campaign, args.revision)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return int(report["P44"] != "PASS")


if __name__ == "__main__":
    raise SystemExit(main())
