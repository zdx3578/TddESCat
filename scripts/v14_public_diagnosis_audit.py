"""Compare publicly provable five-step obligations with the live diagnoses."""

from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
from shlex import join

from scripts.v14_public_prefix import (
    check_event_names, confirmed_public_response, expand_public_decision, public_blob, read_public_file, window_public_observation,
)
from tests.bench.v14_computation_process import action_key, canonical, digest, frame_identity, response_context
from tddesc_tools.window_observer import WINDOW_SIZE, window_identity


def diagnosis_records(public, snapshot):
    records = defaultdict(list)
    for ref, publication in snapshot["window_evidence"]["diagnoses"].items():
        raw = public_blob(public, ref)
        record = json.loads(raw)
        if (record["schema_version"] not in (1, 2, 3) or record["parent"] != publication["parent"]
                or record["raw_cutoff"] != publication["event"] or record["source_sequence"] != publication["sequence"]
                or record["phase"] != publication["phase"] or len(raw) != publication["bytes"]
                or record["id"] != window_identity(record["game"],record["first_event"],record["last_event"])):
            raise ValueError("Window diagnosis is detached from its original committed boundary")
        head = json.loads(public_blob(public, publication["manifest"]))
        progress = head["cognitive_progress"]
        recorded_progress = {k: progress[k] for k in ("confirmed","completed","counts","open")}
        if recorded_progress != record["cognition"] or progress["counts"]["N"] != record["end_step"]:
            raise ValueError("Window diagnosis used another cognition watermark")
        records[record["id"]].append((ref,record,publication))
    for variants in records.values():
        variants.sort(key=lambda row: (row[2]["sequence"],row[1]["revision"]))
        if len(variants)>2 or (len(variants)==2 and
                (not variants[-1][1]["revision"] or variants[-1][1]["previous_record"]!=variants[0][0])):
            raise ValueError("Window diagnosis repeated an unmodified obligation")
    return records


def physical_window_delta(current, previous):
    if current is None:
        return None
    if previous is not None and current["generation"] != previous["generation"]:
        return dict(status="process_changed", generation=current["generation"])
    if previous is not None and (current["elapsed_ns"] < previous["elapsed_ns"] or current["requests"] < previous["requests"]):
        raise ValueError("Exact join monitoring moved backwards within a physical process")
    counts = {}
    prior = {} if previous is None else previous["by_lane"]
    for lane, values in current["by_lane"].items():
        before = prior.get(lane,{})
        increments = {key: value-before.get(key,0) for key,value in values.items()}
        if any(type(value) is not int or value<0 for value in increments.values()):
            raise ValueError("Exact join window replaced its cumulative count")
        counts[lane] = increments
    if not prior.keys() <= counts.keys():
        raise ValueError("Exact join window lost an earlier counted lane")
    return dict(status="from_process_start" if previous is None else "between_committed_windows",
                generation=current["generation"], by_lane=counts, unfinished_at_cutoff=current["unfinished"],
                elapsed_ns=None if previous is None else current["elapsed_ns"]-previous["elapsed_ns"])


def preservation_problem(needs, strategies):
    from scripts.v14_public_validation import minimal_distinction_cover

    if not strategies:
        return "no_success", None
    if not needs:
        return "no_other_use", None
    if any(r["menu"] is None for r in strategies):
        return "await_readable_menu", None
    losses = [[i for i, need in enumerate(needs, 1) if need["action"]["id"] not in r["menu"]] for r in strategies]
    cover = minimal_distinction_cover(losses, [s["event"] for s in strategies])
    return ("new_requirement" if cover["status"] == "covered" else "reuse_available"), cover


def successor_menu(action):
    public = action["receipt"]["public"]
    if (public["after"]["state"] != "NOT_FINISHED"
            or public["after"]["levels_completed"] != public["before"]["levels_completed"]
            or any(p["changed"] is None for p in public["phases"])):
        return None
    return sorted(public["after"]["available_actions"])


def checked_preservation_proposals(actions, body, adjudicated, requests, groups=None):
    if "discovery" in body:
        from scripts.v19_discovery import checked_discovery_window
        checked_discovery_window(body)
    cohorts = {}
    unavailable = []
    for action in actions if body["phase"] == "settled" else ():
        ref = action["event"]
        if ref not in adjudicated:
            continue
        audit = action.get("audit")
        if audit is None:
            unavailable.append(ref)
            continue
        arb = audit["arbitration"]
        choice = arb["choice"] or {}
        if choice.get("source") != "public_goal":
            continue
        for item in audit["controls"]:
            answer = item["receipt"]
            if (answer["participation"] != "dispatch" or answer["status"] != "supported"
                    or answer["scope_conflict"] or not answer["source_outside"]
                    or answer["result"].get("preparation") != "proven"):
                continue
            if not item["verified"] or not arb["ranking_verified"]:
                unavailable.append(ref)
            use, = [c["control_use"] for c in audit["before"]["uses"] if c["question"] == choice["question"]]
            d = use["definition"]
            goal = d["target"]["goal"]
            context = digest(d["context"])
            ready = set(arb["ranking_ready"])
            needs = {}
            for p in arb["candidates"]:
                u = p.get("control_use") or {}
                if (p["question"] not in ready or not p["ready"] or not p["control"] or u.get("mode") != "adopt"
                        or p["action"] == choice["action"] or p["source"] == "public_goal" and p["subject"][0] == goal):
                    continue
                needs[p["question"]] = dict(question=p["question"], action=p["action"], scope=u["scope"], grant=u["grant"])
            ordered = [needs[q] for q in sorted(needs)]
            if not set(needs) <= {p["question"] for p in audit["verified_grants"]}:
                unavailable.append(ref)
            key = digest([goal, context, ordered])
            scope = cohorts.setdefault(key, dict(cohort=key, goal=goal, context=context, needs=ordered, strategies=[]))
            strategy = dict(event=ref, action=choice["action"], scope=use["scope"],
                            group=answer["group"], menu=successor_menu(action))
            if body.get("discovery", {}).get("version") in (2, 3, 4, 5):
                before = action["before"]
                from scripts.v14_effect_alternatives import source_group
                strategy.update(before=before, prior_group=source_group(groups if groups is not None else {}, before))
            scope["strategies"].append(strategy)
    problems, proposals = [], []
    for key in sorted(cohorts):
        row = cohorts[key]
        status, cover = preservation_problem(row["needs"], row["strategies"])
        if body.get("discovery", {}).get("version") in (4, 5):
            from scripts.v19_discovery import primary_outcome
            audit = body["discovery"]["methods"][len(problems)]["audit"]
            status, cover = primary_outcome(status, cover, audit)
        row.update(status=status, cover=cover)
        problems.append(row)
        if status == "new_requirement":
            identity = digest(["preserve_legal_commands", body["id"], row])
            proposals.append(dict(id=identity, window=body["id"], owner="preservation", goal=row["goal"],
                                  context=row["context"], cohort=key,
                                  requirements=[row["needs"][j-1] for j in cover["selected"]]))
    actual = [r for r in body["proposals"] if r["owner"] == "preservation"]
    if all(a.get("audit") is not None for a in actions) and (problems != body["preservation_problems"] or proposals != actual):
        raise ValueError("Preservation diagnosis changed a success, a lost command or its private witness")
    pending = {k: v for k, v in requests.items() if v["owner"] == "preservation"}
    if not body["frozen"]:
        pending.update((r["id"], r) for r in actual)
    revoked, seen, removed = {}, {}, []
    for action in actions if body["phase"] == "settled" else ():
        audit = action.get("audit")
        if audit is None or action["event"] not in adjudicated:
            continue
        for row in [r["receipt"] for r in audit["controls"]] + list(audit["role_withdrawals"]):
            change = row.get("withdrawal")
            if change is not None:
                revoked[row["scope"], change["grant"]] = action["event"]
    for identity in sorted(pending) if body["phase"] == "settled" else ():
        req = pending[identity]
        causes = sorted({revoked[r["scope"], r["grant"]] for r in req["requirements"]
                         if (r["scope"], r["grant"]) in revoked})
        key = digest([req["goal"], req["context"], req["requirements"]])
        if causes or key in seen:
            removed.append(dict(id=identity, causes=causes, retained=None if causes else seen[key]))
            del pending[identity]
        else:
            seen[key] = identity
    if unavailable and any(a.get("audit") is None for a in actions):
        return dict(sources_unverified=sorted(set(unavailable)), verified=None)
    if (removed != body["preservation_retirements"] or
            [pending[k] for k in sorted(pending)] != [p for p in body["pending_requests"] if p["owner"] == "preservation"]):
        raise ValueError("Preservation request admission changed between windows")
    return dict(sources_unverified=sorted(set(unavailable)), verified=len(proposals) if not unavailable else None, retired=removed)


def checked_preservation_consumer(action, requests):
    audit = action.get("audit")
    if audit is None:
        return None
    arb = audit["arbitration"]
    review = (arb["comparison"] or {}).get("preservation")
    frozen = audit["window_preservation"]
    feedback = audit["window_preservation_feedback"]
    candidates = [r for k, r in sorted(requests.items()) if r["owner"] == "preservation"
                  and r["context"] == audit.get("preservation_context")]
    if candidates != arb["preservation_requests"]:
        raise ValueError("A preparation changed the pending requests at its public prefix")
    if candidates and not arb["ranking_verified"]:
        raise ValueError("An active preservation question lost its frozen policy comparison")
    if review is None:
        if frozen is not None or feedback is not None or audit.get("preservation_comparison") is not None:
            raise ValueError("A preservation outcome has no original comparison")
        return None
    choice = arb["choice"]
    request = requests.get(review["id"])
    if (not arb["ranking_verified"] or request is None or request not in candidates
            or frozen != dict(request=request, review=review, question=choice["question"])):
        raise ValueError("A later policy did not consume the original preservation question")
    item, = [r for r in audit["controls"] if r["receipt"]["question"] == choice["question"]]
    q = item["receipt"]
    menu = successor_menu(action)
    missing = None if menu is None else [i for i, r in enumerate(request["requirements"], 1) if r["action"]["id"] not in menu]
    status = ("unread" if q["scope_conflict"] or q["status"] == "unread" or missing is None else
              "original_refuted" if q["status"] == "refuted" else
              "preparation_pending" if q["result"].get("preparation") != "proven" else
              "lost_availability" if missing else "preserved")
    expected = dict(id=review["id"], window=review["window"], question=choice["question"], status=status,
                    missing=missing, predicted=review["predicted"], changed=review["baseline"] != review["winner"],
                    source_outside=q["source_outside"])
    if expected != feedback:
        raise ValueError("A preservation question changed its original joint outcome")
    external = {p["question"] for p in audit["verified_grants"]}
    verified = item["verified"] and all(r["question"] in external for r in request["requirements"])
    result = dict(owner="preservation", event=action["event"], step=action["step"], verified=verified, **feedback)
    if audit.get("operator_judgment") is not None:
        def forecast(key):
            row, = [r for r in review["readings"] if r["action"] == review[key]]
            return dict(action=row["action"], states=row["states"], missing=row["missing"])
        pair = dict(version=1, baseline=forecast("baseline"), selected=forecast("winner"),
                    feedback=feedback, unissued_outcome=None)
        if canonical(pair) != canonical(audit.get("preservation_comparison")):
            raise ValueError("Changed original or revised preservation prediction")
        result["comparison"] = pair
    return result


def checked_window_consumer(action, requests, *, require_feedback=False):
    checked = action.get("audit") or {}
    consumer = checked.get("window_construction_feedback")
    if consumer is None:
        if require_feedback and checked.get("window_construction_request") is not None:
            raise ValueError("Settled construction request lost its feedback")
        return None
    frozen = checked["window_construction_request"]
    offer = requests.get(consumer["id"])
    if (offer is None or offer != frozen or offer["owner"] != "construction"
            or any(consumer[k] != offer[k] for k in ("id", "window", "question", "catalog"))):
        raise ValueError("Construction used a diagnosis absent from the frozen request")
    status = consumer["status"]
    if status in {"construction_slice_reordered","ordinary_slice_already_due","stale_construction_scope"}:
        candidates = consumer["candidates"]
        if not candidates or len(set(candidates))!=len(candidates) or consumer["original"]!=candidates[0]:
            raise ValueError("Construction changed the normal queue used for the comparison")
        if require_feedback and (type(consumer.get("constructed_in_intervention")) is not int
                                 or consumer["constructed_in_intervention"] < 0
                                 or status == "stale_construction_scope" and consumer["selected"] != candidates[0]):
            raise ValueError("Invalid construction slice accounting")
        if status!="stale_construction_scope" and (consumer["selected"]!=offer["question"]
                or consumer["selected"] not in candidates or (consumer["original"]!=consumer["selected"]) !=
                (status=="construction_slice_reordered")):
            raise ValueError("Construction misstated its change in normal scheduling")
    elif require_feedback and (status not in {"public_scope_changed", "no_construction_work"}
                               or {"candidates", "original", "selected", "program", "constructed_in_intervention"}
                               .intersection(consumer)):
        raise ValueError("Unsupported or contradictory construction feedback")
    return dict(event=action["event"], step=action["step"], **consumer)


def sealed_window_readings(public, action, proof_ref):
    """Read closed work beyond the independently audited dispatch prefix."""
    from scripts.v14_public_validation import checked_window_request_feedback

    proof = json.loads(public_blob(public, proof_ref))
    raw = read_public_file(public, Path("checks") / (action["command"] + ".json"))[0]
    check = json.loads(raw)
    if (proof["event"] != action["event"] or check["event_ref"] != action["event"]
            or proof["check"] != sha256(raw).hexdigest() or proof["stage"] != "event_fit"
            or proof["necessary_complete"] is not True):
        raise ValueError("Window feedback lost its original adjudicated check")
    checked_window_request_feedback(check, proof)
    for owner in ("construction", "history", "preservation"):
        answer = check.get(f"window_{owner}_feedback")
        if answer is not None:
            result = dict(owner=owner, id=answer["id"], status=answer["status"], window=answer["window"],
                          event=action["event"], step=action["step"], verified=False, source="sealed_check")
            if owner == "preservation" and "preservation_comparison" in check:
                result["comparison"] = check["preservation_comparison"]
            elif owner in check.get("window_comparisons", {}):
                result["comparison"] = check["window_comparisons"][owner]
            yield result


def check_window_comparison(request, action, read):
    """Match feedback to the exact attempt already admitted in an earlier window."""
    observed = read["comparison"]
    owner = request["owner"]
    groups = request["source"] if owner == "history" else [request["source"]]
    witnesses = {ref for group in groups for ref in group["events"]}
    # A retry also depends on its predecessor, trigger, and every
    # intervening attempt. checked_construction_attempts binds that chain at
    # publication. Residual ranking still uses only the discovery events.
    if "continuation" in request:
        retry = request["continuation"]
        support = retry["support"]
        if (owner != "construction" or not witnesses or not witnesses.issubset(support)
                or not retry["trigger"] or not set(retry["trigger"]).issubset(support)
                or retry["event"] not in support or retry["event"] in retry["trigger"]
                or support != sorted(set(support))
                or request["id"] != digest(["construction-attempt", retry["root"], support])):
            raise ValueError("Window decision lost its prior attempt")
        refs = support
    else:
        refs = sorted(witnesses)
    if (not refs or refs != observed["sources"] or action["event"] in refs
            or observed["event"] != action["event"] or observed["before"] != action["before"]
            or observed["status"] != read["status"]
            or any(observed[k] != request[k] for k in ("owner", "id", "window"))
            or observed["before_outside"] is not (action["before"] not in refs)):
        raise ValueError("Window decision used evidence from another request")


def checked_diagnosis_consumptions(body, requests, unpublished, order, cutoff):
    """Reproduce settled_diagnosis_requests at this particular publication.

    The manifest chain is numbered newest first. A timeout and its recovery
    can share the same event and sequence while seeing different verdicts.
    """
    due = {key: row for key, (manifest, row) in unpublished.items() if order[manifest] >= cutoff}
    for key, row in due.items():
        offer = requests.get(key)
        if offer is None or any(offer[k] != row[k] for k in ("id", "owner", "window")):
            raise ValueError("Adjudication changed the previously published diagnosis request")
    # The first schema 1 publications predate the consumption list.
    if body["schema_version"] >= 2 or "previous_consumptions" in body:
        if not isinstance(body.get("previous_consumptions"), list):
            raise ValueError("Window diagnosis omitted its original consumption list")
        reported = [r for r in body["previous_consumptions"] if r["owner"] != "computation"]
        if len(reported) != len(due) or {r["id"]: r for r in reported} != due:
            raise ValueError("Window consumption differs from its original adjudication or publication cutoff")
    for key in due:
        del requests[key]
        del unpublished[key]
    return due


def checked_computation_consumptions(body, requests):
    results = []
    physical = body["pressure"]["computation"]
    for result in body.get("previous_consumptions", ()):
        if result["owner"]!="computation":
            continue
        offer = requests.pop(result["id"], None)
        if offer is None or offer["owner"]!="computation" or result["window"]!=offer["window"]:
            raise ValueError("An exact join used a diagnosis absent from its earlier committed window")
        status = result["status"]
        if status!="physical_process_restarted":
            fields = ("scope","dependency","certificate","generation","next_paired_use","paired_trials","issued_after")
            if any(result[k]!=offer[k] for k in fields):
                raise ValueError("An exact join changed its committed diagnosis scope or certificate")
            generation, ordinal = result["request"].rsplit("/",1)
            ordinal = int(ordinal)
            if (generation!=offer["generation"] or ordinal<=offer["issued_after"] or
                    physical and generation==physical["generation"] and ordinal>physical["requests"]):
                raise ValueError("The reviewed exact join is outside the committed physical interval")
            next_use = result["observed_use"]
            if (status not in {"superseded","execution_failed","one_certified_route"} or
                    status!="superseded" and next_use!=offer["next_paired_use"] or next_use<2 or next_use & (next_use-1)):
                raise ValueError("An exact join did not reach its ordinary paired-recheck opportunity")
        elif physical is not None and physical["generation"]==offer["generation"]:
            raise ValueError("An exact join wrongly retired a same-process diagnosis as restarted")
        results.append(result)
    return results


def history_review_event(public, ref):
    event=json.loads(read_public_file(public,Path("events") / (ref+".json"))[0])
    check_event_names(event)
    if event["event_id"]!=ref or event["completion"]!="confirmed":
        raise ValueError("History diagnosis read something other than its confirmed event")
    return event


def history_review_receipt(public, event):
    raw=json.loads(public_blob(public,event["response_blob"]))
    context=response_context(raw)
    return context,canonical([context,[frame_identity(f) for f in raw["frame"][:-1]]]),raw


def prior_history_action(public, before, context, action):
    while before["before_ref"] is not None:
        prior=history_review_event(public,before["before_ref"])
        if before["action"]==action and history_review_receipt(public,prior)[0]==context:
            return True
        before=prior
    return False


def history_diagnosis_scope(offer):
    return digest(["history-priority-review",offer["context"],offer["receipt"],offer["action_id"]])


def history_diagnosis_traces(offer):
    return {digest(source["actions"]) for source in offer["source"]}


def check_history_sources(public, offer, body):
    scope=history_diagnosis_scope(offer)
    version=offer.get("version",1)
    if version==1:
        identity=scope
    elif version==2:
        identity=digest([scope,sorted(history_diagnosis_traces(offer))])
    else:
        raise ValueError("Unknown history diagnosis request version")
    if offer["id"]!=identity:
        raise ValueError("History diagnosis changed its original context, phase receipt or action traces")
    window={r["event"]:r for r in body["interventions"]}
    seen, traces = set(), set()
    for source in offer["source"]:
        first,last=source["events"]
        if first==last or first in seen or last in seen or last not in window:
            raise ValueError("History diagnosis reused or moved its completed original evidence")
        a,b=(history_review_event(public,r) for r in (first,last))
        before=history_review_event(public,a["before_ref"])
        row=window[last]
        completion=row.get("history") or {}
        channel=source["ticket"]
        if (row["verdict"]!="L" or completion.get("model_ref") is not None
                or not any(p["ticket"]==channel and p["status"]=="completed" for p in completion.get("protocols",()))
                or not any(t["ticket"]==channel and t["status"]=="matched" and t["events"]==[first,last]
                           for t in completion.get("future_tests",()))):
            raise ValueError("History diagnosis has no completed matching prospective test")
        decision=json.loads(read_public_file(public,Path("decisions") / (b["command_ref"]+".json"))[0])
        match=decision["public_relation_task"]["obligation"]["history"]
        context, receipt, raw=history_review_receipt(public,b)
        trace=[action_key(e["action"]) for e in (a,b)]
        if (b["before_ref"]!=first or trace!=source["actions"] or any(t[0]!=offer["action_id"] for t in trace)
                or match["ticket"]!=channel or match["window"]!=2 or not match["probe"] or match.get("controlled_requirement")
                or history_review_receipt(public,before)[0]!=context
                or history_review_receipt(public,a)[:2]!=(context,receipt)
                or (context,receipt)!=(offer["context"],offer["receipt"])
                or all(f==raw["frame"][-1] for f in raw["frame"][:-1])):
            raise ValueError("History diagnosis changed a frozen protocol or its observed public behavior")
        seen.update((first,last))
        traces.add(tuple(map(tuple,trace)))
    if len(traces)<2 or len(traces)!=len(offer["source"]):
        raise ValueError("History diagnosis repeated an already matched action trace")


def checked_history_admissions(body, requests, consumed, covered):
    reported={r["id"]:r for r in body["pending_requests"] if r["owner"]=="history"}
    if body.get("history_admission_version")==2:
        expected={key:r for key,r in requests.items() if r["owner"]=="history"}
        active={history_diagnosis_scope(r) for r in expected.values()}
        for offer in body["proposals"]:
            if offer["owner"]!="history":
                continue
            if offer.get("version")!=2:
                raise ValueError("A new history diagnosis omitted its evidence identity")
            scope=history_diagnosis_scope(offer)
            if (body["frozen"] or offer["id"] in consumed or scope in active or
                    history_diagnosis_traces(offer) <= covered.get(scope,set())):
                continue
            expected[offer["id"]]=offer
            active.add(scope)
        if reported!=expected:
            raise ValueError("History diagnosis missed a new trace or reissued an already covered scope")
    for request in reported.values():
        covered.setdefault(history_diagnosis_scope(request),set()).update(history_diagnosis_traces(request))


def checked_window_history_consumer(public, action, requests):
    checked=action.get("audit") or {}
    feedback=checked.get("window_history_feedback")
    review=checked.get("window_history_review")
    if review is None and feedback is None:
        return None
    if review is None or feedback is None:
        raise ValueError("History diagnosis lost its frozen decision or its confirmed feedback")
    request=requests.get(feedback["id"])
    if (request is None or request!=review["request"] or request["window"]!=feedback["window"]
            or not checked["arbitration"]["ranking_verified"]):
        raise ValueError("An ordinary history decision used no verified earlier diagnostic request")
    event=history_review_event(public,action["event"])
    context,receipt,_=history_review_receipt(public,event)
    status="same_public_response" if receipt==request["receipt"] else "different_public_response"
    if (event["action"]!=review["selected"]["action"] or
            (context,receipt,status)!=(feedback["context"],feedback["receipt"],feedback["status"])):
        raise ValueError("History diagnosis changed the alternative action's actual public result")
    before=history_review_event(public,event["before_ref"])
    if history_review_receipt(public,before)[:2]!=(request["context"],request["receipt"]):
        raise ValueError("History diagnosis used its review in a different public before scope")
    if prior_history_action(public,before,request["context"],event["action"]):
        raise ValueError("History diagnosis treated a previously confirmed command as unvisited")
    return dict(owner="history",event=action["event"],step=action["step"],**feedback)


def checked_window_history_wait(public, action, requests):
    checked=action.get("audit") or {}
    waiting=checked.get("window_history_wait")
    if waiting is None:
        return None
    request=requests.get(waiting["id"])
    if (request is None or request["owner"]!="history" or request["window"]!=waiting["window"]
            or request["action_id"]!=waiting["action_id"] or not checked["arbitration"]["ranking_verified"]):
        raise ValueError("A waiting history decision lost its original diagnostic request")
    event=history_review_event(public,action["event"])
    before=history_review_event(public,event["before_ref"])
    if history_review_receipt(public,before)[:2]!=(request["context"],request["receipt"]):
        raise ValueError("History diagnosis waited in a different public before scope")
    if waiting["reason"]=="previously_confirmed" and not prior_history_action(
            public,before,request["context"],waiting["candidate"]):
        raise ValueError("A waiting history decision claimed an unobserved previous command")
    winner=checked["arbitration"]["choice"]
    return dict(waiting,event=action["event"],step=action["step"],winner=winner["action"],
                question=winner["question"],next_opportunity=dict(context=request["context"],
                    receipt=request["receipt"],reason="matching_untried_intervention"))


def window_residual_comparison(rows, actions, adjudicated, *, indexed_contract):
    """Enumerate due opportunities before looking at any diagnosis row."""
    expected, indexed, comparable = set(), set(), set()
    pending = []
    for action in actions:
        event = action["event"]
        checked = action.get("audit")
        raw = action["receipt"]["public"].get("indexed_residuals", {})
        if event not in adjudicated:
            pending.append(dict(event=event, reason="awaiting_adjudication", indexed_ids=raw.get("ids", [])))
            continue
        if indexed_contract and raw.get("status") == "readable":
            indexed.update((event, key) for key in raw["ids"])
            comparable.add((event, "indexed"))
        elif indexed_contract:
            pending.append(dict(event=event, reason=raw.get("status", "raw_phase_unavailable")))
        if checked is not None and "residuals" in checked:
            # The final residual also depends on the frozen model and coverage.
            # A verified check can be compared to its later window projection.
            expected.update((event, q["id"]) for q in checked["residuals"]
                            if not indexed_contract or q["window"] == "final")
            comparable.add((event, "final"))
            if not indexed_contract:
                comparable.add((event, "indexed"))
        else:
            pending.append(dict(event=event, reason="model_check_unavailable"))
    expected.update(indexed)
    counts = Counter((event, q["id"]) for event, row in rows.items() for q in row.get("residuals") or ())
    reported = set(counts)
    extras = {(event, q["id"]) for event, row in rows.items() for q in row.get("residuals") or ()
              if (event, q["window"]) in comparable and (event, q["id"]) not in expected}
    duplicates = {key for key, count in counts.items() if count > 1}
    return dict(eligible_residuals=len(expected), detected_residuals=len(expected & reported),
                independently_read_indexed_residuals=len(indexed), missed_residuals=sorted(expected - reported),
                false_residual_reports=sorted(extras), duplicate_residual_reports=sorted(duplicates),
                unresolved_residuals=pending)


def phase_observation_mismatches(rows, actions):
    mismatches = []
    for action in actions:
        raw = action["receipt"]["public"]
        expected = {k: raw[k] for k in ("before", "after", "phases")}
        actual = rows.get(action["event"], {}).get("public_observation")
        if actual != expected:
            mismatches.append(action["event"])
    return mismatches


def construction_projection_comparison(rows, actions, adjudicated):
    missed, extras, lineage = set(), set(), []
    for action in actions:
        event = action["event"]
        if event not in adjudicated:
            continue
        audit = action.get("audit") or {}
        coverage = audit.get("construction_use_coverage") or {}
        fields = coverage.get("fields", ("problem", "query", "definition"))
        if coverage.get("status") == "missing_frozen_lineage":
            lineage.append(event)
        eligible = {tuple(row[key] for key in fields) for row in coverage.get("expected", ())}
        already_checked = {tuple(row[key] for key in fields) for row in audit.get("construction_uses", ())}
        reported = {tuple(row[key] for key in fields)
                    for row in rows.get(event, {}).get("construction_uses") or ()}
        missed.update((event, *key) for key in (eligible | already_checked) - reported)
        missed.update((event, *key) for key in coverage.get("missing", ()))
        extras.update((event, *key) for key in coverage.get("unexpected", ()))
        if coverage.get("status") == "compared":
            awaiting = {tuple(row[key] for key in fields) for row in coverage["pending"]
                        if row["state"] != "available_without_frozen_read"}
            extras.update((event, *key) for key in reported - eligible - awaiting)
    return dict(missing_construction_uses=sorted(missed), false_construction_uses=sorted(extras),
                missing_construction_lineage=lineage)


def checked_witness_reuse(event, reuse):
    """Reconstruct the exact join and both content addresses at the ingestion site."""
    if reuse is None:
        return None
    prior, current = reuse["prior"], reuse["current"]
    shared, output, distinct, row = current["detail"]
    before, after = reuse["prior_layout"], reuse["current_layout"]
    operands = reuse["operands"]
    left, right = operands["left"], operands["right"]
    parents = sorted({operands["lref"], operands["rref"]})
    expected = dict(kind="and", scope=current["scope"], parents=parents, event_reads=[],
                    detail=[shared, output, distinct, left + right])
    address = "witness-" + canonical(expected)
    if (type(reuse["version"]) is not int or reuse["version"] != 1 or reuse["event"] != event
            or type(reuse["cutoff"]) is not int or reuse["cutoff"] < 1
            or not shared or len(shared) != len(before) or len(shared) != len(after)
            or before == after or not set(before + after) <= {"tuple", "array"}
            or any(not re.fullmatch(r"witness-[a-f0-9]{64}", ref) for ref in parents)
            or len(current["scope"]) != 5 or row != left + right
            or any(type(i) is not int or not 0 <= i < len(row) for i in output)
            or any(type(a) is not int or type(b) is not int or not 0 <= a < len(left)
                   or not 0 <= b < len(right) or left[a] != right[b] for a, b in shared)
            or any(type(a) is not int or type(b) is not int or not 0 <= a < len(row)
                   or not 0 <= b < len(row) or row[a] == row[b] for a, b in distinct)
            or reuse["id"] != address or canonical(prior) != canonical(expected)
            or canonical(current) != canonical(expected)):
        raise ValueError("Ingestion did not reread the same canonical join witness across layouts")
    return dict(id=address, prior_layout=before, current_layout=after, scope=current["scope"],
                cutoff=reuse["cutoff"], evidence=canonical(reuse))


def audit_ingestion_failure(public, notice, *, build=None):
    """Bind a known ingestion failure to its original terminal window."""
    from scripts.check_v13_process import check_dispatch_seal, check_receipt_command

    window = notice["id"]

    def pending(reason):
        return dict(status="pending", window=window, reason=reason)

    if notice.get("kind") != "terminal" or notice.get("status") != "FAILED":
        return pending("no_failed_terminal_notice")
    event_ref = notice.get("last_event")
    dispatch = notice.get("cognitive_manifest")
    if not event_ref or event_ref != notice.get("terminal_event") or not dispatch:
        return pending("unbound_confirmation_or_dispatch")
    if not re.fullmatch(r"e-[a-f0-9]{16}-c[0-9]{9,}", event_ref):
        raise ValueError("Invalid ingestion failure event identity")
    journal = Path("learning/cognitive-journal")
    failure_path = journal / (event_ref + "-ingestion-failure.json")
    try:
        raw, _ = read_public_file(public, failure_path)
        failure = json.loads(raw)
        if failure.get("error") != "Relation witness digest collision":
            return pending("unclassified_ingestion_error")
        supervision = json.loads(read_public_file(public, "supervision.json")[0])
        original_build = supervision.get("implementation_commit")
        if not isinstance(original_build, str) or not re.fullmatch(r"[a-f0-9]{40}", original_build):
            return pending("missing_original_build")
        if (supervision["state"] != "FAILED" or (build is not None and build != original_build)
                or notice["reported_by"] != "native_supervisor"):
            raise ValueError("Ingestion failure does not match the original supervisor")
        event = history_review_event(public, event_ref)
        if not event["action"]["id"] or not event["before_ref"] or event.get("dispatch") is None:
            return pending("missing_ordinary_dispatch_seal")
        before = history_review_event(public, event["before_ref"])
        before_ticket_path = journal / (before["event_id"] + "-dispatch.json")
        ticket = json.loads(read_public_file(public, before_ticket_path)[0])
        checkpoint = json.loads(public_blob(public, dispatch))
        progress = checkpoint["cognitive_progress"]
        start, end = notice["start_step"], notice["end_step"]
        game = event["version_refs"]["game"]
        if (checkpoint["changes"]["phase"] != "dispatch" or ticket["manifest"] != dispatch
                or (checkpoint["event"], checkpoint["sequence"], checkpoint["response"])
                != (before["event_id"], before["sequence"], before["response_blob"])
                or checkpoint["build"]["build"] != supervision["learning_build"]
                or checkpoint["build"]["config"] != supervision["config_sha256"]
                or before["sequence"] >= event["sequence"]
                or progress["confirmed"] != before["event_id"] or notice["cognitive_confirmed"] != before["event_id"]
                or notice["transport_confirmed"] != event_ref or notice["awaiting_ingestion"] != [event_ref]
                or progress["counts"]["N"] != notice["cognition_absorbed_step"]
                or type(start) is not int or type(end) is not int or end != progress["counts"]["N"] + 1
                or start != ((end - 1) // WINDOW_SIZE) * WINDOW_SIZE + 1 or notice["game"] != game):
            raise ValueError("Ingestion failure changed its frozen dispatch or window cutoff")
        cursor = event
        for _ in range(end - start):
            while True:
                if cursor["before_ref"] is None:
                    raise ValueError("Ingestion failure changed its confirmed window prefix")
                previous = history_review_event(public, cursor["before_ref"])
                if previous["sequence"] >= cursor["sequence"] or previous["version_refs"]["game"] != game:
                    raise ValueError("Ingestion failure changed its confirmed window prefix")
                cursor = previous
                if cursor["action"]["id"]:
                    break
        if notice["first_event"] != cursor["event_id"] or window != window_identity(game, cursor["event_id"], event_ref):
            raise ValueError("Ingestion failure changed its original window identity")
        receipts = []
        for original in (before, event):
            command = json.loads(read_public_file(public, Path("commands") / (original["command_ref"] + ".json"))[0])
            check_receipt_command(command, original, game)
            receipts.append(confirmed_public_response(public, original, command))
        prior, response = receipts
        if event["action"]["id"] not in prior["available_actions"] or response["state"] != notice["public_state"]:
            raise ValueError("Ingestion failure changed its legal command or original receipt")
        check_dispatch_seal(public, event, command, (before, prior))
        decision = event["dispatch"]["decision_sha256"]
        if any(failure.get(k) != v for k, v in dict(event=event_ref, before=before["event_id"],
                response=event["response_blob"], dispatch=dispatch, decision=decision, owner="ingestion").items()):
            raise ValueError("Ingestion failure does not identify the original frozen intervention")
    except (FileNotFoundError, KeyError):
        return pending("missing_original_evidence")

    record = sha256(raw).hexdigest()
    occurrence = dict(contract="confirmed_ingestion_witness_identity", function="relation_witness!", semantic_version=1,
        build=original_build, public=str(public.resolve()), window=window, record=record, event=event_ref,
        step=end, command=event["command_ref"], action=event["action"], before=before["event_id"],
        response_sha256=event["response_blob"], before_response_sha256=before["response_blob"],
        cutoff=dict(manifest=dispatch, event=before["event_id"],
            sequence=before["sequence"], confirmed_ordinary=end - 1),
        original=dict(failure=str(failure_path), dispatch_ticket=str(before_ticket_path), decision_sha256=decision,
                      prediction_sha256=event["dispatch"]["prediction_sha256"]),
        observed=failure["error"], expected="同一作用域中规范内容相同的见证可供已确认干预继续吸收",
        reproduction=dict(command=["python", "scripts/run.py", "public-run", "--recover-learning",
                                   "--config", "<原版配置>", "--public-dir", "<独立副本>"],
                          build=original_build, receipt=event_ref, dispatch=dispatch, new_dispatches=0),
        adjacent_check="同摘要而规范内容不同的见证仍须拒绝",
        next_opportunity="修复提交的新原版实际进入同一见证重用分支，并独立确认该回执已吸收和裁决")
    return dict(status="verified", window=window, occurrence=occurrence,
                notice=dict(id=window, public=occurrence["public"], stage="ingestion_failure",
                            record=record, end_step=end, event=event_ref))


def audit_recorded_ingestion_failure(public, window):
    if not re.fullmatch(r"[a-f0-9]{64}", window):
        raise ValueError("Invalid ingestion failure window identity")
    path = Path("learning/self-diagnosis") / window / "terminal-failed.json"
    try:
        notice = json.loads(read_public_file(public, path)[0])
    except FileNotFoundError:
        return dict(status="pending", window=window, reason="missing_terminal_notice")
    if notice.get("id") != window:
        raise ValueError("Ingestion failure notice belongs to another window")
    return audit_ingestion_failure(public, notice)


def native_window_feedback(public, notice, ledger, *, build, consumer):
    """Audit the latest committed window without walking through the run again."""
    from tddesc_tools.codex_feedback import publish_ingestion_failure, window_findings
    from tddesc_tools.window_observer import notice_projection
    from scripts.v14_public_windows import original_run_status

    supervision = original_run_status(public)
    if "implementation_status" in supervision and build != (
            supervision.get("implementation_commit") or supervision["solver_source_sha256"]):
        raise ValueError("Native feedback changed the launch identity")
    ref = notice.get("record")
    window = notice_projection(public, notice)
    if notice["kind"] == "terminal" and notice["status"] == "FAILED":
        sequence = ledger.publish(window, (), consumer=consumer)
        publish_ingestion_failure(ledger, audit_ingestion_failure(public, notice, build=build), consumer=consumer)
        return sequence
    if ref is None or ledger.has_notice(window):
        return ledger.publish(window, (), consumer=consumer)
    from scripts.check_v13_process import check_dispatch_seal, check_receipt_command
    from scripts.v14_public_validation import construction_proofs_by_dispatch, construction_use_coverage

    body = json.loads(public_blob(public, ref))
    manifest = notice.get("observation_manifest")
    if manifest is None or body["schema_version"] < 2:
        return ledger.publish(window, (), consumer=consumer)
    head = json.loads(public_blob(public, manifest))
    progress = head["cognitive_progress"]
    if (head["self_diagnosis"]["record"] != ref or body["id"] != notice["id"]
            or body["end_step"] != notice["end_step"]
            or body["cognition"] != {k: progress[k] for k in ("confirmed", "completed", "counts", "open")}):
        raise ValueError("Codex feedback read an unmatched cognitive window")
    expected = []
    read = {}
    session = json.loads(read_public_file(public, Path("learning/session.json"))[0])
    if body["schema_version"] != session["self_diagnosis_version"]:
        raise ValueError("Native diagnosis changed its session version")
    fresh_lineage = session.get("construction_use_audit_version") == 1 and not session["frozen"]
    proof_at_dispatch = construction_proofs_by_dispatch(public)

    def receipt(event_id):
        if event_id not in read:
            event = history_review_event(public, event_id)
            command = json.loads(read_public_file(public, Path("commands") / (event["command_ref"] + ".json"))[0])
            check_receipt_command(command, event, body["game"], allow_sent=True)
            read[event_id] = event, command, confirmed_public_response(public, event, command)
        return read[event_id]

    cursor = body["last_event"]
    for step in range(body["end_step"], body["start_step"] - 1, -1) if body["start_step"] else ():
        event, command, response = receipt(cursor)
        while event["action"]["id"] == 0:
            event, command, response = receipt(event["before_ref"])
        cursor = event["before_ref"]
        before, _, prior = receipt(cursor)
        check_dispatch_seal(public, event, command, (before, prior))
        public_observation = window_public_observation(event, response, prior, include_residuals=True)
        checked = None
        if fresh_lineage and event["event_id"] not in progress["open"]:
            filename = event["command_ref"] + ".json"
            decision = json.loads(read_public_file(public, Path("decisions") / filename)[0])
            lineage = decision.get("construction_use_lineage")
            if lineage is not None or any(key in decision for key in ("effect_declarations", "effect_declarations_storage")):
                prediction = json.loads(read_public_file(public, Path("predictions") / filename)[0])
                check = json.loads(read_public_file(public, Path("checks") / filename)[0])
                coverage = construction_use_coverage(expand_public_decision(public, decision), check, prediction,
                                                     event, {}, proof_at_dispatch(event))
                checked = dict(construction_use_coverage=coverage)
                if lineage is None:
                    coverage["status"] = "missing_frozen_lineage"
        expected.append(dict(event=event["event_id"], command=event["command_ref"], before=cursor,
                             step=step, response=event["response_blob"], receipt=dict(public=public_observation),
                             audit=checked))
    expected.reverse()
    if expected and expected[0]["event"] != body["first_event"]:
        raise ValueError("Codex feedback window escaped the original public prefix")
    rows = {row["event"]: row for row in body["interventions"]}
    adjudicated = {action["event"] for action in expected if action["event"] not in progress["open"]}
    revision = window_residual_comparison(rows, expected, adjudicated, indexed_contract=not body["frozen"])
    revision.update(construction_projection_comparison(rows, expected, adjudicated))
    revision.update(record=ref, publication=dict(manifest=manifest, event=head["event"], sequence=head["sequence"]),
                    missing_interventions=[a["event"] for a in expected if a["event"] not in rows],
                    phase_observation_mismatches=phase_observation_mismatches(rows, expected))
    command = join(["python", "-m", "scripts.v14_public_validation", "windows", "--public", str(public)])
    findings = window_findings(dict(window, actions=expected), revision, public=public, build=build,
                               semantic_version=body["schema_version"], reproduction=command)
    return ledger.publish(window, findings, consumer=consumer)


def checked_observation_window(row, checked):
    if (("scoped_settlement" in row) != ("scoped_settlement" in checked)
            or canonical(row.get("scoped_settlement")) != canonical(checked.get("scoped_settlement"))):
        raise ValueError("Window changed the original per-use settlement")
    if "unclaimed" not in checked:
        if "observations" in row:
            raise ValueError("Unexpected first observation review")
        return
    result = checked["unclaimed"]
    missed = result["missed"]
    expected = dict(open=[dict(scope=r["scope"], cause=r["cause"]) for r in missed["rows"]],
                    unknown=missed["unknown"], reused=len(missed["reused"]),
                    read=[{k: r[k] for k in ("scope", "mode", "status", "outside")} for r in result["answers"]])
    transfers = [dict(scope=r["scope"], result=r["role_rebinding"]) for r in result["answers"]
                 if "role_rebinding" in r]
    if transfers:
        expected["transfers"] = transfers
    if canonical(row.get("observations")) != canonical(expected):
        raise ValueError("Window changed first observation opportunities or subsequent outcomes")


def checked_effect_query_table(row, checked, *, action=None, reference_version=0):
    expected = checked["effect_query_checks"]
    if not isinstance(expected, list):
        raise ValueError("Missing checked effect answers")
    if reference_version == 1:
        digest = action["receipt"].get("check_sha256")
        expected_ref = dict(version=1, check=digest, field="effect_query_checks", count=len(expected))
        if (not digest or row.get("check") != digest or row.get("event") != action["event"]
                or row.get("command") != action["command"] or "effect_queries" in row
                or canonical(row.get("effect_query_ref")) != canonical(expected_ref)):
            raise ValueError("Window effect reference does not match the adjudicated receipt")
    elif reference_version != 0 or "effect_query_ref" in row or canonical(row.get("effect_queries")) != canonical(expected):
        raise ValueError("Window changed the original effect queries or their answers")
    return expected


class ConstructionSources:
    """Re-open already checked facts before admitting a request or crediting a slice."""

    def __init__(self):
        self.live = defaultdict(dict)
        self.withdrawn = set()

    def observe(self, event, settlement):
        if not settlement:
            return
        cut = settlement.get("withdraw") or ()
        self.withdrawn.update([cut] if isinstance(cut, str) else cut)
        for fact in settlement["facts"]:
            if fact["event"] != event:
                raise ValueError("Another event supplied construction evidence")
            key = fact["id"]
            if key in self.withdrawn or fact.get("resolves") in self.withdrawn:
                self.withdrawn.add(key)
                continue
            if self.live[fact["scope"]].setdefault(key, fact) != fact:
                raise ValueError("Changed scoped construction fact")

    def verify(self, request):
        from scripts.v21_scoped_claims import adjudicate

        source = request["source"]
        if source["kind"] != "scoped_use_revision":
            return
        facts = [r for r in self.live.get(source["id"], {}).values()
                 if r["id"] not in self.withdrawn and r.get("resolves") not in self.withdrawn]
        revision = adjudicate(facts)["revision"]
        if (not revision or revision != source["revision"] or revision["question"] != request["question"]
                or not set(source["events"]).issubset(
                    fact["event"] for fact in facts if fact["sequence"] >= revision["since"])):
            raise ValueError("Construction borrowed a withdrawn, resolved or different revision")


def check_construction_source(row, verify_sources):
    """A carried retry keeps the cause, not just a question and event count."""
    source = row["source"]
    if not verify_sources:
        if "version" in source:
            raise ValueError("Unexpected construction evidence protocol")
        return
    events = source["events"]
    if (type(source.get("version")) is not int or source["version"] != 3 or not events
            or type(source.get("segment")) is not int or source["segment"] < 0
            or events != sorted(events) or not all(isinstance(e, str) and e for e in events)):
        raise ValueError("Missing construction source version or events")
    kind = source["kind"]
    if kind == "scoped_use_revision":
        revision = source.get("revision") or {}
        valid = (bool(source.get("id")) and revision.get("scope") == source["id"]
                 and revision.get("question") == row["question"] and len(events) == len(set(events))
                 and type(revision.get("since")) is int and revision["since"] >= 0
                 and all(revision.get(k) for k in ("purpose", "reader", "cause", "wake")))
    elif kind == "repeated_unexplained_read":
        links = source.get("links") or []
        valid = (len(set(events)) == len(events) == len(links) == len(set(links)) >= 2
                 and all(isinstance(k, str) and k for k in links))
    elif kind == "retained_input_conflict":
        valid = (source.get("id") and source.get("language")
                 and source.get("status") in ("needs_before_attribute", "blocked_read"))
    else:
        valid = False
    if not valid:
        raise ValueError("Lost construction revision or member proof")


def supersedes_construction(candidate, current, verify_sources):
    if any(current[k] != candidate[k] for k in ("catalog", "scope")):
        return True
    if not verify_sources:
        return False
    old, fresh = current["source"], candidate["source"]
    if not set(old["events"]) <= set(fresh["events"]):
        return True
    if fresh["kind"] == "repeated_unexplained_read":
        before = set(zip(old["events"], old["links"]))
        return not before.issubset(zip(fresh["events"], fresh["links"]))
    return any(fresh.get(k) != old.get(k) for k in ("revision", "language", "status"))


def construction_observations(body):
    """Discard priorities before the last physical reset, including inside a window."""
    segment = body["source_sequence"] - body["end_step"]
    rows = [r for step, r in enumerate(body["interventions"], body["start_step"])
            if r["sequence"] - step == segment]
    return segment, rows if body["phase"] == "settled" else []


def checked_construction_attempts(body, original, due, retired, previous, bases, *, verify_sources=False):
    """Recover blocked questions from their prior publication and sealed replies."""
    def problem(row):
        source = row["source"]
        return digest([row["question"], source["kind"], source.get("id")])

    waiting, inherited, superseded = previous.copy(), {}, []
    for request in original.values():
        if request["owner"] == "construction":
            check_construction_source(request, verify_sources)
    for stopped in previous.values():
        check_construction_source(stopped["request"], verify_sources)
    expected = {k: r for k, r in original.items() if k not in due and r["owner"] == "construction"}
    live = {problem(r) for r in expected.values()}
    if len(expected) != len(live):
        raise ValueError("Multiple attempts for one live construction")
    outcomes = {"public_scope_changed", "no_construction_work", "stale_construction_scope"}
    if verify_sources:
        outcomes.update(("ordinary_slice_already_due", "construction_slice_reordered"))
    for key, receipt in due.items():
        if receipt["owner"] != "construction" or receipt["status"] not in outcomes:
            continue
        request = original[key]
        q = problem(request)
        if q in waiting or key not in bases or receipt["window"] != request["window"]:
            raise ValueError("Detached blocked construction")
        waiting[q] = dict(request=request, basis=bases[key], event=receipt["event"],
                          proof=receipt["proof"], status=receipt["status"])
    rows = body["interventions"] if body["phase"] == "settled" else []
    if verify_sources:
        segment, rows = construction_observations(body)
        recent = {r["event"] for r in rows if r["check"] is not None}
        for collection in (expected, waiting):
            for name, entry in list(collection.items()):
                prior = entry if collection is expected else entry["request"]
                stamp = prior["source"]["segment"]
                if stamp > segment:
                    raise ValueError("Future construction segment")
                if stamp != segment:
                    superseded.append(dict(prior=prior["id"], replacement=None, segment=segment))
                    del collection[name]
        live = {problem(r) for r in expected.values()}
    proposals = {}
    for raw in body["proposals"]:
        if raw["owner"] != "construction":
            continue
        check_construction_source(raw, verify_sources)
        q, source = problem(raw), raw["source"]
        if verify_sources and (source["segment"] != segment or recent.isdisjoint(source["events"])):
            raise ValueError("Construction lacks a current observation after reset")
        identity = ({k: source[k] for k in ("kind", "id", "revision")}
                    if not verify_sources and source["kind"] == "scoped_use_revision" else source)
        if (q in proposals or "continuation" in raw or raw["window"] != body["id"]
                or not source["events"] or raw["id"] != digest([raw["question"], raw["catalog"], raw["scope"], identity])):
            raise ValueError("Unbound construction proposal")
        proposals[q] = raw
        if q in live:
            key, current = next((key, r) for key, r in expected.items() if problem(r) == q)
            if supersedes_construction(raw, current, verify_sources):
                superseded.append(dict(prior=key, replacement=raw["id"]))
                del expected[key]
                live.remove(q)
        if q not in live and q not in waiting and raw["id"] not in retired:
            expected[raw["id"]] = raw
    for question, failure in sorted(list(waiting.items())):
        if question in live:
            raise ValueError("Concurrent blocked and active construction")
        old, trigger = failure["request"], failure["event"]
        candidate = proposals.get(question)
        if candidate and supersedes_construction(candidate, old, verify_sources):
            superseded.append(dict(prior=old["id"], replacement=candidate["id"]))
            if candidate["id"] not in retired:
                expected[candidate["id"]] = candidate
            del waiting[question]
            continue
        earlier = old.get("continuation", {})
        used = set(earlier.get("support", old["source"]["events"]))
        changed = set()
        if candidate and candidate["source"]["kind"] == old["source"]["kind"]:
            changed.update(candidate["source"]["events"])
        start = next((index + 1 for index, row in enumerate(rows) if row["event"] == trigger), 0)
        later = [r for r in rows[start:] if r["event"] not in used and r["check"] is not None]
        new = sorted(changed.intersection(r["event"] for r in later))
        if new:
            reason, evidence, raw_id = "new_source", new, candidate["id"]
        elif failure["status"] == "public_scope_changed":
            def matches(row):
                public = row["public_observation"]
                after = public["after"]
                return (after["state"] == "NOT_FINISHED" and
                        [body["game"], after["levels_completed"], public["phases"][-1]["shape"]] == old["scope"])

            returned = next((r["event"] for r in later if matches(r)), None)
            if returned is None:
                continue
            reason, evidence, raw_id = "scope_returned", [returned], None
        else:
            continue
        root = earlier.get("root", old["id"])
        support = sorted(used.union(evidence, [trigger]))
        key = digest(["construction-attempt", root, support])
        if key in retired or key in expected:
            raise ValueError("Repeated construction attempt")
        continuation = dict(root=root, parent=old["id"], event=trigger, proof=failure["proof"],
                            status=failure["status"], reason=reason, trigger=evidence, support=support, proposal=raw_id)
        source = dict(kind=old["source"]["kind"], events=sorted(set(old["source"]["events"]).union(new)))
        if "id" in old["source"]:
            source["id"] = old["source"]["id"]
        if verify_sources:
            source = dict(old["source"], events=source["events"])
            if new and source["kind"] == "repeated_unexplained_read":
                fresh = candidate["source"]
                links = dict(zip(fresh["events"], fresh["links"]))
                source["links"] = [links[ref] for ref in source["events"]]
        expected[key] = dict(id=key, window=body["id"], owner="construction", question=old["question"],
                             catalog=old["catalog"], scope=old["scope"], source=source, continuation=continuation)
        inherited[key] = failure["basis"]
        del waiting[question]
    actual = [r for r in body["pending_requests"] if r["owner"] == "construction"]
    if (len(actual) != len(expected) or expected != {r["id"]: r for r in actual}
            or body.get("construction_superseded") != sorted(superseded, key=lambda r: r["prior"])):
        raise ValueError("Construction attempt differs from its problem, trigger or previous receipt")
    return waiting, inherited


def checked_request_routing(body, groups, *, previous=None, inherited=None):
    """Rebuild the ordering from residuals and the independent confirmation ledger."""
    if (body.get("discovery") or {}).get("version") not in (4, 5):
        if "request_routing" in body:
            raise ValueError("Unversioned construction scheduling evidence")
        return previous
    carry = previous is not None
    retained = {}
    requests = sorted(body["pending_requests"], key=lambda r: r["id"])
    original = [r["id"] for r in requests]
    residuals = {r["event"]: r["residuals"] for r in body["interventions"]}
    flat = [q for values in residuals.values() for q in values or ()]

    def scope(q):
        return q["window"], q["phase"], q["old"], q["new"]

    if body["pressure"]["cognitive"] != dict(residual_reads=len(flat),
            residual_phase_color_domains=len(set(map(scope, flat))),
            unread_interventions=sum(x is None for x in residuals.values())):
        raise ValueError("Cognitive pressure changed before scheduling")
    indices, evidence, moves, ranks = [], [], [], {}
    segment = eligible = None
    for index, row in enumerate(requests):
        if row["owner"] != "construction":
            continue
        if row["window"] == body["id"]:
            refs = set(row["source"]["events"]).intersection(residuals)
            if row["source"].get("version") == 3:
                if eligible is None:
                    segment, recent = construction_observations(body)
                    eligible = {r["event"] for r in recent}
                if row["source"]["segment"] != segment:
                    raise ValueError("Old construction regained priority after reset")
                refs.intersection_update(eligible)
            basis = {e: None if residuals[e] is None else [list(t) for t in sorted(set(map(scope, residuals[e])))]
                     for e in refs}
            if inherited and row["id"] in inherited:
                old = inherited[row["id"]]
                if not set(old) <= set(row["source"]["events"]):
                    raise ValueError("Detached earlier residuals")
                basis = {**old, **basis}
        elif carry:
            basis = previous.get(row["id"])
            if basis is None or not set(basis) <= set(row["source"]["events"]):
                raise ValueError("Detached construction evidence")
        else:
            continue
        retained[row["id"]] = basis
        events = sorted(e for e, facts in basis.items() if facts)
        known = sorted({groups[e] for e in events if groups.get(e) is not None})
        missing = sorted(e for e, facts in basis.items() if facts is None or groups.get(e) is None)
        domains = {tuple(q) for e in events for q in basis[e]}
        evidence.append(dict(id=row["id"], events=events, groups=known, missing=missing, domains=len(domains)))
        if carry:
            evidence[-1]["origin"] = row["window"]
        indices.append(index)
        ranks[row["id"]] = (len(known) if not missing else 0, domains)
    for stop in range(1, len(indices)):
        for i in range(stop, 0, -1):
            a, b = indices[i-1], indices[i]
            left, right = requests[a], requests[b]
            n, lower = ranks[left["id"]]
            m, upper = ranks[right["id"]]
            if (not 0 < n < m or not lower <= upper or left["scope"] != right["scope"]
                    or left["source"]["kind"] != right["source"]["kind"]):
                break
            moves.append(dict(before=left["id"], preferred=right["id"], reason="more_independent_residual_groups"))
            requests[a], requests[b] = right, left
    expected = dict(version=2 if carry else 1, original=original, evidence=evidence, moves=moves, ordered=[r["id"] for r in requests])
    if requests != body["pending_requests"] or body.get("request_routing") != expected:
        raise ValueError("Construction order does not follow its current independent residual groups")
    return retained if carry else None


def compare_runtime_diagnosis(public, snapshot, report):
    session_path = Path("learning/session.json")
    session = json.loads(read_public_file(public, session_path)[0]) if (public / session_path).is_file() else {}
    version = session.get("self_diagnosis_version", 0)
    reference_version = session.get("window_effect_reference_version", 0)
    if (type(reference_version) is not int or reference_version not in (0, 1)
            or reference_version and (version != 3 or session.get("recursive_discovery_version", 0) < 5)):
        raise ValueError("Unsupported window effect reference contract")
    feedback_version = session.get("preservation_feedback_version", 0)
    if type(feedback_version) is not int or feedback_version not in (0, 1) or (feedback_version and version != 3):
        raise ValueError("Unsupported preservation feedback protocol")
    if version == 0:
        return dict(status="predates_runtime_diagnosis")
    if type(version) is not int or version not in (1, 2, 3):
        raise ValueError("Unknown session diagnosis contract")
    routing=session.get("window_history_routing_version",1)
    if type(routing) is not int or routing not in (1,2,3):
        raise ValueError("Unknown session history diagnosis routing version")

    records = diagnosis_records(public,snapshot)
    carry = session.get("window_carry_version", 0)
    if type(carry) is not int or carry not in (0, 1, 2, 3) or carry and (
            session.get("recursive_discovery_version") != 7 or version != 3
            or session.get("request_order_version") != 1 or session.get("frozen")):
        raise ValueError("Invalid construction evidence version")
    waiting = {}
    construction_sources = ConstructionSources() if carry == 3 else None
    bases = {} if carry else None
    requests = {}
    unpublished = {}
    consumed = set()
    history_traces = {}
    previous = None
    rollup = Counter()
    order = snapshot["window_evidence"]["manifest_order"]
    verdicts = snapshot["window_evidence"]["verdicts"]
    outcomes = {row["event"]: row["verdict"] for row in snapshot["confirmed_actions"]}
    if construction_sources:
        segments = {row["event"]: row["sequence"] - step
                    for step, row in enumerate(snapshot["confirmed_actions"], 1)}
    indexed_contract = session.get("indexed_residual_version", 0) >= 1 and not session.get("frozen")
    names = report["windows"]
    source_windows = {}
    from scripts.v14_effect_alternatives import confirmation_groups, source_group
    discovery_groups = confirmation_groups(session)
    prior_diagnoses = {}
    for window in names:
        actions = window["actions"]
        discovery_groups.update((a["event"], (a.get("audit") or {}).get("discovery_group", source_group(discovery_groups, a["event"])))
                                for a in actions)
        first,last = actions[0]["event"],actions[-1]["event"]
        game = report["game"] or report["startup"]["game"]
        identity = window_identity(game,first,last)
        variants = records.pop(identity,[])
        transport = Path("learning/self-diagnosis") / identity / "transport.json"
        if (public/transport).is_file():
            noticed = json.loads(read_public_file(public,transport)[0])
            if (noticed["id"]!=identity or noticed["end_step"]!=window["end"] or noticed["last_event"]!=last):
                raise ValueError("Supervisor diagnosis does not enumerate the original confirmed steps")
        else:
            noticed = None
        path = public / transport.parent
        terminal = [json.loads(read_public_file(public,p.relative_to(public))[0])
                    for p in sorted(path.glob("terminal-*.json"))]
        if any(r["id"]!=identity or r["end_step"]!=window["end"] or r["last_event"]!=last for r in terminal):
            raise ValueError("Supervisor termination changed the final confirmed window")
        unabsorbed = [a["event"] for a in actions if a["cognition"]["source"] == "unabsorbed_confirmation"]
        unadjudicated = [a["event"] for a in actions if a["event"] not in verdicts and a["event"] not in unabsorbed]
        if variants:
            state = "committed"
        elif terminal:
            state = "observed_terminal"
        elif window.get("termination") and window["termination"].get("terminal_proof"):
            state = "missing_terminal"
        elif noticed:
            state = "observed_transport"
        elif not window["complete"]:
            state = "not_due"
        elif unabsorbed:
            state = "awaiting_ingestion"
        elif unadjudicated:
            state = "awaiting_adjudication"
        else:
            state = "missing"
        scope = dict(id=identity, state=state, supervisor=noticed, revisions=[], consumers=[], waiting=[],
                     transport_confirmed=last,
                     cognition_absorbed=next((a["event"] for a in reversed(actions)
                                               if a["event"] not in unabsorbed), None),
                     awaiting_ingestion=unabsorbed,
                     adjudicated=[a["event"] for a in actions if a["event"] in verdicts],
                     awaiting_adjudication=unadjudicated)
        if terminal:
            scope["terminal_notifications"] = terminal
        rollup[state] += 1
        # An earlier read need not have been published yet. Keep it out of
        # subsequent dispatches without changing any earlier window record.
        available = {key: r for key, r in requests.items() if key not in unpublished}
        for action in actions:
            checked=action.get("audit")
            if routing>=2 and checked is not None and not session.get("frozen"):
                reported=checked.get("window_history_wait") or checked.get("window_history_review")
                if reported is not None:
                    if checked["window_history_routing_version"]!=routing:
                        raise ValueError("History diagnosis lost its session routing contract")
                elif any(r["owner"]=="history" for r in available.values()):
                    before=history_review_event(public,action["before"])
                    context,receipt,_=history_review_receipt(public,before)
                    if any(r["owner"]=="history" and (r["context"],r["receipt"])==(context,receipt)
                           for r in available.values()):
                        raise ValueError("Ordinary arbitration omitted an active history diagnosis request")
            if checked is not None and (checked.get("permutation_visits") or checked.get("source_visits")):
                predecessor = history_review_event(public, action["before"])
                context = history_review_receipt(public, predecessor)[0]
                for visit in (*checked.get("permutation_visits", ()), *checked.get("source_visits", ())):
                    if visit["confirmed"] is not prior_history_action(public, predecessor, context, visit["action"]):
                        raise ValueError("Experiment route invented a previous public intervention")
            wait=checked_window_history_wait(public,action,available)
            if wait:
                scope["waiting"].append(wait)
            verdict = verdicts.get(action["event"])
            if checked is None and verdict is not None and any(r["owner"] != "computation" for r in available.values()):
                readings = sealed_window_readings(public, action, verdict["proof"])
            else:
                readings = (checked_window_consumer(action, available, require_feedback=verdict is not None
                            and session.get("request_order_version") == 1 and not session.get("frozen")),
                            checked_window_history_consumer(public,action,available),
                            checked_preservation_consumer(action,available) if version>=3 else None)
            for read in readings:
                if read is None:
                    continue
                key = read["id"]
                request = available.get(key)
                if (request is None or request["owner"] != read.get("owner", "construction")
                        or request["window"] != read["window"]):
                    raise ValueError("Feedback changed the pending request or its original window")
                owner = request["owner"]
                if checked is not None and owner in (checked.get("window_comparisons") or {}):
                    read["comparison"] = checked["window_comparisons"][owner]
                if owner in ("construction", "history") and "comparison" in read:
                    check_window_comparison(request, action, read)
                if construction_sources and owner == "construction":
                    if request["source"]["segment"] != segments[action["event"]]:
                        raise ValueError("Reused construction after reset")
                    if read["status"] in {"ordinary_slice_already_due", "construction_slice_reordered"}:
                        construction_sources.verify(request)
                if verdict is None or (feedback_version and request["owner"] == "preservation"
                                       and read["status"] in ("unread", "preparation_pending")):
                    scope["waiting"].append(read)
                    continue
                event = action["event"]
                unpublished[key] = (verdict["manifest"], dict(id=key, owner=request["owner"], window=request["window"],
                    event=event, proof=verdict["proof"], verdict=outcomes[event], status=read["status"]))
                if "comparison" in read:
                    unpublished[key][1]["comparison"] = read["comparison"]
                scope["consumers"].append(read)
                del available[key]
            # Never let the receipt of the selected action justify its own selection.
            if construction_sources and checked is not None and verdict is not None:
                construction_sources.observe(action["event"], checked.get("scoped_settlement"))
        if variants:
            for ref,body,published in variants:
                if body["schema_version"] != version:
                    raise ValueError("Published window changed its session diagnosis contract")
                rows = {r["event"]: r for r in body["interventions"]}
                events = [r["event"] for r in actions]
                if session.get("recursive_discovery_version") == 7:
                    required = body["phase"] == "settled" and not session["frozen"]
                    if (("discovery" in body) != required
                            or required and body["discovery"].get("version") != 5):
                        raise ValueError("Missing or mismatched generator window")
                elif (body.get("discovery") or {}).get("version") == 5:
                    raise ValueError("Generator certificate used outside discovery version 7")
                if "discovery" in body:
                    from scripts.v19_method_order import checked_method_order
                    from scripts.v21_method_pairs import checked_pair_window
                    from tests.bench.v14_computation_process import digest
                    checked_pair_window(session, body)
                    checked_method_order(prior_diagnoses.get(body["previous_record"]), body)
                    if session.get("recursive_discovery_version", 0) >= 4:
                        from scripts.v19_discovery import checked_menu_transfer
                        checked_menu_transfer(body, discovery_groups)
                    if body["discovery"]["version"] == 5:
                        from scripts.v21_cover_revisions import checked_revision_window

                        lineage = session.get("generator_lineage_version", 0)
                        cert = body["discovery"]["generator"]
                        if (type(lineage) is not int or lineage not in (0, 1)
                                or (cert["version"] == 3) != bool(lineage)):
                            raise ValueError("Changed generator lineage protocol")
                        modifier = session.get("cover_modifier_version", 0)
                        if (type(modifier) is not int or modifier not in (0, 1, 2) or (modifier and not lineage)
                                or ("modifier" in body["discovery"]) != bool(modifier)
                                or modifier and body["discovery"]["modifier"]["version"] != modifier):
                            raise ValueError("Changed cover modifier protocol")
                        checked_revision_window(body, discovery_groups, prior_diagnoses)
                    prior_diagnoses[ref] = body
                    for source in body["discovery"].get("sources", ()):
                        if source_windows.get(digest(source), (None, None))[0] != source["event"]:
                            raise ValueError("Transferred method lacks its independently checked prior window")
                        if body["discovery"]["version"] in (2, 3, 4, 5) and source_windows[digest(source)][1] not in source["reads"]:
                            raise ValueError("Transferred method omitted its public predecessor")
                if (body["start_step"] != window["start"] or body["end_step"] != window["end"]
                        or len(rows) != len(body["interventions"])
                        or list(rows) != [event for event in events if event in rows]):
                    raise ValueError("Runtime diagnosis changed its original ordinary action order")
                cutoff = order[published["manifest"]]
                adjudicated = {event for event in events if event in verdicts
                               and order[verdicts[event]["manifest"]] >= cutoff}
                comparison = window_residual_comparison(rows, actions, adjudicated, indexed_contract=indexed_contract)
                comparison.update(construction_projection_comparison(rows, actions, adjudicated))
                answers = {}
                for action in actions:
                    row = rows.get(action["event"])
                    if row is None:
                        continue
                    if row["response"]!=action["response"] or row["before"]!=action["before"]:
                        raise ValueError("Runtime diagnosis changed its original public receipt")
                    checked = action.get("audit")
                    if (action["event"] not in adjudicated or checked is None) and (
                            "effect_query_ref" in row or reference_version and "effect_queries" in row):
                        raise ValueError("Window referenced answers before adjudication")
                    if session.get("action_object_contract_version")==6:
                        if action["event"] not in adjudicated:
                            if "learning_effects" in row:
                                raise ValueError("Diagnosis attributed later learning to an open confirmation")
                        elif checked is not None and checked.get("learning_effects") is not None:
                            if row.get("learning_effects") != checked["learning_effects"]:
                                raise ValueError("Diagnosis changed a source, revision, protocol or reuse claim")
                    if (action["event"] in adjudicated and checked is not None
                            and row.get("history_wait") != checked.get("window_history_wait")):
                        raise ValueError("Runtime diagnosis changed the recorded waiting decision")
                    if action["event"] not in adjudicated and "operator_judgment" in row:
                        raise ValueError("Used a later operator judgment before adjudication")
                    if (action["event"] not in adjudicated or checked is None) and (
                            "observations" in row or "scoped_settlement" in row):
                        raise ValueError("Premature observation or per-use settlement")
                    if action["event"] in adjudicated and checked is not None:
                        checked_observation_window(row, checked)
                        if canonical(row.get("operator_judgment")) != canonical(checked.get("operator_judgment")):
                            raise ValueError("Window operator feedback differs from the original receipt")
                        if session.get("recursive_discovery_version", 0) >= 5:
                            answers[action["event"]] = checked_effect_query_table(
                                row, checked, action=action, reference_version=reference_version)
                        step = checked.get("recursive_discovery") or {}
                        reported = row.get("discovery") or {}
                        if ([r["definition"] for r in reported.get("sources", ())] != step.get("sources", [])
                                or reported.get("history") != step.get("history")
                                or canonical(reported.get("category")) != canonical(step.get("category"))
                                or reported.get("withdrawals", []) != step.get("withdrawals", [])
                                or [r for r in reported.get("roles", ()) if r.get("kind") == "context_gap"]
                                != step.get("context_gaps", [])
                                or [r for r in reported.get("roles", ()) if r.get("kind") == "family_control"]
                                != step.get("family_control", [])
                                or sum(r.get("kind") not in ("context_gap", "family_control")
                                       for r in reported.get("roles", ())) != step.get("role_obligations", 0)
                                or reported.get("offers", []) != [
                                    {k: v for k, v in p.items() if k != "settlement"}
                                    for p in step.get("offers", ())]):
                            raise ValueError("Window changed the independently audited discovery record")
                        receipts = sorted((p["question"], *p["settlement"]) for p in step.get("offers", ())
                                          if p["served"])
                        if receipts != sorted((r["question"], r["status"], r["reason"])
                                              for r in reported.get("settlements", ())):
                            raise ValueError("Window changed the outcome of a discovery experiment")
                        for definition in step.get("sources", ()):
                            source_windows[definition] = (action["event"], action["before"])
                        for field in ("action_object_unit", "abstract_query_obligations", "control_components", "control_followup"):
                            if row.get(field) != checked.get(field):
                                raise ValueError(f"Runtime diagnosis changed the settled {field}")
                for offer in body["proposals"]:
                    if construction_sources and offer["owner"] == "construction":
                        construction_sources.verify(offer)
                    if offer["owner"]=="history":
                        check_history_sources(public,offer,body)
                prior_requests = requests.copy()
                due = checked_diagnosis_consumptions(body, requests, unpublished, order, cutoff)
                consumed.update(due)
                inherited = {}
                if carry >= 2:
                    waiting, inherited = checked_construction_attempts(
                        body, prior_requests, due, consumed, waiting, bases, verify_sources=carry == 3)
                    consumed.update(r["prior"] for r in body["construction_superseded"])
                elif "construction_superseded" in body or any("continuation" in r
                        for r in body["pending_requests"] if r["owner"] == "construction"):
                    raise ValueError("Unversioned construction attempts")
                if version>=3:
                    comparison["preservation"] = checked_preservation_proposals(actions,body,adjudicated,requests,discovery_groups)
                    if "discovery" in body:
                        from scripts.v19_discovery import discovery_window_report
                        comparison["discovery"] = discovery_window_report(
                            body, checked_answers=answers if reference_version else None)
                bases = checked_request_routing(body, discovery_groups, previous=bases, inherited=inherited)
                if carry:
                    manifest = json.loads(public_blob(public, published["manifest"]))
                    if carry == 3 and manifest["self_diagnosis"].get("construction_segment") != (
                            body["source_sequence"] - body["end_step"]):
                        raise ValueError("Changed construction reset boundary")
                    if carry >= 2 and manifest["self_diagnosis"].get("construction_waiting") != waiting:
                        raise ValueError("Blocked construction changed across publication")
                    if manifest["self_diagnosis"].get("construction_evidence") != bases:
                        raise ValueError("Construction evidence changed across publication")
                if session.get("request_order_version") == 1 and "request_routing" in body:
                    routing_record = body["request_routing"]
                    comparison["scheduling"] = dict(
                        pending=[{k: r[k] for k in ("id", "owner", "window")} for r in body["pending_requests"]],
                        promoted=list(dict.fromkeys(m["preferred"] for m in routing_record["moves"])),
                        moves=len(routing_record["moves"]),
                        settled=[{k: r[k] for k in ("id", "owner", "window", "event", "status") if k in r}
                                 for r in body["previous_consumptions"]])
                checked_history_admissions(body,requests,consumed,history_traces)
                physical = checked_computation_consumptions(body, requests)
                scope["consumers"].extend(physical)
                consumed.update(r["id"] for r in physical)
                requests = {p["id"]: p for p in body["pending_requests"]}
                if len(requests) != len(body["pending_requests"]) or consumed.intersection(requests):
                    raise ValueError("Window diagnosis duplicated or reissued a previously consumed request")
                scope["revisions"].append(dict(record=ref,publication=published,phase=body["phase"],
                    adjudicated=sorted(adjudicated),
                    schema_version=version,
                    missing_interventions=[event for event in events if event not in rows],
                    phase_observation_mismatches=phase_observation_mismatches(rows, actions) if version>=2 else [],
                    collection_ns=body["collection_ns"],decisions=body["proposals"], **comparison))
            current = variants[-1][1]["pressure"]["computation"]
            window["computation"]["window_counts"] = physical_window_delta(current,previous)
            previous = current
        window["runtime_diagnosis"] = scope
    unknown = [identity for identity, variants in records.items() if variants[-1][1]["end_step"]!=0]
    if unknown:
        raise ValueError("Runtime diagnosis used a window outside the original ordinary boundaries")
    result = dict(status="audited", windows=dict(rollup),
                  outstanding_requests=sorted(requests.keys() - unpublished.keys()))
    if session.get("recursive_discovery_version") == 7:
        from scripts.v21_generator_ledger import check_publications

        ordinary = {r["event"] for w in names for r in w["actions"]}
        projections = {}
        for w in names:
            for action in w["actions"]:
                job = (action.get("audit") or {}).get("operator_judgment") or {}
                if job.get("projection") is not None:
                    if job["before"] in projections:
                        raise ValueError("More than one selected projection in a dispatch")
                    projections[job["before"]] = job["projection"]
        result["generator"] = check_publications(public, order, ordinary, discovery_groups,
                                                report["game"] or report["startup"]["game"], session["frozen"],
                                                projections=projections)
    return result
