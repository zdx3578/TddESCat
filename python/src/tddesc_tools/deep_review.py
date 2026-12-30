"""Read-only inspections of sealed public records, shared by live and terminal reviewers."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from .resource_watch import query_metrics
from .window_observer import WINDOW_SIZE, window_identity


def coverage(statuses):
    counts = Counter(statuses)
    if counts.keys() - {"verified", "violated", "inconclusive"}:
        raise ValueError("Invalid inspection outcome")
    due = counts.total()
    return dict(due=due, verified=counts["verified"], violated=counts["violated"],
                inconclusive=counts["inconclusive"],
                decidable=(due-counts["inconclusive"])/due if due else None,
                status="violated" if counts["violated"] else "inconclusive" if counts["inconclusive"]
                else "verified" if due else "no_opportunity")


def residual_coverage(events, comparison):
    """One final model and one indexed observation per action. Keep both unknown and error."""
    pending = {(r["event"], "final" if r["reason"] == "model_check_unavailable" else "indexed")
               for r in comparison["unresolved_residuals"]}
    for row in comparison["unresolved_residuals"]:
        if row["reason"] == "awaiting_adjudication":
            pending.add((row["event"], "final"))
    # A final/indexed mismatch may not identify its phase. Track it as a
    # separate per-action integrity obligation instead of erasing any gap.
    bad = {event for field in ("missed_residuals", "false_residual_reports", "duplicate_residual_reports")
           for event, _ in comparison[field]}
    if not bad <= set(events) or not {e for e, _ in pending} <= set(events):
        raise ValueError("Residual checks escaped the reviewed window")
    results = [("inconclusive" if (e, phase) in pending else "verified")
               for e in events for phase in ("indexed", "final")]
    results.extend("violated" if e in bad else "verified" for e in events)
    return dict(coverage(results), unresolved=[dict(event=r["event"], reason=r["reason"])
                                               for r in comparison["unresolved_residuals"]],
                inconsistent=sorted(bad), eligible=comparison["eligible_residuals"],
                detected=comparison["detected_residuals"])


def _event(public, ref):
    from scripts.check_v13_process import check_receipt_command
    from scripts.v14_public_prefix import check_event_names, confirmed_public_response, read_public_file

    event = json.loads(read_public_file(public, Path("events") / (ref+".json"))[0])
    check_event_names(event)
    if event["event_id"] != ref:
        raise ValueError("Receipt identity mismatch")
    command = json.loads(read_public_file(public, Path("commands") / (event["command_ref"]+".json"))[0])
    check_receipt_command(command, event, event["version_refs"]["game"], allow_sent=True)
    return event, command, confirmed_public_response(public, event, command)


def inspect_dispatch(public, task):
    from scripts.check_v13_process import check_dispatch_seal

    event, command, _ = _event(public, task["event"])
    if event["before_ref"] != task["previous"]:
        raise ValueError("Receipt lost its predecessor")
    action = event["action"]
    details = dict(action=action, command=event["command_ref"], response=event["response_blob"])
    if action["id"]:
        prior, _, prior_frame = _event(public, event["before_ref"])
        if (action["id"] not in prior_frame["available_actions"] or not event.get("dispatch")
                or prior["sequence"] >= event["sequence"]):
            raise ValueError("Ordinary command lacks a legal frozen action")
        check_dispatch_seal(public, event, command, (prior, prior_frame))
        details.update(available=prior_frame["available_actions"], before=event["before_ref"],
                       before_frame=event["dispatch"]["before_frame_sha256"])
    return details


def inspect_settlement(public, task):
    from scripts.v14_public_prefix import public_blob, read_public_file

    manifest = json.loads(public_blob(public, task["manifest"]))
    event, command, _ = _event(public, task["event"])
    closed = [r for r in manifest["cognitive_progress"]["closed"] if r["event"] == task["event"]]
    if len(closed) != 1 or command["completion"] != "confirmed":
        raise ValueError("Missing or repeated verdict for a confirmed action")
    proof = json.loads(public_blob(public, closed[0]["proof"]))
    seal = event["dispatch"]["decision_sha256"]
    name = event["command_ref"] + ".json"
    decision_raw = read_public_file(public, Path("decisions") / name)[0]
    check_raw = read_public_file(public, Path("checks") / name)[0]
    if (proof["event"] != task["event"] or proof["verdict"] != closed[0]["verdict"]
            or proof["check"] != sha256(check_raw).hexdigest()
            or proof["decision"] != seal or sha256(decision_raw).hexdigest() != seal):
        raise ValueError("Settlement changed the frozen decision, verdict or evidence")
    from scripts.v22_ranking_attempts import expand_ranking_attempts
    check, decision = json.loads(check_raw), expand_ranking_attempts(json.loads(decision_raw))
    if check["event_ref"] != event["event_id"]:
        raise ValueError("Settlement changed its receipt")
    metrics = query_metrics(decision)
    verdicts = check.get("effect_query_checks", [])
    if isinstance(verdicts, dict):
        if (verdicts["decision_sha256"] != seal or verdicts["count"] != len(verdicts["slots"])
                or any(type(n) is not int or not 1 <= n <= len(verdicts["templates"]) for n in verdicts["slots"])):
            raise ValueError("Invalid verdict projection or decision reference")
        answers = (verdicts["templates"][n-1] for n in verdicts["slots"])
    else:
        answers = verdicts
    statuses = Counter(row["status"] for row in answers)
    if statuses.total() != metrics["action.queries"]:
        raise ValueError("Declaration and verdict counts differ")
    from .obligation_learning import obligation_conflict
    conflict = obligation_conflict(decision, check)
    growth = {}
    if decision.get("count_branch_demand_version") == 1:
        from .generation_diagnosis import inspect_growth
        growth["generation"] = inspect_growth(decision, check, manifest["changes"], metrics["action.queries"])
    return dict(check=proof["check"], verdict=proof["verdict"], proof=closed[0]["proof"],
                reported_answers=dict(statuses), queries=metrics["action.queries"], **growth,
                decision_seconds=decision.get("decision_seconds"),
                aliases=metrics.get("ranking.projection.aliases.rows"),
                bodies=metrics.get("ranking.projection.bodies.rows"),
                **(dict(status="violated", obligation_conflict=conflict) if conflict else {}))


def inspect_window(public, task):
    from scripts.v14_public_diagnosis_audit import phase_observation_mismatches, window_residual_comparison
    from scripts.v14_public_prefix import public_blob, window_public_observation

    head = json.loads(public_blob(public, task["manifest"]))
    record = head["self_diagnosis"]["record"]
    body = json.loads(public_blob(public, record))
    events = task["events"]
    start, end = task["start"], task["end"]
    expected_id = window_identity(body["game"], events[0], events[-1])
    progress = head["cognitive_progress"]
    if (body["id"] != expected_id or body["first_event"] != events[0] or body["last_event"] != events[-1]
            or (body["start_step"], body["end_step"]) != (start, end)
            or not 0 < len(events) == end - start + 1 <= WINDOW_SIZE
            or head["event"] != body["raw_cutoff"] or head["parent"] != body["parent"]
            or body["phase"] != head["changes"]["phase"] or body["source_sequence"] != head["sequence"]
            or body["cognition"] != {k: progress[k] for k in ("confirmed", "completed", "counts", "open")}
            or progress["counts"]["N"] != end
            or [item["event"] for item in body["interventions"]] != events):
        raise ValueError("Diagnosis differs from the sealed ordinary-action window")
    rows = {row["event"]: row for row in body["interventions"]}
    # Two roles, one immutable public receipt. The learned program must
    # restore both source positions, even when an event serves both roles.
    from .projection_learning import current_reader
    reader = current_reader()
    requests = ((source, ref, role) for ref in events for role, source in
                (("current", ref), ("previous", rows[ref]["before"])))
    decoded = reader.apply(requests, lambda key: _event(public, key), generation=task["manifest"])
    actions = []
    for ref in events:
        (event, _, response), owner, role = next(decoded)
        (predecessor, _, prior), origin, prior_role = next(decoded)
        if (owner != ref or origin != ref or role != "current" or prior_role != "previous"
                or event["event_id"] != ref or predecessor["event_id"] != event["before_ref"]):
            reader.revoke("role_placement")
            raise ValueError("Shared observation changed the original request")
        observed = window_public_observation(event, response, prior, include_residuals=True)
        row = rows[ref]
        if (row["response"] != event["response_blob"] or row["command"] != event["command_ref"]
                or row["before"] != event["before_ref"] or row["action"] != event["action"]):
            raise ValueError("Window changed its command or receipt")
        actions.append(dict(event=ref, receipt=dict(public=observed)))
    adjudicated = set(events) - progress["open"].keys()
    checks = window_residual_comparison(rows, actions, adjudicated, indexed_contract=not body["frozen"])
    mismatches = phase_observation_mismatches(rows, actions)
    residuals = residual_coverage(events, checks)
    status = ("violated" if mismatches or residuals["violated"] else "inconclusive"
              if len(adjudicated) != len(events) or body["phase"] != "settled" else "verified")
    return dict(status=status, record=record, phase=body["phase"], phase_mismatches=mismatches,
                reader=dict(version=reader.version, **reader.stats),
                pending_adjudication=sorted(set(events)-adjudicated), residuals=residuals,
                pending_requests=len(body.get("pending_requests", ())))


REVIEW_FOLLOWUPS_VERSION = 1


def inspect_owners(public, task):
    """Visit a selected expensive source snapshot, never the whole history."""
    from scripts.v14_public_prefix import public_blob
    from scripts.v19_checkpoint_pressure import answer_pressure

    manifest = json.loads(public_blob(public, task["manifest"]))
    if manifest["event"] != task["event"] or manifest["changes"]["phase"] != "source_semantics":
        raise ValueError("Checkpoint investigation changed its cause")
    report = answer_pressure(manifest, lambda digest: public_blob(public, digest),
                             followup=task.get("followups") == REVIEW_FOLLOWUPS_VERSION)
    return dict(report, next_review="factor_repeated_answers" if report["dominant_repeated_answers"]
                else "trace_owners_of_dominant_node_type")


def inspect(public, task):
    """No dispatch capability. Distinguish missing evidence from a contract violation."""
    function = {"dispatch": inspect_dispatch, "settlement": inspect_settlement, "window": inspect_window,
                "owners": inspect_owners}[task["kind"]]
    try:
        return {"status": "verified", **function(public, task)}
    except (OSError, KeyError, ImportError) as exc:
        return dict(status="inconclusive", reason=type(exc).__name__, detail=str(exc))
    except (ValueError, AssertionError, IndexError, TypeError) as exc:
        return dict(status="violated", reason=type(exc).__name__, detail=str(exc))


def review_ledger(rows, report):
    """Reconstruct due actions from independent receipts, never from reviewer output."""
    start = next(rows)
    run = report["supervision"]
    if (start["kind"] != "start" or start["version"] != 1 or start["config"] != run["config_sha256"]
            or start["build"] != run["solver_source_sha256"] or start["implementation"] != run["implementation_commit"]
            or start["settings"] != run["introspection"]):
        raise ValueError("Review belongs to another launch")
    expected = {"dispatch/"+r["event"]: r for r in report["confirmed_resets"]}
    residuals = []
    for window in report["windows"]:
        actions = window["actions"]
        events = [r["event"] for r in actions]
        for action in actions:
            for key in ("dispatch/", "settlement/"):
                expected[key+action["event"]] = action
        diagnosis = window.get("runtime_diagnosis") or {}
        revisions = diagnosis.get("revisions") or []
        revision = revisions[-1] if revisions else {}
        key = f"window/{window['start']}/{window['end']}"
        expected[key] = dict(record=revision.get("record"), events=events)
        if revision:
            residuals.append(dict(start=window["start"], end=window["end"], record=revision["record"],
                                  **residual_coverage(events, revision)))
    receipts, tasks = {}, {}
    duplicates, conflicts, attempts, workers = set(), set(), set(), set()
    latest = {}
    for row in rows:
        kind = row["kind"]
        if latest.get("kind") == "end":
            raise ValueError("Unexpected output after supervisor closure")
        latest = row
        key = row.get("obligation")
        if kind == "ready":
            workers.add(row["pid"])
        elif kind == "due":
            if key in tasks:
                duplicates.add(key)
            tasks[key] = row["source"]
        elif kind == "revision":
            if row["previous"] != tasks.pop(key) or not key.startswith("window/"):
                conflicts.add(key)
            receipts.pop(key, None)
        elif kind == "checked":
            if row["attempt"] in attempts:
                duplicates.add(key)
            attempts.add(row["attempt"])
            if row["pid"] not in workers or key not in tasks:
                conflicts.add(key)
                continue
            if row["superseded"]:
                continue
            result = row["result"]
            if key in receipts and not row["repeat"]:
                duplicates.add(key)
            if key in receipts and receipts[key] != result and receipts[key]["status"] != "inconclusive":
                conflicts.add(key)
            receipts[key] = result
        elif kind == "conflict":
            conflicts.add(key)
    for key, evidence in expected.items():
        if key not in receipts:
            continue
        result, source = receipts[key], tasks[key]
        if result["status"] != "verified":
            continue
        if key.startswith("window/"):
            if (source["events"] != evidence["events"] or not evidence["record"]
                    or result["record"] != evidence["record"]):
                conflicts.add(key)
        elif (source["event"] != evidence["event"]
              or key.startswith("dispatch/") and (result["response"] != evidence["response"]
                                                  or result["command"] != evidence["command"])
              or key.startswith("settlement/") and result["check"] != evidence["receipt"]["check_sha256"]):
            conflicts.add(key)
    extras = {k for k in tasks.keys()-expected.keys() if not k.startswith("owners/")}
    missing = expected.keys()-receipts.keys()
    health = coverage("violated" if k in duplicates | conflicts else
                      receipts.get(k, {}).get("status", "inconclusive") for k in expected)
    closed = latest.get("kind") == "end"
    summary_match = (closed and latest["manifest"] == report["audited_head"]["manifest"]
                     and latest["ordinary"] == report["confirmed_ordinary"]
                     and latest["unique_outputs"] == len(receipts)
                     and latest["physical_attempts"] == len(attempts))
    status = ("violated" if conflicts or duplicates or extras or health["violated"] else
              "inconclusive" if not summary_match or missing or latest["checker"] != "observed"
              or health["inconclusive"] or not health["due"] else "verified")
    return dict(status=status, scope="live_dispatch_settlement_and_window_structure", structural_checks=health,
                missing=sorted(missing), conflicting=sorted(conflicts), extra=sorted(extras),
                duplicates=sorted(duplicates), physical_replies=len(attempts), workers=len(workers),
                ledger_closed=closed, summary_match=summary_match, checker_version=start["checker"],
                sampler=start["sampler"], independent_residuals=residuals,
                residual_scope="a final model response and an indexed observation per event plus report integrity")


def terminal_review(public, report):
    """Attach a new independent judgement, retaining gaps in the original runtime record."""
    import re
    import tomllib
    from scripts.v14_public_prefix import read_public_file

    state = report["supervision"]
    settings = tomllib.loads(read_public_file(public, "agent.toml")[0].decode()).get("introspection")
    if settings != state.get("introspection"):
        raise ValueError("Introspection differs from the sealed launch settings")
    if settings is None:
        return None
    grade = public.parent / "grade"
    name = state.get("introspection_log")
    if not re.fullmatch(r"introspection-[a-f0-9]{32}\.jsonl", name or ""):
        return dict(status="inconclusive", reason="missing_review_log")
    try:
        raw = read_public_file(grade, name)[0]
        result = review_ledger((json.loads(line) for line in raw.splitlines()), report)
        result.update(log=name, sha256=sha256(raw).hexdigest())
        sampler = result["sampler"]
        if not re.fullmatch(r"resources-supervisor-[a-f0-9]{32}\.jsonl", sampler or ""):
            raise ValueError("Missing original sampler")
        evidence = read_public_file(grade, sampler)[0]
        sequence = (json.loads(line) for line in evidence.splitlines())
        first = next(sequence)
        last = first
        previous = first["elapsed"]
        samples = 0
        gap = 0
        for last in sequence:
            if last["kind"] == "sample":
                samples += 1
                gap = max(gap, last["elapsed"] - previous)
                previous = last["elapsed"]
        gap = max(gap, last["elapsed"]-previous)
        reliable = (first["kind"] == "start" and last["kind"] == "end"
                    and samples == last["samples"] > 0 and gap <= settings["max_gap_seconds"]
                    and last["coverage"]["status"] == "observed")
        result["sample_check"] = dict(samples=samples, max_gap_seconds=gap, reliable=reliable,
                                      sha256=sha256(evidence).hexdigest())
        if not reliable and result["status"] != "violated":
            result.update(status="inconclusive")
        return result
    except (OSError, ValueError, TypeError, KeyError, StopIteration) as error:
        return dict(status="inconclusive", log=name, reason=f"{type(error).__name__}: {error}")
