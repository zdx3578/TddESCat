"""Independent audit of the per-action pressure signal and its effect on the review queue."""
from collections import Counter, defaultdict
import json
from pathlib import Path
from statistics import median_low

from scripts.v14_public_prefix import read_public_decision, read_public_file
from tddesc_tools.window_observer import WINDOW_SIZE


def require(test, reason):
    if not test:
        raise ValueError(reason)


def compression_statement(intervals, stage):
    """Independently regroup the producer ledgers by their closing sequence."""
    from scripts.v21_reuse_analysis import check_group
    per_op = defaultdict(list)
    for a, b in intervals:
        if a["stage"] != stage:
            continue
        require(b.get("reuse_version") == 1 and isinstance(b.get("reuse"), dict), "Missing compression interval")
        for op, values in b["reuse"].items():
            counts, _ = check_group(values)
            largest = values["largest"]
            per_op[op].append((counts, largest and dict(largest, close=b["sequence"])))
    rows = {}
    for op, groups in sorted(per_op.items()):
        total = sum((Counter(counts) for counts, _ in groups), Counter())
        peak = max((item for _, item in groups if item), key=lambda v: v["uses"], default=None)
        rows[op] = dict(requests=total["requests"], scopes=total["scopes"], first=total["first"],
                        executed=total["executions"], saved_calls=total["reused"], protected=total["unlicensed"],
                        controls=total["compared"], unknown=total["unbound"], avoidable=total["declined"], largest=peak)
    unresolved = sorted(k for k, row in rows.items() if row["unknown"] > 0)
    opportunities = sorted(k for k, row in rows.items() if row["avoidable"] > 0)
    status = "no_witness_in_scope" if rows else "unmeasured"
    if unresolved:
        status = "unresolved_binding"
    if opportunities:
        status = "eligible_repeated_execution"
    return dict(by_operation=rows, targets=opportunities, unresolved=unresolved, finding=status, saved_ns=None)


def decision_evidence(lines, *, progress=None, compression=False):
    """Rebuild sealed intervals by command. Counters close the preceding stage."""
    phases = ("observation", "ranking", "spatial", "programs", "arbitration", "prediction")
    previous, history, completed = {}, defaultdict(list), {}
    pending = defaultdict(list)
    last_sample = {}
    for line in lines:
        new = json.loads(line)
        generation = new["generation"]
        old = previous.get(generation)
        previous[generation] = new
        sampling = "program_sample" in new
        if not old or old["stage"] not in phases:
            require(not sampling, "Program sample outside decision")
            continue
        if old["stage"] == "observation":
            pending[generation].clear()
            last_sample[generation] = 0
        pending[generation].append((old, new))
        if old["stage"] == new["stage"] == "programs" or sampling:
            require(sampling and progress is not None and old["stage"] == new["stage"] == "programs"
                    and all(old[k] == new[k] for k in ("command", "before")), "Unexpected program sample")
            start = next(p["monotonic_ns"] for p, q in pending[generation] if p["stage"] == "programs")
            ns = new["monotonic_ns"] - start
            require(ns >= max(10**9, 2*last_sample[generation]) and
                    new["program_sample"] == dict(start_ns=start, elapsed_ns=ns), "Changed program sample clock")
            last_sample[generation] = ns
            requests = sum(q["counters"].get("numeric_read_requests", 0) for p, q in pending[generation]
                           if p["stage"] == "programs")
            earlier = history[generation, "programs"]
            slow = bool(earlier and ns > median_low([duration for duration, _ in earlier]))
            large = bool(earlier and requests > median_low([n for _, n in earlier]))
            progress.append(dict(generation=generation, command=old["command"], before=old["before"],
                                 sequence=new["sequence"], elapsed_ns=ns, requests=requests, prior=len(earlier),
                                 time_growth=slow, read_growth=large,
                                 review="inspect_repeated_work" if slow and large else "observe", terminal=False))
            if compression:
                progress[-1]["compression"] = compression_statement(pending[generation], "programs")
        if new["stage"] != "seal":
            continue
        intervals = pending.pop(generation)
        key = (old["command"], old["before"])
        require(all((a["command"], a["before"]) == key for a, b in intervals)
                and tuple(dict.fromkeys(a["stage"] for a, b in intervals)) == phases,
                "Mixed or incomplete decision pressure interval")
        stages = []
        for stage in phases:
            work = Counter()
            ns = 0
            for a, b in intervals:
                if a["stage"] == stage:
                    ns += b["monotonic_ns"] - a["monotonic_ns"]
                    work.update(b["counters"])
            readings = history[generation, stage]
            prior_ns = median_low([t for t, _ in readings]) if readings else None
            prior_reads = median_low([n for _, n in readings]) if readings else None
            r = dict(stage=stage, ns=ns, requests=work["numeric_read_requests"], prior=len(readings),
                     median_ns=prior_ns, median_requests=prior_reads)
            if stage == "programs":
                body = work["program_root_rankings_computed"]
                hits = work["program_root_rankings_reused"]
                initial = work["program_root_numeric_requests"]
                require(body in (0, 1) and (body or not (hits or initial)) and initial <= r["requests"]
                        and hits * initial == work["program_root_numeric_requests_skipped"],
                        "Unsupported reuse count or read charge")
                r["root"] = dict(computed=body, reused=hits, reads=initial, skipped=hits * initial, saved_ns=None,
                                 cursor_dependent=work["program_root_cursor_dependent"],
                                 projected=work["program_projected_rankings"])
                fields = {"program_private_rankings", "program_menu_ids", "program_ranked_ids", "program_excluded_ids"}
                if fields.intersection(work):
                    runs, total, omitted = work["program_private_rankings"], work["program_menu_ids"], work["program_excluded_ids"]
                    require(fields <= work.keys() and all(type(work[k]) is int and work[k] >= 0 for k in fields)
                            and runs >= max(1, r["root"]["projected"] + r["root"]["cursor_dependent"])
                            and total - omitted == work["program_ranked_ids"], "Unsupported private program demand")
                    r["root"]["demand"] = dict(calls=runs, available_ids=total, evaluated_ids=total-omitted,
                                                excluded_ids=omitted)
            names = {"goal_inputs", "goal_inputs_satisfied", "goal_producer_applications",
                     "goal_producer_evaluations", "goal_producer_numeric_requests", "goal_producer_numeric_requests_skipped"}
            if names.intersection(work) or any(k.startswith("goal_filter_") for k in work):
                uses, runs = work["goal_producer_applications"], work["goal_producer_evaluations"]
                inputs, done = work["goal_inputs"], work["goal_inputs_satisfied"]
                charged, skipped = work["goal_producer_numeric_requests"], work["goal_producer_numeric_requests_skipped"]
                remaining = r["requests"] - r.get("root", {}).get("reads", 0)
                require(all(type(work[k]) is int and work[k] >= 0 for k in names)
                        and 0 < inputs and done <= inputs and charged <= remaining
                        and (0 < runs <= uses and inputs > done or not (uses or runs or charged))
                        and (not skipped or charged and uses > runs), "Impossible goal producer demand")
                r["goal_producers"] = dict(inputs=inputs, satisfied=done, uses=uses, calls=runs, reads=charged,
                                           skipped=skipped, saved_ns=None)
                screen = {"goal_filter_rules", "goal_filter_excluded", "goal_filter_pairs", "goal_filter_retained"}
                if screen.intersection(work):
                    nr, reject = work["goal_filter_rules"], work["goal_filter_excluded"]
                    total, keep = work["goal_filter_pairs"], work["goal_filter_retained"]
                    require(screen <= work.keys() and all(type(work[k]) is int and work[k] >= 0 for k in screen)
                            and reject <= nr <= total and total - keep >= reject and total <= nr * (inputs - done)
                            and (nr > reject and keep >= nr - reject or nr == reject and not (keep or uses)),
                            "Invalid goal support before click expansion")
                    r["goal_producers"]["support"] = dict(rules=nr, excluded=reject, pairs=total, retained=keep)
            if compression:
                r["compression"] = compression_statement(intervals, stage)
            readings.append((ns, r["requests"]))
            stages.append(r)
        target = None
        for r in stages:
            r["dominant"] = r["ns"] > sum(s["ns"] for s in stages if s is not r)
            r["concentrated"] = r["requests"] > sum(s["requests"] for s in stages if s is not r)
            r["time_growth"] = bool(r["dominant"] and r["prior"] and r["ns"] > r["median_ns"])
            r["read_growth"] = bool(r["concentrated"] and r["prior"] and r["requests"] > r["median_requests"])
            if r["time_growth"] and r["read_growth"]:
                target = r["stage"]
        completed[key] = dict(generation=generation, seal=new["sequence"], stages=stages,
                              elapsed_ns=sum(r["ns"] for r in stages), requests=sum(r["requests"] for r in stages),
                              focus=target)
        if compression:
            completed[key]["opportunities"] = [[r["stage"], op] for r in stages for op in r["compression"]["targets"]]
    return completed


def audit_pressure(public, ledger, actions, tasks, enabled, *, samples=False, compression=False):
    require((enabled and type(ledger[0].get("compression_review_version")) is int
             and ledger[0]["compression_review_version"] == 1) if compression else
            "compression_review_version" not in ledger[0], "Missing or unexpected compression review")
    partial = [{k:v for k,v in row.items() if k not in ("kind", "time_ns", "elapsed_seconds")}
               for row in ledger if row["kind"] == "program_progress"]
    require((enabled and ledger[0].get("program_samples_version") == 1) if samples else
            ("program_samples_version" not in ledger[0] and not partial), "Unknown program sampling version")
    observed = [row for row in ledger if row["kind"] == "decision_pressure"]
    queued = [row["obligation"] for row in ledger if row["kind"] == "priority_recheck"]
    if not enabled:
        require(not observed and not queued and "decision_pressure_version" not in ledger[0],
                "Unexpected per-action pressure report")
        return None
    require(ledger[0].get("decision_pressure_version") == 1 and len(observed) == len(actions),
            "Missing per-action pressure review")
    lines = read_public_file(Path(public), "learning/execution.jsonl")[0].splitlines() if actions or samples else ()
    expected_progress = []
    sealed = decision_evidence(lines, progress=expected_progress if samples else None, compression=compression)
    require(json.dumps(expected_progress, sort_keys=True) == json.dumps(partial, sort_keys=True),
            "Missing or changed mid-decision review")
    probes = None
    selected = set()
    reports = []
    due = set()
    for step, (ref, row) in enumerate(zip(actions, observed, strict=True), 1):
        key = "dispatch/" + ref
        before = tasks[key]["previous"]
        command = ref.rsplit("-", 1)[1]
        profile = sealed.get((command, before))
        require(row["version"] == 1 and (row["event"], row["command"], row["before"]) == (ref, command, before)
                and json.dumps(row["profile"], sort_keys=True) == json.dumps(profile, sort_keys=True),
                "Changed stage costs, priority input or decision binding")
        if not profile:
            if probes is None:
                probes = {(r["command"], r["before"]) for r in map(json.loads, lines) if r["stage"] == "probe_checkpoint"}
            decision = read_public_decision(public, command + ".json")
            require((command, before) in probes and (decision["command_id"], decision["before_ref"]) == (command, before)
                    and set(decision["timing_seconds"]) == {"observation"},
                    "Measured dispatch lost its decision intervals")
        stage = profile and profile["focus"]
        window = (step - 1) // WINDOW_SIZE
        scopes = [(window, stage)] if stage is not None else []
        if profile and compression:
            scopes.extend((window, stage_name, op) for stage_name, op in profile["opportunities"])
        promote = any(scope not in selected for scope in scopes)
        require(row["priority"] == (key if promote else None), "Unexpected pressure priority")
        if promote:
            selected.update(scopes)
            due.add(key)
        reports.append(dict(step=step, event=ref, measured=bool(profile), focus=stage, priority=promote,
                            scope="ordinary" if profile else "isolated_probe",
                            program=profile and profile["stages"][3]))
        if compression:
            reports[-1]["opportunities"] = profile and profile["opportunities"]
    expected = [r["obligation"] for r in ledger if r["kind"] == "checked" and not r["repeat"]
                and not r["superseded"] and r["obligation"] in due]
    require(expected == queued and set(expected) == due, "Dropped or invented pressure recheck")
    repeats = {r["obligation"] for r in ledger if r["kind"] == "checked" and r["repeat"] and not r["superseded"]}
    report = dict(actions=reports, prioritized=len(due), rechecked=len(due & repeats))
    if samples:
        report["progress"] = expected_progress
    return report
