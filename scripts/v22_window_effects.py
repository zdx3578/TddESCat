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


def publication_key(record):
    return tuple(record[field] for field in ("question", "definition", "proof"))


def publication_at(public, event, phase, sequence):
    """Read a committed library at its original cutoff, including a missing release."""
    import re

    path = Path("learning/cognitive-journal") / f"{event}-{phase}.json"
    pointer = json.loads(read_public_file(public, path)[0])
    body = json.loads(public_blob(public, pointer["manifest"]))
    require(body["event"] == event and body["changes"]["phase"] == phase and
            (body["sequence"] < sequence if phase == "dispatch" else body["sequence"] == sequence),
            "Construction publication has a different cutoff")
    ref = ((body.get("knowledge_release") or {}).get("library") or {}).get("construction")
    if ref is None:
        return None, []
    require(isinstance(ref, str) and re.fullmatch("[0-9a-f]{64}", ref), "Invalid construction release reference")
    raw = read_public_file(public, Path("publication") / f"construction-{ref}.json")[0]
    require(sha256(raw).hexdigest() == ref, "Changed construction release")
    return ref, json.loads(raw)["evidence"]


def contains_witness(rows, published, program):
    from scripts.v14_public_validation import semantic_digest

    for row in rows:
        proof = row.get("typed_evidence")
        if (proof is None or (proof["question"], row["stable_id"], proof["evidence_ref"]) != publication_key(published)
                or proof.get("catalog") != published["catalog"] or proof["structure"]["row_program"] != program):
            continue
        samples = proof["samples"]
        require(samples and semantic_digest(samples) == proof["evidence_ref"]
                and proof["structure"]["definition"]["stable_id"] == row["stable_id"]
                and [s["event"] for s in samples] == row["events"], "Unbound construction training evidence")
        return True
    return False


def publication_change(public, request, row, reply):
    witness = reply["publication"]
    require(reply["status"] in {"ordinary_slice_already_due", "construction_slice_reordered"}
            and reply["selected"] == witness["question"] == request["question"]
            and request["catalog"] == witness["catalog"] == reply["catalog"]
            and reply.get("program") is not None and reply["constructed_in_intervention"] >= 1,
            "Construction publication does not belong to the addressed slice")
    before, old = publication_at(public, row["before"], "dispatch", row["sequence"])
    after, new = publication_at(public, row["event"], "event_fit", row["sequence"])
    present = contains_witness(new, witness, reply["program"])
    prior = contains_witness(old, witness, reply["program"])
    return dict(**witness, program=reply["program"], before=before, after=after,
                status="not_visible" if not present else "existing" if prior else "first_publication",
                first_use=None, command_increment=None)


def first_publication_use(public, row, use, publication):
    event = json.loads(read_public_file(public, Path("events")/(row["event"]+".json"))[0])
    data = read_public_file(public, Path("decisions")/(row["command"]+".json"))[0]
    checks = read_public_file(public, Path("checks")/(row["command"]+".json"))[0]
    require(event["event_id"] == use["event"] == row["event"] and event["completion"] == "confirmed"
            and event["command_ref"] == row["command"] and event["before_ref"] == use["before"] == row["before"]
            and event["sequence"] == use["cutoff"] == row["sequence"]
            and event["action"] == use["action"] == row["action"] and event["response_blob"] == use["response"] == row["response"]
            and sha256(data).hexdigest() == event["dispatch"]["decision_sha256"]
            and sha256(checks).hexdigest() == row["check"] and publication_key(use) == publication_key(publication),
            "Detached first construction use")
    decision, proof = json.loads(data), json.loads(checks)
    readings = [u for u in proof["public_relation_feedback"]["construction_uses"]
                if publication_key(u) == publication_key(publication)]
    require(proof["event_ref"] == row["event"] and decision["action"] == use["action"] and use in readings,
            "Missing original construction consumer")
    for reading in readings:
        links = [entry for entry in decision.get("construction_use_lineage", ())
                 if all(entry[k] == reading[k] for k in ("query", "problem", "question", "definition", "proof"))]
        require(len(links) == 1 and all(reading[k] == use[k] for k in
                ("event", "before", "response", "action", "cutoff")), "Detached first construction read")
    ref, evidence = publication_at(public, row["before"], "dispatch", row["sequence"])
    require(contains_witness(evidence, publication, publication["program"]), "Consumption after a lost publication")
    return dict(event=row["event"], before=row["before"], sequence=row["sequence"], library=ref,
                reads=[{k: u[k] for k in ("problem", "query", "purpose", "status", "independent")} for u in readings])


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
    check = json.loads(checks)
    item = change(request, result, row, check, json.loads(data))
    if request["owner"] == "construction":
        reply = check["window_construction_feedback"]
        if "publication" in reply:
            item["publication"] = publication_change(public, request, row, reply)
    return item


def routes(public, windows):
    """Read only settled command and check pairs that the original windows actually consumed."""
    source, asked, consumed = {}, {}, set()
    previous = None
    next_step = 1
    waiting = defaultdict(list)
    counts, changes = Counter(), []
    pending, inactive, attempts = {}, set(), {}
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
        positions = {key: step for step, key in enumerate(items, window["start"])}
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
            if request["owner"] == "construction":
                if response["status"] in {"no_construction_work", "stale_construction_scope", "public_scope_changed"}:
                    attempts[key] = (response, row["sequence"])
                    counts["blocked_attempts"] += 1
                elif request.get("source", {}).get("version") == 3 and response["status"] in {
                        "ordinary_slice_already_due", "construction_slice_reordered"}:
                    attempts[key] = (response, row["sequence"])
                if request.get("source", {}).get("version") == 3:
                    require(request["source"]["segment"] == row["sequence"] - positions[row["event"]],
                            "Construction crossed a public reset")
                    item["demand"] = dict(question=request["question"], source=request["source"])
                if "continuation" in request:
                    item["continuation"] = request["continuation"]
                    counts["retried_slices"] += int(response["status"] in {
                        "ordinary_slice_already_due", "construction_slice_reordered"})
                if publication := item.get("publication"):
                    counts["slice_" + publication["status"]] += 1
                    if publication["status"] == "first_publication":
                        pk = publication_key(publication)
                        require(pk not in pending, "Overlapping unsatisfied publications")
                        pending[pk] = row["sequence"], publication
            changes.append(item)
            consumed.add(key)
        # Resolve only the first later receipt for an exact new publication.
        # Observations issued before its construction or on the same event
        # cannot be credited. A queue change supplies no command comparison.
        for row in sorted(items.values(), key=lambda r: r.get("sequence", 0)):
            if not pending:
                break
            for use in row.get("construction_uses") or ():
                key = publication_key(use)
                if key not in pending or row["sequence"] <= pending[key][0]:
                    continue
                _, publication = pending.pop(key)
                publication["first_use"] = first_publication_use(public, row, use, publication)
                counts["first_publication_uses"] += 1
        for retired in body.get("construction_superseded", ()):
            prior = retired["prior"]
            require(prior in asked and asked[prior]["owner"] == "construction", "Unknown superseded construction")
            if retired.get("replacement") is None:
                require(asked[prior]["source"]["version"] == 3 and asked[prior]["source"]["segment"]
                        < retired["segment"] == body["source_sequence"] - window["end"],
                        "Invalid construction reset retirement")
                counts["reset_retirements"] += 1
            attempts.pop(prior, None)
            if prior not in consumed:
                inactive.add(prior)
            counts["superseded"] += 1
        source[body["id"]] = window["end"]
        for request in body["pending_requests"]:
            if request["owner"] not in ("history", "construction"):
                continue
            key = request["id"]
            require(key not in consumed and (request["window"] == body["id"] if key not in asked
                                             else asked[key] == request), "Window request changed its origin")
            require(key not in inactive, "Superseded request returned")
            if "continuation" in request and key not in asked:
                retry = request["continuation"]
                earlier, sequence = attempts.pop(retry["parent"], (None, None))
                if earlier is not None and request.get("source", {}).get("version") == 3:
                    require(request["source"]["segment"] == asked[retry["parent"]]["source"].get("segment"),
                            "Construction retry crossed a public reset")
                require(earlier is not None and all(earlier[f] == retry[f] for f in ("event", "proof", "status"))
                        and request["question"] == asked[retry["parent"]]["question"],
                        "Construction retry borrowed a different attempt")
                if earlier["status"] in {"ordinary_slice_already_due", "construction_slice_reordered"}:
                    parent = asked[retry["parent"]]
                    proposal = next((r for r in body["proposals"] if r["id"] == retry["proposal"]), None)
                    seen = parent.get("continuation", {}).get("support", parent["source"]["events"])
                    triggers = retry["trigger"]
                    require(request["source"].get("version") == 3 and retry["reason"] == "new_source"
                            and proposal and proposal["owner"] == "construction"
                            and all(parent[f] == proposal[f] == request[f] for f in ("question", "scope", "catalog"))
                            and all(parent["source"].get(f) == proposal["source"].get(f) == request["source"].get(f)
                                    for f in ("version", "kind", "id", "revision", "status", "language"))
                            and triggers and triggers == sorted(set(triggers)) and set(triggers).isdisjoint(seen)
                            and all(ref in items and items[ref]["check"] is not None and items[ref]["sequence"] > sequence
                                    and ref in request["source"]["events"] and ref in proposal["source"]["events"]
                                    for ref in triggers), "Completed slice reopened without a later observation")
                    counts["reopened_after_slice"] += 1
                counts["reopened"] += 1
            asked[key] = request
    counts["requests"] = len(asked)
    counts["unconfirmed"] = len(asked.keys()-consumed-inactive)
    if pending:
        counts["awaiting_first_use"] = len(pending)
    return dict(counts=dict(counts), changes=changes, waiting=dict(waiting),
                unconfirmed=sorted(asked.keys()-consumed-inactive))
