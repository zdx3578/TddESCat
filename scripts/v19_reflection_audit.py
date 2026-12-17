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
from tddesc_tools.deep_review import coverage, inspect
from tddesc_tools.resource_watch import checkpoint_reviews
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


def sampling(rows, max_gap):
    start, end = rows[0], rows[-1]
    require(start["role"] == "supervisor" and start["max_gap_seconds"] == max_gap, "Changed sampling contract")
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
                and not any("sampler" in r.get("unavailable", ()) for r in rows))
    return dict(samples=len(samples), max_gap_seconds=gap, reliable=reliable, partial_samples=dict(missing),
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
    costs = defaultdict(lambda: [0,0.,0.])
    for row in rows:
        kind, pid = row["kind"], row.get("pid")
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
            pulses.append(row)
        elif kind == "checked":
            require(pid in ready and row["attempt"] not in attempts and
                    1 <= row["attempt"] <= last["physical_attempts"], "Unbound physical review")
            require(all(isfinite(row[k]) and row[k] >= 0 for k in ("cpu","elapsed","latency_seconds")),
                    "Invalid physical review cost")
            attempts.add(row["attempt"])
            replies.append(row)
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
                 and last["checker"] == "observed" and not last["last_error"]
                 and last["close_wait_seconds"] is not None and 0 <= last["close_wait_seconds"] <= cfg["catchup_seconds"])
    return dict(on_duty=available, workers=peak, failures=len(gaps), heartbeat_count=len(pulses),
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


def route_checks(actions, sources, results, tasks):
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
        routes.append(dict(event=ref, targets=targets,inspect_owners=use,decision_seconds=seconds,**info))
    return routes
