"""Cross-check the Julia rolling-origin ablation, never a live game score."""
from collections import Counter, defaultdict
from pathlib import Path
import argparse
import json

from scripts.v20_target_audit import load, require
from scripts.v21_response_operator import OperatorAudit, Screen, encoded, forecast, settle


def verify(public, rows, last_command, *, reviews=False):
    require(last_command > 0 and rows, "No replay receipts")
    game = load(public / "arc-source.json")["game_id"]
    history = OperatorAudit()
    prior = ref = None
    counts = Counter()
    for file in sorted((public / "events").glob("*.json")):
        event = load(file)
        if event["sequence"] > last_command:
            break
        require(event["before_ref"] == ref and event["completion"] == "confirmed", "Changed prefix")
        ref = event["event_id"]
        blob = event["response_blob"]
        response = load(public / "blobs" / blob, blob)
        if not event["action"]["id"]:
            history.history.clear()
            prior = response
            continue
        require(counts["ordinary"] < len(rows), "Missing executed command")
        row = rows[counts["ordinary"]]
        counts["ordinary"] += 1
        require(row["game"] == game and row["action"] == event["action"], "Different execution")
        prediction = row["prediction"]
        old = forecast(history.history, event["before_ref"], Screen(prior["frame"][-1]),
                       tuple(prediction["command"]), route=False, version=prediction["version"])
        removed = [dict(kind=p["kind"], mode=p["mode"], paid=[a["paid"] for a in p.get("attempts", [])])
                   for p in old["parts"]]
        require(encoded(removed) == encoded(row["removed"]), "Invalid read ablation")
        require(encoded(settle(old, event, prior, response)) == encoded(row["alternative"]),
                "Aborted or misreported read ablation")
        if prediction["version"] >= 6:
            no_contacts = None
            if prediction["contact"]:
                simpler = forecast(history.history, event["before_ref"], Screen(prior["frame"][-1]),
                                   tuple(prediction["command"]), contacts=False, version=prediction["version"])
                no_contacts = settle(simpler, event, prior, response)
                counts["contacts"] += 1
                counts["contact_" + no_contacts["status"] + "_to_" + row["check"]["status"]] += 1
            require(encoded(no_contacts) == encoded(row["contact_removed"]), "Invalid contact ablation")
        if prediction["version"] >= 12:
            baseline = None
            if any(p["kind"] == "companion" for p in prediction["parts"]):
                previous = forecast(history.history, event["before_ref"], Screen(prior["frame"][-1]),
                                    tuple(prediction["command"]), version=11)
                baseline = settle(previous, event, prior, response)
                counts["companions"] += 1
                counts["uncoupled_" + baseline["status"] + "_to_" + row["check"]["status"]] += 1
            require(encoded(baseline) == encoded(row["companion_removed"]), "Invalid motion companion ablation")
        if prediction["version"] >= 15:
            baseline = None
            if any((p.get("exposure", p).get("stroke") or {}).get("ranking") for p in prediction["parts"]):
                previous = forecast(history.history, event["before_ref"], Screen(prior["frame"][-1]),
                                    tuple(prediction["command"]), version=14)
                baseline = settle(previous, event, prior, response)
                counts["duration_rankings"] += 1
                counts["unranked_" + baseline["status"] + "_to_" + row["check"]["status"]] += 1
            require(encoded(baseline) == encoded(row["duration_removed"]), "Invalid duration ablation")
        if prediction["version"] >= 20:
            baseline = None
            if any(p["kind"] == "recolor" for p in prediction["parts"]):
                previous = forecast(history.history, event["before_ref"], Screen(prior["frame"][-1]),
                                    tuple(prediction["command"]), version=19)
                baseline = settle(previous, event, prior, response)
                counts["repaint"] += 1
                counts["without_repaint_" + baseline["status"] + "_to_" + row["check"]["status"]] += 1
            require(encoded(baseline) == encoded(row["repaint_removed"]), "Invalid repaint ablation")
        if prediction["version"] >= 21:
            baseline = None
            if any("shared" in p.get("exposure", {}) for p in prediction["parts"]):
                previous = forecast(history.history, event["before_ref"], Screen(prior["frame"][-1]),
                                    tuple(prediction["command"]), version=20)
                baseline = settle(previous, event, prior, response)
                counts["shared"] += 1
                counts["without_shared_" + baseline["status"] + "_to_" + row["check"]["status"]] += 1
            require(encoded(baseline) == encoded(row["shared_removed"]), "Invalid common stroke ablation")
        if prediction["version"] >= 23:
            baseline = None
            if any(p["kind"] == "reversible" for p in prediction["parts"]):
                previous = forecast(history.history, event["before_ref"], Screen(prior["frame"][-1]),
                                    tuple(prediction["command"]), version=22)
                baseline = settle(previous, event, prior, response)
                counts["reversible"] += 1
                counts["without_inverse_" + baseline["status"] + "_to_" + row["check"]["status"]] += 1
            require(encoded(baseline) == encoded(row["inverse_removed"]), "Invalid inverse ablation")
        session = dict(response_operator_version=prediction["version"])
        decision = dict(query_batch=dict(transfer=False), response_operator=prediction)
        check = dict(response_operator=row["check"])
        if prediction["version"] >= 9:
            session["operator_monitor_version"] = 1
            decision["operator_judgment"] = row["judgment"]
            check["operator_judgment"] = row["feedback"]
        if reviews:
            name = event["command_ref"]+".json"
            dispatched = load(public / "decisions" / name)
            arb = dispatched.get("task_arbitration") or {}
            decision["window_construction_request"] = dispatched.get("window_construction_request")
            confirmed = load(public / "checks" / name)
            check["event_ref"] = event["event_id"]
            for key in ("window_construction_feedback", "window_history_feedback"):
                if key in confirmed:
                    check[key] = confirmed[key]
            if row.get("comparisons") is not None:
                check["window_comparisons"] = row["comparisons"]
                counts["addressed_requests"] += len(row["comparisons"])
            comp = arb.get("comparison") or {}
            decision["task_arbitration"] = dict(
                choice=arb.get("choice"), window_history_review=arb.get("window_history_review"),
                comparison={k: comp[k] for k in ("permutation_experiment", "slot_experiment", "pulse_experiment")
                            if k in comp})
        history.verify(session, decision, check, event, prior, response)
        if reviews and (audit := row["judgment"].get("reviews")):
            counts["reviews"] += len(audit["decisions"])
            counts["additional_forecasts"] += len(audit["alternatives"])
            counts["changed_commands"] += sum(bool(r["slot"]) for r in audit["decisions"])
        prior = response
        counts[row["check"]["status"]] += 1
        counts["settlement_differences"] += int(row["check"] != row["alternative"])
        for p in prediction["parts"]:
            for a in p.get("attempts", ()):
                if a["swap"]:
                    counts["swaps"] += 1
                    counts["paired"] += len(a["paired_paid"])
                    counts["primary"] += len(a["paid"])
    require(counts["ordinary"] == len(rows), "Extra executed command")
    return dict(game=game, **counts)


def take_capture(rows, public, limit):
    """Keep runs of one game separate, in the same order as the Julia command line."""
    game = load(public / "arc-source.json")["game_id"]
    group = rows.get(game)
    require(group, "No replay for this capture")
    used = 0
    for path in sorted((public / "events").glob("*.json")):
        event = load(path)
        if event["sequence"] > limit:
            break
        if not event["action"]["id"]:
            continue
        require(used < len(group) and group[used]["prediction"]["before"] == event["before_ref"],
                "Wrong capture or missing command in replay")
        used += 1
    require(used, "Empty capture")
    result = group[:used]
    del group[:used]
    if not group:
        del rows[game]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reviews", action="store_true")
    parser.add_argument("log", type=Path)
    parser.add_argument("last_command", type=int)
    parser.add_argument("public", type=Path, nargs="+")
    args = parser.parse_args()
    rows = defaultdict(list)
    for line in args.log.read_text().splitlines():
        if line.strip():
            row = json.loads(line)
            rows[row["game"]].append(row)
    for public in args.public:
        batch = take_capture(rows, public, args.last_command)
        print(json.dumps(verify(public, batch, args.last_command, reviews=args.reviews)))
    require(not rows, "Unverified games")


if __name__ == "__main__":
    main()
