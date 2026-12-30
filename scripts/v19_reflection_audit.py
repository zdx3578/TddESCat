"""Reconcile native V19 reviewer and sampler ledgers with the immutable public receipt chain."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from math import ceil, isfinite
from pathlib import Path
import re
import subprocess
import tomllib

from scripts.v14_public_prefix import live_cognitive_progress, public_blob, read_public_file
from scripts.v14_public_windows import original_run_status
from scripts.v19_execution import bridge_times, read_execution
from scripts.v22_timing import design_cost
from scripts.v21_decision_pressure import audit_pressure
from scripts.v21_reuse_analysis import audit_reuse
from scripts.v21_review_delivery import audit_delivery, published_delivery
from tddesc_tools import deep_review
from tddesc_tools.deep_review import coverage, inspect
from tddesc_tools.execution_pressure import PhaseReader, investigations, settlement_profile
from tddesc_tools.resource_watch import checkpoint_reviews, terminal_timing
from tddesc_tools.review_service import continuous_prefix, settings
from tddesc_tools.window_observer import WINDOW_SIZE


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(raw):
    return sha256(raw).hexdigest()


def ledger(public, name, prefix, clock):
    require(re.fullmatch(prefix + r"-[0-9a-f]{32}\.jsonl", name or ""), "Unbound review log")
    raw = read_public_file(public.parent / "grade", name)[0]
    rows = list(map(json.loads, raw.splitlines()))
    require(raw.endswith(b"\n") and rows[0]["kind"] == "start" and rows[-1]["kind"] == "end"
            and not any(r["kind"] in ("start", "end") for r in rows[1:-1]), "Unclosed or repeated ledger")
    last = 0
    for row in rows:
        require(isfinite(row[clock]) and last <= row[clock], "Broken monotonic clock")
        last = row[clock]
    return rows, digest(raw)


def checkpoint_coverage(rows, manifest_order):
    # The public chain is indexed backwards from its committed head. A live
    # observer must have published exactly one record per epoch, oldest first.
    expected = sorted(manifest_order, key=manifest_order.get, reverse=True)
    observed = [r.get("manifest") for r in rows if r["kind"] == "checkpoint"]
    counts = Counter(observed)
    gaps = Counter(k for r in rows if r["kind"] == "coverage_gap"
                   for k in r["unavailable"] if k in ("checkpoint", "parent_timing", "terminal_timing"))
    head = rows[-1].get("unsealed_timing")
    timing = rows[-1].get("terminal_timing")
    if timing is not None:
        require(head is None and isinstance(timing, dict), "Conflicting terminal timing")
        head = timing["manifest"]
    return dict(expected=len(expected), recorded=len(observed), distinct=len(counts),
                missing=len(set(expected) - counts.keys()), repeated=len(observed)-len(counts),
                unexpected=len(counts.keys() - set(expected)), gaps=dict(gaps), head=head,
                complete=bool(expected) and expected == observed and head == expected[-1] and not gaps)


def sampling(rows, max_gap, *, manifest_order=None, role="supervisor"):
    start, end = rows[0], rows[-1]
    require(start["role"] == role and start["max_gap_seconds"] == max_gap, "Changed sampling contract")
    samples = [r for r in rows if r["kind"] == "sample"]
    points = [start["elapsed"], *(r["elapsed"] for r in samples), end["elapsed"]]
    gap = max(b-a for a,b in zip(points, points[1:]))
    alarms = Counter(r["reason"] for r in rows if r["kind"] == "alert")
    missing = Counter(k for r in samples for k in r["missing"])
    peaks = {}
    for r in samples:
        for k,v in r["values"].items():
            peaks[k] = max(peaks.get(k,v),v)
    state = end["coverage"]
    require(len(samples) == state["samples"] == end["samples"] and alarms.total() == end["alerts"]
            and peaks == end["peaks"], "Sampler summary lost original measurements")
    reliable = (bool(samples) and gap <= max_gap and state["status"] == "observed"
                and not state["gaps"] and not state["errors"] and not state["output_failure"]
                and not state.get("checkpoint_errors", 0)
                and not any({"sampler", "checkpoint", "parent_timing"}.intersection(r.get("unavailable", ()))
                            for r in rows))
    checkpoints = checkpoint_coverage(rows, manifest_order) if manifest_order is not None else None
    return dict(samples=len(samples), max_gap_seconds=gap,
                reliable=reliable and (checkpoints is None or checkpoints["complete"]),
                checkpoints=checkpoints, partial_samples=dict(missing),
                alarms=dict(alarms), peaks=peaks, longest_silence_seconds=max(
                    (r["seconds"] for r in rows if r.get("reason") == "no_new_receipt_or_checkpoint"), default=None))


def capacity(plan, minimum):
    """Recompute the configured CPU and occupied-worker bounds without adding nested intervals."""
    for dimension in ("cpu","worker_seconds"):
        require(set(plan[dimension]) == {"arrival","backlog","rotation"} and all(
            isfinite(x) and x>=0 for x in plan[dimension].values()), "Invalid resource demand")
    u = plan["measured_utilization"]
    require(u is None or 0 < u <= 1, "Invalid effective utilization")
    cores = None if u is None else ceil(sum(plan["cpu"].values())/u)
    target = max(minimum, cores or 0, ceil(sum(plan["worker_seconds"].values())))
    require(plan["target"] == target and plan["demand_cores"] == cores, "Wrong reviewer resource estimate")
    return target


def service(rows, cfg):
    """The parent clock and worker replies must corroborate the advertised service."""
    head, last = rows[0], rows[-1]
    resident, limit = cfg["resident_workers"], head["host_limit"]
    require(resident <= limit <= cfg["max_workers"], "Insufficient native capacity")
    workers, ready, attempts = set(), set(), set()
    pulses, gaps, replies, peaks = [], [], [], []
    rotations = []
    cadence = head.get("review_cadence_version")
    require("review_cadence_version" not in head or type(cadence) is int and cadence == 1,
            "Unknown worker cadence protocol")
    beat, beat_peak = 0., 0.
    anchor, completed_peak = None, 0.
    costs = defaultdict(lambda: [0,0.,0.])
    for row in rows:
        kind, pid = row["kind"], row.get("pid")
        if cadence and kind in ("heartbeat", "end"):
            at = row["elapsed_seconds"]
            beat_peak = max(beat_peak, at - beat)
            beat = at
            outstanding = None if anchor is None else max(completed_peak, at - anchor)
            valid = beat_peak <= cfg["max_gap_seconds"] and (outstanding is None or
                    outstanding <= cfg["review_seconds"] + cfg["max_gap_seconds"])
            expected = dict(timely=valid, heartbeat_gap=beat_peak, rotation_gap=outstanding)
            require(json.dumps(row.get("cadence"), sort_keys=True) == json.dumps(expected, sort_keys=True),
                    "Worker completion gap disappeared")
            if kind == "end":
                require(valid or row["checker"] == "inconclusive", "Late rotation declared healthy")
        else:
            require("cadence" not in row, "Unversioned worker cadence")
        if kind == "worker_start":
            require(pid not in workers, "Duplicate worker launch")
            workers.add(pid)
            peaks.append(len(workers))
        elif kind == "ready":
            require(pid in workers-ready, "Unknown or repeated worker handshake")
            ready.add(pid)
        elif kind == "worker_gap":
            require(pid in workers, "Unknown terminated worker")
            gaps.append(pid)
            workers.remove(pid)
            ready.discard(pid)
        elif kind == "heartbeat":
            require(len(workers) == row["workers"] and 0 <= row["active"] <= len(ready)
                    and row["pending"] >= 0, "Invalid worker supply")
            capacity(row["capacity"], resident)
            if cadence:
                busy, target = row.get("busy_owners"), row.get("target")
                require(type(busy) is int and 0 <= busy <= min(row["active"], max(1, limit-resident))
                        and type(target) is int and min(limit, resident+busy) <= target <= len(workers),
                        "Deep reviews displaced regular capacity")
            pulses.append(row)
        elif kind == "checked":
            require(pid in ready and row["attempt"] not in attempts and
                    1 <= row["attempt"] <= last["physical_attempts"], "Unbound physical review")
            require(all(isfinite(row[k]) and row[k] >= 0 for k in ("cpu","elapsed","latency_seconds")),
                    "Invalid physical review cost")
            attempts.add(row["attempt"])
            replies.append(row)
            if cadence and (anchor is None or row["repeat"]):
                if anchor is not None:
                    completed_peak = max(completed_peak, row["elapsed_seconds"]-anchor)
                anchor = row["elapsed_seconds"]
            if row["repeat"]:
                rotations.append(row)
            entry = costs[row["obligation"].split("/")[0]]
            entry[0] += 1
            entry[1] += row["cpu"]
            entry[2] += row["elapsed"]
    peak = max(peaks, default=0)
    require(last["service"] == dict(costs) and last["peak_workers"] == peak <= limit
            and last["worker_failures"] == len(gaps) and last["physical_attempts"] == len(attempts) + sum(
                bool(x["current"]) for x in rows if x["kind"]=="worker_gap"), "Broken worker accounting")
    times = [0, *(r["elapsed_seconds"] for r in pulses),last["elapsed_seconds"]]
    gap = max(b-a for a,b in zip(times,times[1:]))
    points = [*(r["elapsed_seconds"] for r in replies[:1]),
              *(r["elapsed_seconds"] for r in rotations),last["elapsed_seconds"]]
    delay = max((b-a for a,b in zip(points,points[1:])), default=None)
    available = (len(ready) >= resident and not gaps and gap <= cfg["max_gap_seconds"]
                 and all(r["workers"] >= resident and r["sampler"]["status"] == "observed" for r in pulses)
                 and (delay is None or delay <= cfg["review_seconds"]+cfg["max_gap_seconds"])
                 and not any(r["kind"] in ("inventory_gap","execution_gap") for r in rows)
                 and not last["last_error"]
                 and last["close_wait_seconds"] is not None and 0 <= last["close_wait_seconds"] <= cfg["catchup_seconds"])
    return dict(on_duty=available, reported=last["checker"], workers=peak, failures=len(gaps), heartbeat_count=len(pulses),
                elapsed_seconds=last["elapsed_seconds"], rotation_checks=coverage(
                    r["result"]["status"] for r in rotations if not r["superseded"]),
                max_heartbeat_gap_seconds=gap, physical_replies=len(attempts), service=dict(costs),
                cpu_seconds=sum(x[1] for x in costs.values()), occupied_seconds=sum(x[2] for x in costs.values()),
                rotations=len(rotations), rotation_targets=len({r["obligation"] for r in rotations}),
                repeat_classes=dict(Counter(r["obligation"].split("/")[0] for r in rotations)),
                max_rotation_gap_seconds=delay, close_wait_seconds=last["close_wait_seconds"],
                max_sampled_queue=max((r["pending"] for r in pulses),default=None),
                max_target=max((r["capacity"]["target"] for r in pulses),default=None),
                latest_demand=pulses[-1]["capacity"] if pulses else None)


def obligations(public, snapshot):
    """Start with actual receipts and sealed commits, not with the set of completed checks."""
    actions = [r["event"] for r in snapshot["confirmed_actions"]]
    evidence = snapshot["window_evidence"]
    tasks, sources = {}, {}
    for item in (*snapshot["confirmed_resets"], *snapshot["confirmed_actions"]):
        ref = item["event"]
        tasks["dispatch/"+ref] = dict(kind="dispatch", event=ref, previous=item["before"])
    for ref in actions:
        manifest = evidence["verdicts"].get(ref, {}).get("manifest")
        tasks["settlement/"+ref] = dict(kind="settlement",event=ref,manifest=manifest) if manifest else None
    for index in range(0,len(actions),WINDOW_SIZE):
        tasks[f"window/{index+1}/{min(index+WINDOW_SIZE,len(actions))}"] = None
    later = None
    for key in sorted(evidence["manifest_order"], key=evidence["manifest_order"].get):
        epoch = json.loads(public_blob(public,key))
        step = epoch["cognitive_progress"]["counts"]["N"]
        if epoch["changes"]["phase"] == "source_semantics" and later and later["manifest"] == key:
            sources[epoch["event"]] = dict(manifest=key,step=step,examined=epoch["changes"].get("examined"),
                walk_ns=later.get("stages_ns",{}).get("walk_and_evidence_refs_ns"),
                total_ns=later["total_before_publication_ns"])
        later = epoch.get("parent_timing")
    revisions = {}
    for record, data in sorted(evidence["diagnoses"].items(),
                               key=lambda pair: -evidence["manifest_order"][pair[1]["manifest"]]):
        body = json.loads(public_blob(public, record))
        start, end = body["start_step"], body["end_step"]
        key = f"window/{start}/{end}"
        require(key in tasks, "Unexpected window range")
        task = dict(kind="window", start=start,end=end,events=actions[start-1:end],manifest=data["manifest"])
        if tasks[key]:
            revisions[key,tasks[key]["manifest"]] = tasks[key]
        tasks[key] = task
    return actions, tasks, sources, revisions


def route_checks(actions, sources, results, tasks, *, followups=False):
    routes, investigated = [], set()
    for ref in actions:
        info = sources.get(ref)
        result = results.get("settlement/"+ref, {})
        if info is None or "queries" not in result:
            continue
        seconds = result["decision_seconds"]
        targets = checkpoint_reviews(info["examined"],result["queries"],info["total_ns"],info["walk_ns"],seconds)
        if not targets:
            continue
        window = (info["step"]-1)//WINDOW_SIZE
        use = "inspect_walk_exceeding_decision" in targets and window not in investigated
        if use:
            investigated.add(window)
            tasks["owners/"+ref] = dict(kind="owners",event=ref,manifest=info["manifest"])
            if followups:
                tasks["owners/"+ref]["followups"] = 1
        routes.append(dict(event=ref, targets=targets,inspect_owners=use,decision_seconds=seconds,**info))
    return routes


def compare_review(live, current, *, previous_checker):
    """A newly recognized defect reopens the old result without rewriting it."""
    if current == live:
        return None
    if (previous_checker and current.get("obligation_conflict") and current["status"]=="violated"
            and live["status"]=="verified"
            and current==dict(live,status="violated",obligation_conflict=current["obligation_conflict"])):
        return current["obligation_conflict"]
    raise ValueError("A reinspection changed the original evidence")


def reconcile(rows, tasks, revisions, public, *, reader, previous_checker):
    """Recheck each sealed revision once. Repeated deliveries are new costs, not new conclusions."""
    active, finished, inspected = {}, {}, {}
    pending, stamps, results = {}, {}, {}
    repeated, reopened = Counter(), {}
    max_pending = 0
    delays = []
    for row in rows:
        key = row.get("obligation")
        kind, now = row["kind"], row["elapsed_seconds"]
        if kind == "revision":
            require(key.startswith("window/") and active.pop(key) == row["previous"] and
                    revisions[key,row["previous"]["manifest"]] == row["previous"], "Wrong replaced window")
            pending[key] = row["incoming"]
            results.pop(key,None)
        elif kind == "due":
            task = row["source"]
            require(key not in active and key in tasks and
                    (task == tasks[key] or task == revisions.get((key,task.get("manifest")))) and
                    task == pending.pop(key,task), "Unknown or duplicate obligation")
            active[key] = task
            stamps[key] = now
            max_pending = max(max_pending,len(stamps))
        elif kind == "checked":
            require(key in active, "Completion without arrival")
            task = active[key]
            if row["superseded"]:
                matches = [t for (k,_),t in revisions.items() if k==key and
                           t != task and json.loads(public_blob(public,t["manifest"]))["self_diagnosis"]["record"]
                           == row["result"].get("record")]
                require(len(matches)==1, "Unbound superseded check")
                task = matches[0]
            version = (key,task.get("manifest"))
            require((version in finished) == row["repeat"], "A rotation lost its original result")
            if version not in inspected:
                expected = inspect(public, task)
                if not reader:
                    expected.pop("reader",None)
                inspected[version] = expected
            conflict = compare_review(row["result"], inspected[version],previous_checker=previous_checker)
            if conflict is not None:
                reopened[key] = conflict
            finished[version] = row["result"]
            if not row["superseded"]:
                results[key] = row["result"]
                if not row["repeat"]:
                    delays.append(now-stamps.pop(key))
            if row["repeat"]:
                repeated[key] += 1
    require(not pending and all(task == tasks[k] for k,task in active.items()), "Unresolved revision")
    require(all(t is None or active.get(k)==t for k,t in tasks.items()), "A sealed obligation was not delivered")
    end = rows[-1]
    missing = sorted(tasks.keys()-results.keys())
    counts = coverage(results.get(k,{}).get("status","inconclusive") for k in tasks)
    require(end["unique_outputs"] == len(results) and end["structural_checks"] == counts
            and sorted(end["pending"]) == missing and not end["conflicts"], "Incomplete closing inventory")
    backlog = dict(peak_outstanding=max_pending, longest_delivery_to_first_reply_seconds=max(delays,default=None),
                   oldest_queued_seconds=max((end["elapsed_seconds"]-x for x in stamps.values()),default=None),
                   pending=missing)
    return results, repeated, counts, backlog, reopened


def window_summary(events, start, results, reader):
    end = start+len(events)-1
    key = f"window/{start}/{end}"
    expected = [k+"/"+e for e in events for k in ("dispatch","settlement")]+[key]
    counts = coverage(results.get(k,{}).get("status","inconclusive") for k in expected)
    answers = Counter()
    for e in events:
        answers.update(results.get("settlement/"+e,{}).get("reported_answers",{}))
    verdict = results.get(key,{})
    return dict(start=start,end=end,events=events,structural_checks=counts,
                pending=[k for k in expected if k not in results],
                pending_requests=verdict.get("pending_requests"),record=verdict.get("record"),
                residual_checks=verdict.get("residuals"),reported_world_answers=dict(answers),
                independent_model_review="awaiting_terminal_audit", control_success=None,
                **({"reader":verdict.get("reader")} if reader else {}))


def check_windows(rows, actions, results, repeated, *, reader):
    # A faster worker may finish a window while another is still checking an
    # action in that window. Preserve both the first watermark and the close.
    emitted, available = Counter(), {}
    for row in rows:
        kind = row.get("kind")
        if kind=="checked" and not row["superseded"]:
            available[row["obligation"]] = row["result"]
        elif kind=="revision":
            available.pop(row["obligation"],None)
        elif kind=="window":
            start,end = row["start"],row["end"]
            expected = window_summary(actions[start-1:end],start,available,reader)
            require(row["record"] and all(row[k]==v for k,v in expected.items()),"Wrong interim window evidence")
            emitted[row["record"]] += 1
    summaries = [window_summary(actions[i:i+WINDOW_SIZE],i+1,results,reader)
                 for i in range(0,len(actions),WINDOW_SIZE)]
    require(rows[-1]["windows"] == summaries, "Closing window lost a receipt or changed its verdict")
    output = []
    for w in summaries:
        key = f"window/{w['start']}/{w['end']}"
        if w["record"]:
            require(emitted[w["record"]]==1+repeated[key], "Window result was lost before shutdown")
        residual = w["residual_checks"]
        output.append(dict(start=w["start"],end=w["end"],tail=len(w["events"]) < WINDOW_SIZE,
                           record=w["record"],structural=w["structural_checks"],rechecks=repeated[key],
                           world_answers=w["reported_world_answers"],pending_requests=w["pending_requests"],
                           live_residuals=None if not residual else
                               {k:residual[k] for k in ("due","verified","violated","inconclusive")},
                           **({"reader":w["reader"]} if w.get("reader") else {})))
    return output


def investigation_version(source, rows):
    """A missing tag is legal only for a launch predating versioned routing."""
    marker = re.search(rb"^INVESTIGATIONS_VERSION = ([0-9]+)$", source, re.MULTILINE)
    if not marker:
        require(b"def investigations(profile, settlements, review_cost_ns):" in source,
                "Unknown computation routing contract")
    expected = int(marker[1]) if marker else None
    require(expected in (None,2), "Unsupported launch investigation version")
    for row in rows:
        if row["kind"] in ("start","computation_window"):
            require(row.get("investigation_version")==expected and
                    ("investigation_version" in row)==bool(marker), "Investigation version differs from launch")
    return expected or 1


def bridge_contract(source):
    marker = re.search(rb"^BRIDGE_PROFILE_VERSION = ([0-9]+)$", source, re.MULTILINE)
    require(not marker or int(marker[1])==2, "Unknown bridge accounting contract")
    return 2 if marker else 1


def checked_bridge_profile(profile, version, calls):
    """Rebuild attribution from raw previous intervals without trusting the summary."""
    if version == 1:
        require("bridge_timing" not in profile, "Unversioned bridge data was retroactively amended")
        return
    groups = []
    for prior, call in calls:
        counts = call["counts"]
        n, timed = counts["calls"], counts.get("service_reports",0)
        times = bridge_times(counts)
        design_cost((call,))
        groups.append(dict(command=prior["command"],generation=prior["generation"],sequence=prior["sequence"],
                           completion_stage=prior["stage"],worker=call["worker"],operation=call["operation"],
                           status=call["status"],calls=n,service_reports=timed,missing_service_reports=n-timed,
                           measurements=times))
    total = sum(g["calls"] for g in groups)
    reports = sum(g["service_reports"] for g in groups)
    expected = dict(version=2,groups=groups,calls=total,service_reports=reports,missing_service_reports=total-reports,
                    coverage="no_opportunity" if not total else "unmeasured" if not reports else
                    "partial" if reports<total else "complete")
    require(json.dumps(profile.get("bridge_timing"),sort_keys=True)==json.dumps(expected,sort_keys=True),
            "Cross-language timing coverage or completion stage changed")


def worker_coverage(public, actions, windows, reader):
    """Count observed calls at shutdown separately from the immutable live-window watermark."""
    execution = read_execution(public, actions)
    if execution is None:
        return dict(coverage="unobserved",calls=None,service_reports=None,missing_service_reports=None)
    totals = defaultdict(Counter)
    for window in windows:
        commands = [a["command"] for a in actions[window["start"]-1:window["end"]]]
        measured = reader.window(commands)["bridge_timing"]
        window["bridge_at_close"] = measured
        for row in measured["groups"]:
            key = row["worker"], row["operation"], row["status"]
            totals[key].update(row["measurements"])
            totals[key].update(calls=row["calls"],service_reports=row["service_reports"])
    expected = {(r["worker"],r["operation"],r["status"]):Counter(r["measurements"])
                for r in execution["bridge"]}
    require(expected == totals, "Per-window bridge records disagree with the complete command ledger")
    n = sum(row["calls"] for row in totals.values())
    reports = sum(row["service_reports"] for row in totals.values())
    incomplete = execution["missing_commands"] or execution["partial_tail"] or execution["incomplete"]
    status = ("incomplete_trace" if incomplete else "no_opportunity" if not n else "unmeasured"
              if not reports else "partial" if reports<n else "complete")
    return dict(coverage=status,calls=n,service_reports=reports,missing_service_reports=n-reports,
                circuit_work=execution["circuit_work"],
                missing_commands=execution["missing_commands"],incomplete_generations=execution["incomplete"],
                partial_tail=execution["partial_tail"])


def computation_windows(public, rows, tasks, results, version, bridge_version, trace, *, settlement_version=None):
    """The live window may close before a final persistence call finishes."""
    due = {task["manifest"]: (k,task) for k,task in tasks.items() if task and task["kind"]=="window"
           and results.get(k,{}).get("status")=="verified"}
    reported = [r for r in rows if r["kind"]=="computation_window"]
    require(len(reported)==len(due) and {r["manifest"] for r in reported}==due.keys(),
            "Unreviewed computation window")
    if not due:
        return []
    trace.refresh()
    records = read_public_file(public, "learning/execution.jsonl")[0]
    require(trace.offset==len(records), "Partial execution interval")
    first = {}
    commands = {ref.rsplit("-",1)[-1]:m for m,(_,t) in due.items() for ref in t["events"]}
    stage = defaultdict(Counter)
    current = {}
    profiles = {r["manifest"]:r["evidence"] for r in reported}
    sums = defaultdict(lambda: (Counter(),Counter(),Counter()))
    groups = defaultdict(list)
    settlements = defaultdict(list)
    generations = defaultdict(set)
    matched = set()
    for line in records.splitlines():
        event = json.loads(line)
        require(event.get("settlement_version")==settlement_version, "Wrong settlement meter for this launch")
        generation = event["generation"]
        previous = current.get(generation)
        current[generation] = event
        if not previous or previous["command"] not in commands:
            continue
        cmd = previous["command"]
        manifest = commands[cmd]
        if manifest in matched or (bridge_version==1 and trace.commands[cmd][0]!=generation):
            continue
        times,counts,waits = sums[manifest]
        generations[manifest].add(generation)
        if trace.commands[cmd][0]==generation:
            stage[cmd][previous["stage"]] += event["previous_ns"]
        times[previous["stage"]] += event["previous_ns"]
        if "settlement" in event:
            settlements[manifest].append(event["settlement"])
        counts.update(event["counters"])
        for call in event["calls"]:
            waits.update({k:v for k,v in call["counts"].items() if k in ("lock","wait_read","service_ns","caller_ns")})
            if bridge_version==2:
                groups[cmd].append((previous,call))
        profile = profiles[manifest]
        if (dict(times)==profile["exclusive_ns"] and dict(counts)==profile["work"]
                and dict(waits)==profile["bridge_inclusive_ns"]):
            matched.add(manifest)
    require(matched==due.keys(), "Window accounting is not an execution prefix")
    summary, previous = [], {}
    for row in rows:
        if row["kind"]=="checked" and not row["repeat"] and not row["superseded"]:
            first[row["obligation"]] = round(row["elapsed"]*1e9)
        if row["kind"]!="computation_window":
            continue
        key, task = due[row["manifest"]]
        events, profile = task["events"], row["evidence"]
        names = [e.rsplit("-",1)[-1] for e in events]
        phases = settlements[row["manifest"]]
        expected = settlement_profile(phases) if phases else None
        require(json.dumps(profile.get("settlement_timing"),sort_keys=True)==json.dumps(expected,sort_keys=True),
                "Settlement timing summary differs from execution prefix")
        require(not profile["missing_commands"] and profile["generations"]==sorted(generations[row["manifest"]]),
                "Wrong command generation")
        checked_bridge_profile(profile,bridge_version,(item for name in names for item in groups[name]))
        prerequisites = [prefix+"/"+e for prefix in ("dispatch","settlement") for e in events]
        cost = first[key]+sum(first.get(k,0) for k in prerequisites)
        observations = [results["settlement/"+e] for e in events if "settlement/"+e in first]
        targets = investigations(profile,observations,cost,version=version)
        current = {t["kind"]:t["source"] for t in targets}
        selected = None
        if current!=previous and all(k in first for k in prerequisites):
            largest = max(events,key=lambda e:stage[e.rsplit("-",1)[-1]][current["stage"]])
            prefix = "dispatch" if current["stage"] in ("public_roundtrip","verify_ticket") else "settlement"
            selected = prefix+"/"+largest
        require(row["method"]==results[key]["reader"] and targets==row["targets"]
                and row["previous"]==previous and selected==row["due_recheck"], "Changed computation routing")
        later = any(r["kind"]=="checked" and r["repeat"] and r["obligation"]==selected
                    and r["elapsed_seconds"]>row["elapsed_seconds"] for r in rows)
        revised = investigations(profile,observations,cost) if version==1 else targets
        summary.append(dict(window=key,focus=current,selected=selected,subsequent_recheck=later if selected else None,
                            **({"recomputed_focus_v2":{t["kind"]:t["source"] for t in revised}}
                               if revised != targets else {})))
        previous = current
    return summary


def indexed_boundaries(public, actions):
    """Independently confirm when a pre-transition object cannot be read across a level change."""
    from scripts.v19_action_coverage import checked_boundary_answers
    boundaries = {}
    for step, item in enumerate(actions,1):
        evidence = item["evidence"]
        raw = evidence["public"]
        if raw["indexed_residuals"]["status"]!="level_boundary":
            continue
        before, after = raw["before"]["levels_completed"], raw["after"]["levels_completed"]
        body = read_public_file(public,Path("checks")/(item["command"]+".json"))[0]
        require(before!=after and not raw["indexed_residuals"]["ids"] and digest(body)==evidence["check_sha256"],
                "Unverified cross-level observation")
        unknown = checked_boundary_answers(json.loads(body),item["event"],"level_boundary")
        boundaries[item["event"]] = dict(step=step,before=before,after=after,unknown_declarations=unknown)
    return boundaries


def chain_digest(public, snap):
    """Rebuild the diagnostic chain from raw descriptors, including resets."""
    receipts = []
    for row in sorted(snap["confirmed_actions"] + snap["confirmed_resets"], key=lambda x: x["sequence"]):
        raw = read_public_file(public, Path("events") / (row["event"] + ".json"))[0]
        event = json.loads(raw)
        require((event["event_id"], event["command_ref"], event["response_blob"], event["sequence"])
                == (row["event"], row["command"], row["response"], row["sequence"]), "Receipt changed after audit")
        receipts.append(dict(event=row["event"], descriptor_sha256=digest(raw), command=row["command"],
                             request_sha256=event["request_sha256"], response_sha256=row["response"],
                             frames=event["frame_count"]))
    return digest(json.dumps(receipts, sort_keys=True, separators=(",", ":")).encode())


def bind_terminal(terminal, report, windows, events, boundaries):
    """Attach an existing independently audited residual ledger without rerunning the solver."""
    origin = terminal["origin"]
    if "window_verification" in terminal:
        view = terminal["window_verification"]
        require(not {"through", "provenance", "scope", "terminal_diagnosis"}.intersection(terminal)
                and view["scope"] == "same_confirmed_prefix" and terminal["source_unchanged"] is True
                and terminal["unverified_questions"] == [] and origin["launch_identity"] == "verified"
                and origin["replay_verified"] is True and origin["attempt_completed_or_won"] is True
                and terminal["build"]["git_commit"] == origin["commit"]
                and terminal["build"]["solver_sources"] == origin["source_sha256"] == report["source_sha256"]
                and view["receipt_chain_sha256"] == origin["receipt_chain_sha256"] == report["receipt_chain_sha256"]
                and view["resets"] == report["resets"]
                and terminal["actual_actions"] == view["final_verdicts"] == report["ordinary"],
                "Diagnostic does not cover the same sealed launch")
        config = origin["config_sha256"]
    else:
        view = terminal
        require(view["scope"] == "verified_bounded_launch", "Unverified terminal scope")
        config = terminal["provenance"]["config_sha256"]
    sealed = view["terminal_diagnosis"]
    audit = sealed["introspection"]
    require(view["through"]==report["through"]
            and origin["commit"] == report["implementation"] and config == report["config"] and
            origin["status"]=="verified_bounded_launch" and
            sealed["final_verdicts"] == report["ordinary"] and
            audit["sha256"] == report["ledger_sha256"] and
            audit["checker_version"] == report["checker"] and
            audit["sample_check"]["sha256"]==report["sampler_sha256"] and
            audit["sample_check"]["samples"]==report["sampling"]["samples"] and
            audit["physical_replies"] == report["service"]["physical_replies"] and
            audit["summary_match"] and audit["ledger_closed"], "Terminal report belongs to another launch")
    model, indexed, reviewed, verified_boundaries = set(), set(), set(), set()
    require(len(events)==report["ordinary"] and len(events)==len(set(events)), "Incorrect terminal receipts")
    for w, outcome in zip(windows, audit["independent_residuals"],strict=True):
        n = w["end"]-w["start"]+1
        references = events[w["start"]-1:w["end"]]
        pending = set()
        for row in outcome["unresolved"]:
            ref, reason = row["event"],row["reason"]
            require(ref in references,"Unresolved evidence is outside its original window")
            if reason=="level_boundary":
                require(ref in boundaries,"Missing evidence for an unreadable boundary")
                verified_boundaries.add(ref)
            if reason in ("model_check_unavailable","awaiting_adjudication"):
                pending.add((ref,"model"))
            if reason!="model_check_unavailable":
                pending.add((ref,"indexed"))
        conflicts = set(outcome["inconsistent"])
        require(all(w[k]==outcome[k] for k in ("start","end","record")) and
                outcome["due"] == 3*n and outcome["violated"] == len(conflicts) and conflicts <= set(references) and
                len(pending)==outcome["inconclusive"] and
                outcome["due"] == sum(outcome[k] for k in ("verified","violated","inconclusive")) and
                all(type(outcome[k]) is int and outcome[k] >= 0 for k in ("verified","violated","inconclusive")),
                "Wrong terminal residual denominator")
        expected = "violated" if conflicts else "inconclusive" if pending else "verified"
        require(outcome["status"]==expected, "Invalid terminal residual status")
        w["terminal_residuals"] = {k:outcome[k] for k in ("due","verified","violated","inconclusive")}
        if audit["status"]=="verified":
            for ref in set(references)-conflicts:
                if (ref,"model") not in pending:
                    model.add(ref)
                if (ref,"indexed") not in pending:
                    indexed.add(ref)
                if ref in model and (ref in indexed or ref in verified_boundaries):
                    reviewed.add(ref)
    require(verified_boundaries==boundaries.keys(), "Terminal report lost a cross-level obligation")
    return dict(independent_model=continuous_prefix(events,model), indexed_readable=continuous_prefix(events,indexed),
                independent_checks=continuous_prefix(events,reviewed))


def delivery_format(commit, computed):
    """Never infer historical column availability from the submitted report."""
    require(re.fullmatch("[0-9a-f]{40}", commit), "Missing delivery producer")
    producer = subprocess.check_output(["git", "cat-file", "blob", commit+":scripts/v21_review_delivery.py"],
                                       cwd=Path(__file__).resolve().parents[1])
    return published_delivery(computed, producer)


def physical_readers(commit, expected_checker):
    """A pre-consumer worker cannot gain first-read credit through a rewritten log header."""
    require(re.fullmatch("[0-9a-f]{40}", commit), "Missing consumer producer")

    def blob(name):
        return subprocess.check_output(["git", "cat-file", "blob", commit+":"+name],
                                       cwd=Path(__file__).resolve().parents[1])

    checker = blob("python/src/tddesc_tools/deep_review.py")
    pressure = blob("python/src/tddesc_tools/execution_pressure.py")
    require(digest(checker) == expected_checker and b"REVIEW_DELIVERY_VERSION = 1\n" in pressure
            and b"REVIEW_OUTCOMES_VERSION = 1\n" in pressure, "Different delivery producer")
    if b"REVIEW_FOLLOWUPS_VERSION = 1\n" in checker:
        return True
    require(digest(blob("scripts/v21_review_delivery.py")) ==
            "d5bc39ec55daef22e7a9adeec9cb9e71c480f96056c18e91acf2070bbf180d28",
            "Unknown pre-consumer delivery protocol")
    return False


def reopen_consumers(public, report, events):
    """Rebuild both physical consumers without altering a frozen producer's receipt."""
    public = Path(public).resolve(strict=True)
    state = original_run_status(public)
    rows, seal = ledger(public, state["introspection_log"], "introspection", "elapsed_seconds")
    head = rows[0]
    require(state.get("launch_identity") == "verified" and state.get("state") in ("FINISHED", "FAILED")
            and seal == report["ledger_sha256"] and
            head["implementation"] == state["implementation_commit"] == report["implementation"] and
            head["build"] == state["solver_source_sha256"] == report["source_sha256"] and
            head["config"] == state["config_sha256"] == report["config"] and
            head["checker"] == report["checker"], "Different review ledger or consumer source")
    supported = physical_readers(head["implementation"], head["checker"])
    actual = audit_delivery(rows, True, outcomes=True, followups=supported, public=public)
    expected = delivery_format(head["implementation"], actual) if supported else dict(actual)
    resets = {"dispatch/"+r["event"] for r in events if not r["action"][0]}
    require(len(resets) == report["resets"] and len(events) == report["ordinary"]+len(resets),
            "Different diagnostic population")
    expected["unread_reset_dispatches"] = [item["attempt"] for item in actual["timeline"]
                                          if item["attempt"] in actual["unread"] and item["obligation"] in resets]
    require(json.dumps(expected, sort_keys=True, allow_nan=False) ==
            json.dumps(report["review_delivery"], sort_keys=True, allow_nan=False),
            "Changed physical consumer, first use or delivery disposition")
    return dict(ledger_sha256=seal, supported=supported, published="consumer_reads" in expected,
                reads=actual.get("consumer_reads"))


def reflection_report(public, terminal=None):
    public = Path(public).resolve()
    state = original_run_status(public)
    frozen = read_public_file(public, "agent.toml")[0]
    cfg = settings(tomllib.loads(frozen.decode()))
    require(state.get("launch_identity")=="verified" and state["state"] in ("FINISHED","FAILED")
            and cfg and cfg == state["introspection"] and digest(frozen)==state["config_sha256"],
            "A sealed original launch with a dedicated reviewer is required")
    rows, identity = ledger(public,state["introspection_log"],"introspection","elapsed_seconds")
    head, end = rows[0], rows[-1]
    commit = state["implementation_commit"]
    require(re.fullmatch("[0-9a-f]{40}",commit) and head["version"]==1 and head["settings"]==cfg
            and head["build"]==state["solver_source_sha256"] and head["implementation"]==commit
            and head["config"]==state["config_sha256"], "Reviewer launch identity mismatch")
    checker = subprocess.check_output(["git","cat-file","blob",commit+":python/src/tddesc_tools/deep_review.py"],
                                      cwd=Path(__file__).resolve().parents[1])
    require(digest(checker)==head["checker"], "Unrecognized reviewer version")
    samples, sample_hash = ledger(public,head["sampler"],"resources-supervisor","elapsed")
    supply = service(rows,cfg)
    snap = live_cognitive_progress(public,verify_receipts=True,include_windows=True)
    require(snap and end["manifest"]==snap["receipt_verification"]["manifest"] and
            end["receipts"]==snap["receipt_verification"]["receipts"] and
            end["ordinary"]==len(snap["confirmed_actions"]), "Invalid final public prefix")
    resource = sampling(samples, cfg["max_gap_seconds"], manifest_order=snap["window_evidence"]["manifest_order"])
    if json.loads(read_public_file(public, "learning/session.json")[0]).get("terminal_timing_version"):
        tail = samples[-1]
        try:
            timing = terminal_timing(public, snap["receipt_verification"]["manifest"])
            names = ("sampling_cpu_ns", "sampling_wall_ns", "closing_cpu_ns", "closing_wall_ns")
            accounting = {key: tail[key] for key in names}
            accounting["observer_cpu_ns"] = end["observer_cpu_ns"]
            if (not timing or timing != tail.get("terminal_timing")
                    or any(type(n) is not int or n < 0 for n in accounting.values())):
                raise ValueError("Inconsistent final timing or monitor accounting")
            resource.update(terminal_timing=timing, monitor=accounting)
        except (OSError, TypeError, ValueError, KeyError) as exc:
            resource.update(reliable=False, terminal_gap=str(exc))
    actions,tasks,sources,revisions = obligations(public,snap)
    ordered = [r["obligation"].split("/",1)[1] for r in rows if r["kind"]=="checked" and
               not r["repeat"] and r["obligation"].startswith("settlement/")]
    followups = b"REVIEW_FOLLOWUPS_VERSION = 1\n" in checker
    routes = route_checks(ordered,sources,{r["obligation"]:r["result"] for r in rows if r["kind"]=="checked"},tasks,
                          followups=followups)
    observed = [{k:v for k,v in r.items() if k not in ("kind","time_ns","elapsed_seconds")}
                for r in rows if r["kind"]=="route"]
    require(all(ref in actions for ref in ordered) and observed==routes,
            "Checkpoint pressure investigation omitted or altered")
    reader = b"from .projection_learning import current_reader" in checker
    results,repeated,counts,backlog,reopened = reconcile(
        rows,tasks,revisions,public,reader=reader,previous_checker=b"obligation_conflict" not in checker)
    windows = check_windows(rows,actions,results,repeated,reader=reader)
    version = bridge_version = None
    trace = PhaseReader(public)
    pressure = b""
    if reader:
        pressure = subprocess.check_output(
            ["git","cat-file","blob",commit+":python/src/tddesc_tools/execution_pressure.py"],
            cwd=Path(__file__).resolve().parents[1])
        require(("review_cadence_version" in head) == (b"REVIEW_CADENCE_VERSION = 1\n" in pressure),
                "Unregistered reviewer cadence")
        version = investigation_version(pressure,rows)
        bridge_version = bridge_contract(pressure)
    computational = computation_windows(public,rows,tasks,results,version,bridge_version,trace,
        settlement_version=1 if b"SETTLEMENT_PROFILE_VERSION = 1\n" in pressure else None) if reader else None
    outcomes = reader and b"REVIEW_OUTCOMES_VERSION = 1\n" in pressure
    delivery = audit_delivery(rows, reader and b"REVIEW_DELIVERY_VERSION = 1\n" in pressure,
                              outcomes=outcomes, followups=followups, public=public)
    if followups and outcomes:
        delivery = delivery_format(commit, delivery)
    if delivery is not None:
        by_window = {item["window"]: item for item in computational}
        for item in computational:
            if item["selected"] is not None:
                item["subsequent_recheck"] = False
        by_manifest = {t["manifest"]: k for k, t in tasks.items() if t and t["kind"] == "window"}
        for hit in delivery["triggered"]:
            key = by_manifest[hit["manifest"]]
            require(by_window[key]["selected"] == hit["obligation"], "Review changed the selected task")
            by_window[key]["subsequent_recheck"] = True
    decision_pressure = audit_pressure(public, rows, actions, tasks,
                                       reader and b"DECISION_PRESSURE_VERSION = 1\n" in pressure,
                                       samples=reader and b"PROGRAM_SAMPLES_VERSION = 1\n" in pressure,
                                       compression=reader and b"COMPRESSION_REVIEW_VERSION = 1\n" in pressure)
    reuse = audit_reuse(public, rows, reader and b"REUSE_ANALYSIS_VERSION = 1\n" in pressure,
                        node_witness=reader and b"REUSE_NODE_WITNESS_VERSION = 1\n" in pressure)
    calls = worker_coverage(public,snap["confirmed_actions"],windows,trace)
    closed = {e for e in actions if "dispatch/"+e in results and "settlement/"+e in results}
    progress = dict(delivered=len(actions),executed=continuous_prefix(actions,closed),
                    independent_model=0,repair_confirmed=None)
    require(end["continuous"]==progress, "The continuous prefix skipped a missing action")
    owners = []
    for r in routes:
        if r["inspect_owners"]:
            outcome = results.get("owners/"+r["event"],{})
            owners.append(dict(step=r["step"],walk_seconds=r["walk_ns"]/1e9,decision_seconds=r["decision_seconds"],
                              **{k:outcome.get(k) for k in ("reachable","repeated_snapshot_uses","next_review")}))
    ok = (state["state"]=="FINISHED" and resource["reliable"] and supply["on_duty"]
          and supply["reported"]=="observed" and
          (backlog["longest_delivery_to_first_reply_seconds"] or 0) <= cfg["catchup_seconds"])
    rechecked = coverage("violated" if k in reopened else results.get(k,{}).get("status","inconclusive")
                         for k in tasks)
    status = rechecked["status"] if ok or rechecked["violated"] else "inconclusive"
    report = dict(version=1,scope="native_dispatch_settlement_window_and_owner_checks",status=status,
                  implementation=commit,source_sha256=head["build"],config=head["config"],checker=head["checker"],host=head["host"],
                  ledger_sha256=identity,sampler_sha256=sample_hash,settings=cfg,
                  through=snap["window_evidence"]["audit_head"],ordinary=len(actions),
                  resets=len(snap["confirmed_resets"]),structural=counts,windows=windows,continuous=progress,
                  sampling=resource, service=supply,backlog=backlog,checkpoint_routes=len(routes),
                  recheck_version=digest(Path(deep_review.__file__).read_bytes()), reopened=reopened,
                  rechecked=rechecked,
                  live_bridge_version=bridge_version, worker_timing=calls,
                  investigation_version=version, computation_windows=computational,
                  owner_checks=owners, detector_calibration="not_established")
    if delivery is not None:
        resets = {"dispatch/"+r["event"] for r in snap["confirmed_resets"]}
        delivery["unread_reset_dispatches"] = [item["attempt"] for item in delivery["timeline"]
                                               if item["attempt"] in delivery["unread"]
                                               and item["obligation"] in resets]
        report["review_delivery"] = delivery
    if reuse is not None:
        report["reuse"] = reuse
    if decision_pressure is not None:
        report["decision_pressure"] = decision_pressure
    if terminal:
        raw = Path(terminal).read_bytes()
        report["receipt_chain_sha256"] = chain_digest(public, snap)
        report["verified_boundaries"] = indexed_boundaries(public,snap["confirmed_actions"])
        terminal_report = json.loads(raw)
        progress.update(bind_terminal(terminal_report,report,windows,actions,report["verified_boundaries"]))
        if "read_generation_health" in terminal_report:
            from scripts.v22_health import identity
            measured = terminal_report["read_generation_health"]
            require(identity(terminal_report["read_generation_comparisons"]) == measured["prices"],
                    "Changed read method comparisons")
            report["read_generation_health"] = identity(measured)
        del terminal_report
        report["terminal_sha256"] = digest(raw)
        if progress["independent_checks"] < len(actions) and status!="violated":
            report["status"] = ("violated" if any(w["terminal_residuals"]["violated"] for w in windows)
                                else "inconclusive")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--terminal",type=Path,help="Existing verified_bounded_launch report for the same run")
    args = parser.parse_args()
    output = args.output.resolve()
    if output.is_relative_to(args.public.resolve().parent) or (args.terminal and output==args.terminal.resolve()):
        parser.error("Write the audit outside the original run and its terminal report")
    report = reflection_report(args.public,args.terminal)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False)+"\n")
    print(report["status"], report["rechecked"], report["continuous"])
    return int(report["status"] not in ("verified","no_opportunity"))


if __name__=="__main__":
    raise SystemExit(main())
