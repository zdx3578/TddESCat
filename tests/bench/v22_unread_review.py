"""Read previously unused review outputs in a new diagnostic. Never change their historical credit."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from time import time_ns

from scripts.v14_public_prefix import read_public_file
from scripts.v14_public_windows import original_run_status
from scripts.v19_reflection_audit import ledger
from scripts.v21_review_delivery import audit_delivery, require
from tddesc_tools.deep_review import inspect
from tddesc_tools.review_consumers import owner_followup, reset_boundary


def review_game(public, commit, previous):
    state = original_run_status(public)
    rows, digest = ledger(public, state["introspection_log"], "introspection", "elapsed_seconds")
    require(state["launch_identity"] == "verified" and state["state"] == "FINISHED"
            and state["implementation_commit"] == rows[0]["implementation"] == previous["implementation"] == commit
            and previous["ledger_sha256"] == digest and "review_followups_version" not in rows[0],
            "Not the original pre-follow-up stream")
    delivery = audit_delivery(rows, True, outcomes=True)
    require(all(previous["review_delivery"][k] == v for k, v in delivery.items()),
            "Changed original review ledger")
    tasks = {r["obligation"]: r["source"] for r in rows if r["kind"] == "due"}
    checked = {r["attempt"]: r for r in rows if r["kind"] == "checked"}
    effective = {r["obligation"]: r["attempt"] for r in delivery["timeline"]}
    admissions = {r["attempt"]: r["time_ns"] for r in rows if r["kind"] == "review_admission"}
    following = {t["previous"]: k for k, t in tasks.items() if t["kind"] == "dispatch"}
    routes = {r["event"]: r for r in rows if r["kind"] == "route" and r["inspect_owners"]}
    outcomes = []
    for attempt in delivery["currently_unread"]:
        hit = checked[attempt]
        key = hit["obligation"]
        task, result = tasks[key], hit["result"]
        item = dict(obligation=key, attempt=attempt, original_task=task, original_read_ns=None,
                    admitted_ns=admissions[attempt], closed_ns=rows[-1]["time_ns"], original_status=result["status"],
                    first_independent_use_ns=time_ns(), state="not_applicable", consumer=None)
        require(effective[key] == attempt and hit["superseded"] is False, "Inactive historical review")
        outcomes.append(item)
        if result["status"] != "verified":
            item.update(state="unverified_input", first_independent_use_ns=None)
            continue
        if task["kind"] == "owners":
            route = routes[task["event"]]
            require(route["manifest"] == task["manifest"] and route["walk_ns"] > route["decision_seconds"]*1e9,
                    "Owner reread changed its checkpoint opportunity")
            fresh = inspect(public, dict(task, followups=1))
            require({k: v for k, v in fresh.items() if k != "followup"} == result, "Changed owner response")
            proof = owner_followup(public, task, fresh)
            item.update(consumer="owner_followup", route=route)
        elif task["kind"] == "dispatch" and result["action"] == {"id": 0}:
            next_key = following.get(task["event"])
            if next_key is None or next_key not in effective:
                item.update(state="no_successor", first_independent_use_ns=None)
                continue
            issued = checked[effective[next_key]]["result"]
            if issued.get("status") != "verified" or not issued["action"]["id"]:
                item.update(state="no_verified_paid_successor", first_independent_use_ns=None)
                continue
            require(inspect(public, task) == result and inspect(public, tasks[next_key]) == issued,
                    "Changed dispatch or successor response")
            proof = reset_boundary(public, task["event"], result, tasks[next_key]["event"], issued)
            item.update(consumer="reset_boundary", successor_attempt=effective[next_key])
        else:
            item.update(state="unrouted", first_independent_use_ns=None)
            continue
        item.update(state="independently_checked", evidence=proof, finished_ns=time_ns())
        require(item["closed_ns"] < item["first_independent_use_ns"] <= item["finished_ns"],
                "Historical follow-up predates original closure")
    return dict(ledger_sha256=digest, effective=len(delivery["timeline"]), first_reads=delivery["first_reads"],
                original_unread=delivery["currently_unread"], outcomes=outcomes)


def run(archive, reviews, output):
    archive, reviews = archive.resolve(strict=True), reviews.resolve(strict=True)
    dest = output.resolve()
    require(not dest.exists() and not dest.is_relative_to(archive) and not dest.is_relative_to(reviews),
            "Use an independent, new diagnostic directory")
    launch = json.loads(read_public_file(archive, "captures/collection-start.json")[0])
    require(len(set(launch["games"])) == len(launch["games"]) == 25, "Incomplete collection")
    dest.mkdir(parents=True)
    counts, uses, sources, started = Counter(), Counter(), {}, time_ns()
    for game in launch["games"]:
        require(Path(game).name == game, "Invalid archived game name")
        status = json.loads(read_public_file(archive, f"checks/{game}/status.json")[0])
        public = Path(status["public"]).resolve(strict=True)
        require(public.is_relative_to(archive/"captures"/game/game) and status["game"] == game
                and status["commit"] == launch["commit"], "Substituted public archive")
        raw = read_public_file(reviews, f"{game}/reflection.json")[0]
        result = review_game(public, launch["commit"], json.loads(raw))
        result.update(game=game, input_review=sha256(raw).hexdigest())
        encoded = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2).encode()
        (dest/(game+".json")).write_bytes(encoded)
        sources[game] = sha256(encoded).hexdigest()
        counts.update(r["state"] for r in result["outcomes"])
        uses.update(r["consumer"] for r in result["outcomes"] if r["consumer"])
        print(game, len(result["original_unread"]), flush=True)
    summary = dict(scope="retrospective_review_only", original_first_reads_changed=False,
                   commit=launch["commit"], started_ns=started, ended_ns=time_ns(),
                   counts=counts, consumers=uses, reports=sources)
    (dest/"summary.json").write_text(json.dumps(summary, allow_nan=False, indent=2))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("reviews", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    run(args.archive, args.reviews, args.output)
