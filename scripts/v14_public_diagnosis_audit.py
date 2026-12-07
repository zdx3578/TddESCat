"""Compare publicly provable five-step obligations with the live diagnoses."""

from collections import Counter, defaultdict
import json
from pathlib import Path

from scripts.v14_public_prefix import public_blob, read_public_file
from tddesc_tools.window_observer import window_identity


def diagnosis_records(public, snapshot):
    records = defaultdict(list)
    for ref, publication in snapshot["window_evidence"]["diagnoses"].items():
        raw = public_blob(public, ref)
        record = json.loads(raw)
        if (record["schema_version"] != 1 or record["parent"] != publication["parent"]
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


def checked_window_consumer(action, requests):
    checked = action.get("audit") or {}
    consumer = checked.get("window_construction_feedback")
    if consumer is None:
        return None
    frozen = checked["window_construction_request"]
    offer = requests.get(consumer["id"])
    if offer is None or offer!=frozen or any(consumer[k]!=offer[k] for k in ("id","window","question","catalog")):
        raise ValueError("Construction used a diagnosis absent from the frozen request")
    status = consumer["status"]
    if status in {"construction_slice_reordered","ordinary_slice_already_due","stale_construction_scope"}:
        candidates = consumer["candidates"]
        if len(set(candidates))!=len(candidates) or consumer["original"]!=candidates[0]:
            raise ValueError("Construction changed the normal queue used for the comparison")
        if status!="stale_construction_scope" and (consumer["selected"]!=offer["question"]
                or consumer["selected"] not in candidates or (consumer["original"]!=consumer["selected"]) !=
                (status=="construction_slice_reordered")):
            raise ValueError("Construction misstated its change in normal scheduling")
    return dict(event=action["event"], step=action["step"], **consumer)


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


def compare_runtime_diagnosis(public, snapshot, report):
    session = json.loads(read_public_file(public,"learning/session.json")[0])
    if session.get("self_diagnosis_version") != 1:
        return dict(status="predates_runtime_diagnosis")

    records = diagnosis_records(public,snapshot)
    requests = {}
    previous = None
    rollup = Counter()
    names = report["windows"]
    for window in names:
        actions = window["actions"]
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
        if variants:
            state = "committed"
        elif terminal:
            state = "observed_terminal"
        elif noticed:
            state = "observed_transport"
        else:
            state = "missing" if window["complete"] else "not_due"
        scope = dict(id=identity, state=state, supervisor=noticed, revisions=[], consumers=[])
        if terminal:
            scope["terminal_notifications"] = terminal
        rollup[state] += 1
        for action in actions:
            read = checked_window_consumer(action,requests)
            if read:
                scope["consumers"].append(read)
                del requests[read["id"]]
        if variants:
            for ref,body,published in variants:
                if body["start_step"]!=window["start"] or body["end_step"]!=window["end"] or [
                        r["event"] for r in body["interventions"]] != [r["event"] for r in actions]:
                    raise ValueError("Runtime diagnosis omitted an original ordinary action")
                opportunities = set()
                observed = set()
                for row, action in zip(body["interventions"],actions,strict=True):
                    if row["response"]!=action["response"] or row["before"]!=action["before"]:
                        raise ValueError("Runtime diagnosis changed its original public receipt")
                    checked = action.get("audit")
                    if checked is None or row["residuals"] is None:
                        continue
                    opportunities.update((row["event"],q["id"]) for q in checked["residuals"])
                    observed.update((row["event"],q["id"]) for q in row["residuals"])
                missed = sorted(opportunities-observed)
                extras = sorted(observed-opportunities)
                scope["consumers"].extend(checked_computation_consumptions(body, requests))
                scope["revisions"].append(dict(record=ref,publication=published,phase=body["phase"],
                    eligible_residuals=len(opportunities),detected_residuals=len(opportunities&observed),
                    missed_residuals=missed,false_residual_reports=extras,collection_ns=body["collection_ns"],
                    decisions=body["proposals"]))
            current = variants[-1][1]["pressure"]["computation"]
            window["computation"]["window_counts"] = physical_window_delta(current,previous)
            previous = current
            requests.update({p["id"]:p for p in variants[-1][1]["pending_requests"]})
        window["runtime_diagnosis"] = scope
    unknown = [identity for identity, variants in records.items() if variants[-1][1]["end_step"]!=0]
    if unknown:
        raise ValueError("Runtime diagnosis used a window outside the original ordinary boundaries")
    return dict(status="audited",windows=dict(rollup),outstanding_requests=sorted(requests))
