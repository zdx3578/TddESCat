"""Bind window requests to later, independently verified changes of work or command."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from scripts.v14_public_prefix import public_blob, read_public_file
from scripts.v21_operator_monitor import request_comparisons
from scripts.v19_reflection_audit import require


def command(action):
    return [action["id"], action.get("x", -1), action.get("y", -1)]


def change(request, result, row, check, decision):
    """No unissued response or whole-intervention gain is attributed to a queue change."""
    owner = request["owner"]
    pair = result["comparison"]
    key = request["id"]
    reply = check["window_"+owner+"_feedback"]
    require(all(request[k] == result[k] == pair[k] for k in ("owner", "window", "id"))
            and result["event"] == pair["event"] == row["event"] == check["event_ref"]
            and result["status"] == pair["status"] == reply["status"]
            and result["verdict"] == row["verdict"] and pair["before"] == row["before"]
            and decision["action"] == row["action"] and pair == check["window_comparisons"][owner]
            and pair == request_comparisons(decision, check, check["operator_judgment"])[owner],
            "Displaced work lost its issued comparison")
    data = dict(owner=owner, request=key, event=row["event"], status=result["status"],
                before=pair["before"], sources=pair["sources"], proof=result["proof"])
    if owner == "history":
        review = decision["task_arbitration"]["window_history_review"]
        old, selected = pair["baseline"]["command"], pair["selected"]["command"]
        require(request == review["request"] and selected == command(row["action"]) != old
                and pair["unissued_outcome"] is None, "Ineffective history review")
        return dict(data, original=old, selected=selected, effect="command", outcome=pair["consequence"])
    require(owner == "construction" and request == decision["window_construction_request"]
            and pair["without_outcome"] is None and pair["attributed_to_slice"] is None,
            "Unverified construction request")
    old, selected = pair["baseline"], pair["selected"]
    moved = pair["status"] == "construction_slice_reordered"
    candidates = reply.get("candidates")
    if candidates is not None:
        require(type(candidates) is list and candidates and len(set(candidates)) == len(candidates)
                and old == candidates[0] and selected in candidates and (selected != old) == moved
                and (not moved or (selected == request["question"] and pair["rank"] > 1)),
                "Construction reported the wrong queue change")
    else:
        require(not moved and old is selected is None, "Absent work was claimed as executed")
    return dict(data, original=old, selected=selected, rank=pair["rank"], queued=pair["queued"],
                constructed_in_intervention=pair["constructed_in_intervention"],
                effect="computation" if moved else "unchanged")


def confirmed(public, request, result, row):
    event = json.loads(read_public_file(public, Path("events")/(row["event"]+".json"))[0])
    name = row["command"]+".json"
    data = read_public_file(public, Path("decisions")/name)[0]
    checks = read_public_file(public, Path("checks")/name)[0]
    proof = json.loads(public_blob(public, result["proof"]))
    require(event["event_id"] == row["event"] == proof["event"] and event["completion"] == "confirmed"
            and event["command_ref"] == row["command"] and event["before_ref"] == row["before"]
            and event["action"] == row["action"] and event["response_blob"] == row["response"]
            and proof["stage"] == "event_fit" and proof["necessary_complete"] is True
            and sha256(checks).hexdigest() == row["check"] == proof["check"]
            and sha256(data).hexdigest() == event["dispatch"]["decision_sha256"],
            "Detached window feedback")
    return change(request, result, row, json.loads(checks), json.loads(data))


def routes(public, windows):
    """Read only settled command and check pairs that the original windows actually consumed."""
    source, asked, consumed = {}, {}, set()
    previous = None
    next_step = 1
    waiting = defaultdict(list)
    counts, changes = Counter(), []
    for window in windows:
        body = json.loads(public_blob(public, window["record"]))
        require(body["start_step"] == window["start"] == next_step and body["end_step"] == window["end"]
                and body["phase"] == "settled" and body["id"] not in source,
                "Window outcome changed its original range")
        if not body["revision"]:
            require(body["previous_record"] == previous, "Interrupted chain of window publications")
        else:
            older = json.loads(public_blob(public, body["previous_record"]))
            require(older["id"] == body["id"] and older["previous_record"] == previous,
                    "Window revision replaced another range")
        previous = window["record"]
        next_step = window["end"]+1
        items = {r["event"]: r for r in body["interventions"]}
        require(len(items) == window["end"]-window["start"]+1 == len(body["interventions"]),
                "Missing intervention in settled window")
        for item in items.values():
            wait = item.get("history_wait")
            if not wait:
                continue
            key = wait["id"]
            require(key in asked and asked[key]["owner"] == "history" and key not in consumed
                    and wait["window"] == asked[key]["window"], "Waiting without an earlier request")
            waiting[key].append(dict(event=item["event"], sequence=item["sequence"], reason=wait["reason"]))
            counts["waits"] += 1
        for response in body["previous_consumptions"]:
            if response["owner"] not in ("history", "construction"):
                continue
            key = response["id"]
            require(key in asked and key not in consumed and response["event"] in items,
                    "Repeated or foreign window consumption")
            request = asked[key]
            row = items[response["event"]]
            item = confirmed(public, request, response, row)
            origin = source[request["window"]]
            require(origin < window["start"] and all(w["sequence"] < row["sequence"] for w in waiting[key]),
                    "A window cannot consume a future recommendation")
            item.update(source_end=origin, confirmed_end=window["end"], waits=waiting.pop(key, []),
                        first_followup=origin == window["start"]-1)
            counts["first_followup_changes"] += int(item["first_followup"] and item["effect"] != "unchanged")
            counts[item["effect"]] += 1
            counts["resumed"] += int(bool(item["waits"]) and item["effect"] == "command")
            changes.append(item)
            consumed.add(key)
        source[body["id"]] = window["end"]
        for request in body["pending_requests"]:
            if request["owner"] not in ("history", "construction"):
                continue
            key = request["id"]
            require(key not in consumed and (request["window"] == body["id"] if key not in asked
                                             else asked[key] == request), "Window request changed its origin")
            asked[key] = request
    counts["requests"] = len(asked)
    counts["unconfirmed"] = len(asked.keys()-consumed)
    return dict(counts=dict(counts), changes=changes, waiting=dict(waiting),
                unconfirmed=sorted(asked.keys()-consumed))
