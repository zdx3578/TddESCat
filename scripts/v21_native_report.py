"""Recompute V21 intervention windows from closed native captures, one session at a time."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from scripts.check_v13_process import replay_matches
from scripts.v14_click_binding import checked_click_binding
from scripts.v14_public_prefix import public_blob, read_public_check
from scripts.v14_public_windows import original_launch_identity
from scripts.v19_count_demand_audit import audit as count_audit
from scripts.v20_target_audit import audit as target_audit, load, require
from scripts.v21_queries import audit


def summarize(public, *, diagnostic=None):
    state = load(public / "supervision.json")
    require(state["state"] == "FINISHED" and original_launch_identity(public, state) == "verified",
            "Require a closed native session launched from an identified commit")
    session = load(public / "learning/session.json")
    run = load(public / "public-run.json")
    target = session["frozen"]
    learned = run["learned"]
    queries = audit(public)
    index = {r["event"]: r for r in queries["trace"]}
    receipts = []
    ordinary = []
    actions, controls = Counter(), Counter()
    scopes = set()
    opportunities = Counter()
    parameters = set()
    peak = 0
    prior = None
    chain = sha256()
    for path in sorted((public / "events").glob("*.json")):
        event = load(path)
        key = event["event_id"]
        require(path.stem == key, "Wrong public event file")
        chain.update(sha256(path.read_bytes()).digest())
        receipts.append((key, event["response_blob"], event["frame_count"]))
        response = json.loads(public_blob(public, event["response_blob"]))
        peak = max(peak, response["levels_completed"])
        action = event["action"]
        if not action["id"]:
            prior = response
            continue
        name = event["command_ref"] + ".json"
        decision = load(public / "decisions" / name, event["dispatch"]["decision_sha256"])
        check = read_public_check(public, name)
        actions[action["id"]] += 1
        menu = prior["available_actions"]
        require(action["id"] in menu, "Selected an unavailable command")
        opportunities.update(set(menu))
        if action["id"] == 6:
            point = action["x"], action["y"]
            require(all(type(i) is int and i in range(64) for i in point), "Out of bounds command")
            parameters.add(point)
        for c in check.get("control_qualifications") or ():
            if c["question"] != c["representative"]:
                continue
            scopes.add(c["scope"])
            controls["settled"] += 1
            controls["admitted"] += int(c["admitted"] is not None)
            controls["reencounter"] += int(c["grant"] is not None)
            controls["withdrawn"] += int(c["withdrawal"] is not None)
            controls["supported_outside"] += int(c["source_outside"] and c["status"] == "supported")
        row = index.get(key)
        batch = decision.get("query_batch")
        primary = (decision.get("task_arbitration") or decision.get("query_arbitration") or {})["choice"]
        participating = [p for p in batch["proposals"] if p["served"]] if batch else []
        details = dict(event=key, action=action, primary=primary["reason"], control=primary["control"],
                       levels=response["levels_completed"], changed=False, selected=False, cases=[])
        if 6 in menu:
            trace = checked_click_binding(decision, check, event, prior, response, required=True)
            domain = decision["click_binding_domain"]
            require(sum(domain["counts"].values()) == 4096, "Incomplete point partition")
            details["points"] = dict(counts=domain["counts"], visited=domain["visited"],
                                     partition=domain["partition"])
            if trace:
                details["points"].update(selected=trace["selected"]["kind"], phases=len(trace["phases"]),
                                         changed=sum(r["component"] == "changed" for r in trace["phases"]))
        if batch:
            require(row is not None, "Missing audited query batch")
            attempts = {a["id"]: a for a in batch["attempts"]}
            details.update(without=row["without"], changed=row["changed"], selected=bool(row["selected"]),
                           attempts=len(attempts), proposals=row["proposals"],
                           consumers=sum(len(a["consumers"]) for a in attempts.values()),
                           blockers=Counter(a["reason"] for a in attempts.values()))
            for p in participating:
                result, = [r for r in row["answers"] if r["question"] == p["question"]]
                observations = {r["id"]: r for r in result["observations"]}
                for outcome in result["outcomes"]:
                    request = attempts[outcome["id"]]
                    readings = [observations[k] for k in outcome["readers"]]
                    rejected = [v for o in readings for v in o["excluded"]]
                    details["cases"].append(dict(id=outcome["id"], use=request["request"]["use"],
                        attempt=request["attempt"], previous=request["previous"], missing_since=request["pending_since"],
                        reason=request["reason"], outcome=outcome["status"], readers=len(readings),
                        excluded=sorted(set(rejected))))
        ordinary.append(details)
        prior = response
    require(len(ordinary) == learned["actions"] and len(receipts) == run["recorded"] and not run["quarantined"],
            "Unsettled or quarantined prefix")
    windows = []
    for start in range(0, len(ordinary), 5):
        part = ordinary[start:start+5]
        windows.append(dict(first=start + 1, last=start + len(part),
                            changed=sum(r["changed"] for r in part), selected=sum(r["selected"] for r in part),
                            cases=Counter(c["outcome"] for r in part for c in r["cases"])))
    replay = replay_matches(public, receipts) if (public / "replay.json").exists() else None
    require(target or replay is True, "Ordinary capture lacks full native replay")
    summary = dict(game=run["requested_game_id"], frozen=target, commit=state["implementation_commit"],
                   build=state["solver_source_sha256"], config=state["config_sha256"],
                   event_chain_sha256=chain.hexdigest(), events=len(receipts), actions=len(ordinary),
                   state=learned["state"], peak=peak, replay=replay, windows=windows, trace=ordinary,
                   menu_opportunities=opportunities, action_counts=actions, unique_clicks=len(parameters),
                   queried={k: v for k, v in queries.items() if k != "trace"},
                   control=dict(controls, scopes=len(scopes)), effect_on_win=None, net_time_gain=None)
    if diagnostic is not None:
        from scripts.v14_public_validation import checked_capture
        capture = checked_capture(diagnostic)
        live = capture["summary"]
        origin = live["origin"]
        require(capture["public"].resolve() == public.resolve() and
                origin["status"] == "verified_bounded_launch" and origin["attempt_completed_or_won"] and
                live["actual_actions"] == len(ordinary) and origin["commit"] == state["implementation_commit"],
                "The bounded diagnostic did not close this original capture")
        summary["diagnostic"] = dict(status=origin["status"], receipt_chain_sha256=origin["receipt_chain_sha256"],
                                     budget=live["build"]["ordinary_action_budget"],
                                     unverified_questions=len(live["unverified_questions"]))
    if target:
        summary["target"] = target_audit(public)
    elif session.get("count_plan_version") == 1:
        counts = count_audit(public)
        settlements = [s["settlement"] for s in counts["steps"]]
        summary["count_plan"] = dict(counts["totals"], forecasts=sum(s["forecasts"] for s in settlements),
                                     deviations=Counter(s["first_deviation"]["reason"] for s in settlements
                                                        if s["first_deviation"]))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("--diagnostic", type=Path, help="Reopen a completed native diagnostic and verify all receipts")
    args = parser.parse_args()
    print(json.dumps(summarize(args.public, diagnostic=args.diagnostic), indent=2, ensure_ascii=False))
