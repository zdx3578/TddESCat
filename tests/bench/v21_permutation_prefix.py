"""Replay three judgments from each paid public prefix. Never project a different command into the next event."""
import argparse
import json
from hashlib import sha256
from pathlib import Path

from scripts.check_v13_process import check_command_binding, public_response
from scripts.v14_public_prefix import ordered_event_paths, read_public_file
from scripts.v21_permutation_routes import replay
from tests.bench.check_real_public import frozen_history_priority, frozen_offer_ranking


def census(public):
    remaining, parked, endpoints = set(), set(), set()
    previous = None
    rows = []
    history = sha256()
    first = {}
    for path in ordered_event_paths(public):
        event = json.loads(path.read_bytes())
        response = public_response(public, event)
        check_command_binding(public, event, response["game_id"], previous=previous)
        previous = event, response
        # Deduplicate repeated player-visible prefixes independently of session GUIDs and checkouts.
        prefix = history.hexdigest()
        history.update(json.dumps([event["action"], {k: v for k, v in response.items() if k != "guid"}],
                                  separators=(",", ":"), sort_keys=True).encode())
        if not event["action"]["id"]:
            continue
        name = event["command_ref"] + ".json"
        data, _ = read_public_file(public, Path("decisions") / name)
        if sha256(data).hexdigest() != event["dispatch"]["decision_sha256"]:
            raise ValueError("Missing public decision")
        decision = json.loads(data)
        check = json.loads(read_public_file(public, Path("checks") / name)[0])
        arb = decision.get("task_arbitration") or {}
        if not arb:
            continue
        offers = [p for p in arb["candidates"] if p["ready"]]
        if any("permutation_probe" in p for p in offers):
            domain = {p["question"] for p in offers}
            active = remaining & domain
            independent = active | (domain & (parked | endpoints)) if active else domain.copy()
            branches = set(arb["branch_continuations"]) | set(arb["history_continuations"])
            independent.update(branches)
            independent.update(p["question"] for p in offers if p["control"]
                               and (p.get("root_consequence") or {}).get("guaranteed") is not None
                               and p["root_consequence"]["guaranteed"] < arb["remaining_actions"])
            if not branches and not any(p["question"] in independent and
                                        (p["control"] or p["source"] == "repeat_confirmation") for p in offers):
                independent.update(p["question"] for p in offers if "endpoint_repetition" in p or "common_probe" in p
                            or (p.get("generated_probe") or {}).get("fresh") is True)
                independent.update(p["question"] for p in offers if "operational_probe" in p
                                and p["operational_probe"]["priority"][0] == 1)
            else:
                independent.difference_update(p["question"] for p in offers if p["source"] == "operational")
            winner, _, _ = frozen_offer_ranking(offers, set(arb["ranking_ready"]), arb["service_index"],
                                                priority=frozen_history_priority(arb), compatible=True,
                                                arbitration=arb, check_report=True)
            if winner != arb["choice"] or event["action"] != winner["action"]:
                raise ValueError("Frozen winner differs from public command")
            if "permutation_route" not in arb and arb.get("history_starts") and (
                    arb.get("window_history_wait") or arb.get("window_history_review")):
                raise ValueError("Historical visit comparison lacks a frozen command witness")
            trials = {name: replay(arb, offers, independent, active, name)
                      for name in ("actual", "rank_only", "withdrawn")}
            actual, ranked, withdrawn = trials.values()
            if (actual["eligible"] != sorted(arb["ranking_ready"]) or actual["deadline"] != arb["comparison"].get("deadline")
                    or actual["choice"] != {k: winner[k] for k in ("question", "action")}):
                raise ValueError(f"Service basis drift at {path}")
            old = arb["comparison"].get("permutation_experiment")
            if old and old["without"] != ranked["choice"]:
                raise ValueError("Rank-only alternative disagrees with original decision")
            fields = {k: (a, b) for k, a, b in (("rank", actual, ranked), ("admission", ranked, withdrawn),
                                                ("total", actual, withdrawn))}
            changes = [f"{step}.{key}" for step, (a, b) in fields.items() for key in
                       ("eligible", "deadline", "question", "action")
                       if a.get(key, a["choice"].get(key)) != b.get(key, b["choice"].get(key))]
            for field in changes:
                first.setdefault(field, event["command_ref"])
            rows.append(dict(command=event["command_ref"], event=event["event_id"], prefix=prefix, changes=changes,
                             independent=sorted(independent), **trials))
        remaining = set(arb["ready"]) - set(arb["served"])
        parked.update(arb["blocked"])
        parked.difference_update(arb["ready"], arb.get("retired_controls", ()))
        for row in (check.get("question_settlement") or {}).get("questions", ()):
            if row["source"] == "endpoint" and row["status"] == "pending" and row.get("observation"):
                endpoints.add(row["question"])
            elif row["status"] == "resolved":
                endpoints.discard(row["question"])
    print(public, len(rows), first, flush=True)
    return dict(public=str(public), rows=rows, first=first)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("public", type=Path, nargs="+")
    args = parser.parse_args()
    result = [census(p) for p in args.public]
    with args.report.open("x") as f:
        json.dump(result, f, separators=(",", ":"))
