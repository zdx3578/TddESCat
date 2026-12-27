"""Independently read settled public windows and compare the Julia withdrawal probe."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from scripts.v14_effect_alternatives import confirmation_groups, record_confirmation_group
from scripts.v14_public_diagnosis_audit import (
    ConstructionSources, check_window_comparison, checked_construction_attempts, checked_request_routing, digest,
)
from scripts.v14_public_prefix import public_blob, read_public_file
from scripts.v19_reflection_audit import require
from scripts.v22_window_effects import routes


def review(public, trace):
    def read(name):
        return json.loads(read_public_file(public, Path(name))[0])

    session = read("learning/session.json")
    require(session["window_carry_version"] == 2, "Expected historical version 2 records")
    head = read("learning/cognitive-current.json")["manifest"]
    latest = json.loads(public_blob(public, head))["self_diagnosis"]
    ref = latest["record"]
    windows = []
    while ref:
        body = json.loads(public_blob(public, ref))
        require(body["phase"] == "settled" and not body["revision"], "Expected directly settled observations")
        windows.append(dict(start=body["start_step"], end=body["end_step"], record=ref))
        ref = body["previous_record"]
    windows.reverse()
    actual = routes(public, windows)
    groups = confirmation_groups(session)
    events, original, waiting, basis = {}, {}, {}, {}
    sources, retired = ConstructionSources(), set()
    by_command = {r["command"]: r for r in trace}
    require(len(by_command) == len(trace), "Duplicate probe")
    counts = Counter()
    prior_event = previous_request = None
    for window in windows:
        body = json.loads(public_blob(public, window["record"]))
        for step, row in enumerate(body["interventions"], window["start"]):
            event, command = row["event"], row["command"]
            raw = read(f"events/{event}.json")
            if prior_event and raw["before_ref"] != prior_event:
                cursor, sequence = raw["before_ref"], raw["sequence"] - 1
                while cursor != prior_event:
                    boundary = read(f"events/{cursor}.json")
                    require(boundary["event_id"] == cursor and boundary["action"]["id"] == 0
                            and boundary["completion"] == "confirmed" and boundary["sequence"] == sequence,
                            "Gap not justified by a confirmed reset")
                    cursor, sequence = boundary["before_ref"], sequence - 1
                    counts["resets"] += 1
                require(sequence == events[prior_event]["sequence"], "Missing reset predecessor")
                if previous_request:
                    check_reset_counterfactual(body, *previous_request)
                    counts["reset_counterfactuals"] += 1
                previous_request = None
            prior_event = event
            decision = read_public_file(public, Path(f"decisions/{command}.json"))[0]
            check = read_public_file(public, Path(f"checks/{command}.json"))[0]
            require(sha256(decision).hexdigest() == raw["dispatch"]["decision_sha256"]
                    and sha256(check).hexdigest() == row["check"]
                    and raw["command_ref"] == command and event == raw["event_id"] and event not in events,
                    "Detached public intervention")
            decision, check = json.loads(decision), json.loads(check)
            require(check["event_ref"] == event and check.get("scoped_settlement") == row.get("scoped_settlement"),
                    "Changed settlement")
            record_confirmation_group(groups, raw, decision, check, lambda key: (events[key],))
            events[event] = raw
            request = decision.get("window_construction_request")
            if request:
                reply = check["window_construction_feedback"]
                require(request == original[request["id"]], "Unissued request")
                check_window_comparison(request, row, dict(reply, comparison=check["window_comparisons"]["construction"]))
                sources.verify(request)
                previous_request = request, row["sequence"] - step
                counts[request["source"]["revision"]["cause"]] += 1
                if trace:
                    result = by_command.pop(command)
                    compare_probe(public, row, request, reply, result, sources)
                    counts["cuts"] += 1
            sources.observe(event, check.get("scoped_settlement"))
        due = {r["id"]: r for r in body["previous_consumptions"] if r["owner"] == "construction"}
        retired.update(due)
        waiting, inherited = checked_construction_attempts(body, original, due, retired, waiting, basis)
        retired.update(r["prior"] for r in body["construction_superseded"])
        basis = checked_request_routing(body, groups, previous=basis, inherited=inherited)
        original = {r["id"]: r for r in body["pending_requests"] if r["owner"] == "construction"}
        counts["pending_across_windows"] += len(original)
    require(latest["construction_evidence"] == basis and latest["construction_waiting"] == waiting
            and not by_command, "Open comparison or incomplete withdrawal probes")
    return dict(head=head, windows=len(windows), ordinary=len(events), observed=actual["counts"], review=dict(counts))


def check_reset_counterfactual(body, request, previous_segment):
    """Keep a real earlier request pending hypothetically over a real reset."""
    source = dict(request["source"], version=3, segment=previous_segment)
    key = digest([request["question"], request["catalog"], request["scope"], source])
    old = dict(request, id=key, source=source)
    segment = body["source_sequence"] - body["end_step"]
    require(segment > previous_segment, "Missing separator at the public reset")
    retired = dict(prior=key, replacement=None, segment=segment)
    trial = dict(body, proposals=[], pending_requests=[], construction_superseded=[retired])

    def verify(replay):
        return checked_construction_attempts(replay, {key: old}, {}, set(), {}, {}, verify_sources=True)

    require(verify(trial) == ({}, {}), "Pre-reset construction still active")
    try:
        verify(dict(trial, pending_requests=[old], construction_superseded=[]))
    except ValueError:
        return
    raise ValueError("Earlier priority was restored after reset")


def compare_probe(public, row, request, reply, result, sources):
    before = row["before"]
    pointer = json.loads(read_public_file(public, Path(f"learning/cognitive-journal/{before}-settled.json"))[0])
    source = request["source"]
    required = {fact["id"] for fact in sources.live[source["id"]].values() if fact["event"] in source["events"]}
    header = json.loads(public_blob(public, pointer["manifest"]))
    segment = header["sequence"] - header["cognitive_progress"]["counts"]["N"]
    identity = digest([request["question"], request["catalog"], request["scope"],
                       dict(source, version=3, segment=segment)])
    require(result["segment"] == segment and result["digest"] == pointer["manifest"] and result["event"] == before
            and result["receipt"] == row["event"] and result["cause"] == source["revision"]["cause"]
            and result["origin"] == source["events"] and result["previous"] == request["id"]
            and result["trial"] == identity and required and sorted(result["cut"]) == sorted(required)
            and result["observed"] == result["admitted"] == reply["status"]
            and result["withdrawn"] == "stale_construction_scope", "Probe changed the original witness, cut or answer")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("--probe-log", type=Path)
    args = parser.parse_args()
    probes = []
    if args.probe_log:
        probes = [json.loads(line.removeprefix("evidence ")) for line in args.probe_log.read_text().splitlines()
                  if line.startswith("evidence ")]
        require(probes, "Empty withdrawal probe")
    print(json.dumps(review(args.public, probes), ensure_ascii=False, sort_keys=True))
