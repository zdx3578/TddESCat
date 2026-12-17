"""Report the finite decision domains already reconstructed by the independent audit."""

from collections import Counter

from tests.bench.v14_computation_process import action_key
from tests.bench.v14_numeric_process import digest


def window_request_report(windows):
    """Link a verified promotion to its own later feedback, once per request.

    An intervention-wide construction count cannot certify that a specific
    request yielded a new construction. Only attribute the selected slice.
    """
    promoted = {}
    totals = Counter()
    rows = []
    for w in windows:
        runtime = w.get("runtime_diagnosis") or {}
        for revision in runtime.get("revisions", []):
            schedule = revision.get("scheduling")
            if schedule is None:
                continue
            record = revision["record"]
            pending = {p["id"]: p for p in schedule["pending"]}
            if len(pending) != len(schedule["pending"]):
                raise ValueError("A request has multiple positions")
            for response in schedule["settled"]:
                key = response["id"]
                if key in pending:
                    raise ValueError("A consumed request is still scheduled")
                totals[response["owner"]] += 1
                if key in promoted:
                    held = promoted[key]
                    if (held["window"] != response["window"] or response["owner"] != "construction"
                            or "feedback" in held or not response.get("event")):
                        raise ValueError("Promotion feedback is missing, duplicated or out of scope")
                    held.update(feedback=response, recorded_by=record)
            for key in schedule["promoted"]:
                offer = pending.get(key)
                if not offer or offer["owner"] != "construction" or offer["window"] != runtime["id"]:
                    raise ValueError("Promotion has no pending local construction request")
                held = promoted.setdefault(key, dict(offer, issued_by=record))
                if "feedback" in held or held["window"] != offer["window"]:
                    raise ValueError("A promotion was reissued after settlement or outside its window")
            rows.append(dict(start=w["start"], end=w["end"], record=record, **schedule))
    if not rows:
        return None
    observed = [r["feedback"] for r in promoted.values() if "feedback" in r]
    selected = [r for r in observed if r["status"] in ("construction_slice_reordered", "ordinary_slice_already_due")]
    # The independently reconstructed queue establishes opportunity. A
    # summary saying "reordered" alone cannot establish its denominator.
    due = {}
    for w in windows:
        for read in (w.get("runtime_diagnosis") or {}).get("consumers", ()):
            key = read.get("id")
            if key not in promoted or read.get("owner", "construction") != "construction":
                continue
            if read.get("status") not in ("ordinary_slice_already_due", "construction_slice_reordered"):
                continue
            if not read.get("candidates") or read.get("selected") not in read["candidates"]:
                continue
            if key in due or read.get("window") != promoted[key]["window"] or not read.get("event"):
                raise ValueError("Duplicate or out-of-scope promotion opportunity")
            due[key] = read
    returned = applied = 0
    for key, read in due.items():
        response = promoted[key].get("feedback")
        if response is None:
            continue
        if any(response[k] != read[k] for k in ("status", "event", "window")):
            raise ValueError("Promotion returned a different opportunity")
        returned += 1
        applied += read["status"] == "construction_slice_reordered"
    return dict(revisions=rows, settled_by_owner=dict(totals), promotions=list(promoted.values()),
                unique_promoted=len(promoted), reported_back=len(observed), selected_slices=len(selected),
                changed_slices=sum(r["status"] == "construction_slice_reordered" for r in selected),
                promotion_completion=returned / len(due) if due else None,
                due_with_opportunity=len(due), awaiting_feedback=len(due)-returned,
                no_verified_opportunity=len(promoted)-len(due),
                adopted=applied, awaiting_matched_comparison=applied, improvement_rate=None,
                opportunity_events={k: v["event"] for k, v in due.items()})


def retry_priority_comparison(arb):
    """Remove only the repeat exemption. Keep offers, ready set and service index frozen."""
    from tests.bench.check_real_public import frozen_history_priority, frozen_offer_ranking

    offered = [p for p in arb["candidates"] if p["ready"]]
    ranked = set(arb["ranking_ready"])
    priority = frozen_history_priority(arb)

    def pick(selected, *, original=False):
        return frozen_offer_ranking(offered, ranked, arb["service_index"], priority=selected, compatible=True,
                                    arbitration=arb, check_report=original)[0]

    leader = pick(priority, original=True)
    if leader != arb["choice"] or arb["service_vote_version"] != 1:
        raise ValueError("The original retry ranking changed")
    active = set(arb.get("visual_continuations") or arb["spatial_starts"])
    commands = [p["action"] for p in offered if p["question"] in active]
    exempt = [p["contact_retry"]["before"] for p in offered
              if p["question"] in active and "contact_retry" in p]
    conflicts = [p["question"] for p in offered if p["source"] == "repeat_confirmation"
                 and p["question"] in ranked and p["action"] not in commands and
                 any(p["subject"] == [e, "reproduce_response", "sequential"] for e in exempt)]
    # Other duties, including visual continuations in the protected service
    # tiers, are never removed. Only the explicit priority can change.
    changed = bool(conflicts and active == priority)
    other = pick(set()) if changed else leader
    return dict(scope="priority_only", candidates=len(offered), ranked=len(ranked), conflicts=conflicts,
                removed=changed, actual=leader["action"], actual_question=leader["question"],
                alternative=other["action"], alternative_question=other["question"],
                command_changed=other["action"] != leader["action"])


def contact_use(decision, check, event, *, prior=None, response=None):
    """Use only after checked_contact_candidates has reconstructed the complete training relation."""
    arb = decision.get("task_arbitration") or {}
    model = decision.get("contact_candidate")
    if arb.get("spatial_start_version") != 4 or not model:
        return None
    trial = model["contact_trial"]
    conditions = model["contact"]["conditions"]
    offer, = [p for p in arb["candidates"] if p["source"] == "spatial" and p["reason"] == model["reason"]]
    paid = offer["question"] in arb["served"]
    retry = offer.get("contact_retry")
    actual = check.get("spatial_feedback") if paid else None
    if paid and (event["action"] != offer["action"] or decision.get("spatial_experiment") != model or
                 actual and actual["event"] != event["event_id"]):
        raise ValueError("Contact is not attached to the paid intervention")
    endpoint = paid and model["executes_contact"]
    sample = (check.get("contact_feedback") or {}) if endpoint else {}
    observed = actual.get("first_landing") if actual else None
    result = dict(binding=trial["binding"], point=model["frontier"], terminal=trial["terminal"],
                  signature=conditions["signature"], event=event["event_id"], action=event["action"],
                  paid=paid, endpoint=endpoint, destination=model["destination"], first_landing=observed,
                  matched=None if observed is None else observed == model["destination"],
                  outcome=sample.get("outcome"), selected_at=model["contact"]["selected_at"])
    if prior is not None and response is not None:
        before = event["before_ref"]
        origin = model["role"]
        terminal_from = origin if model["executes_contact"] else model["terminal_contact_step"]["from"]
        if sample and (sample["event"] != event["event_id"] or sample["before"] != before
                       or sample["point"] != result["point"] or sample["origin"] != origin
                       or sample["action"] != trial["terminal"] or sample["role"] != trial["role"]
                       or sample["context"] != model["contact"]["context"]
                       or sample["site"]["value"] != model["contact"]["site"]["value"]
                       or sample["site"]["field"] != model["contact"]["site"]["field"]
                       or sample["field"] != model["contact"]["field"]):
            raise ValueError("Contact result belongs to another intervention or visual binding")
        result.update(before=before, origin=origin, current=trial["current"], terminal_from=terminal_from,
                      after=actual.get("after") if actual else None, level=prior["levels_completed"],
                      level_after=response["levels_completed"])
        # A terminal action refreshes its contact plan at the confirmed site.
        # Keep both selection identities. Only the sealed visual continuation
        # may bridge the change, never a coincidentally equal action or point.
        if paid:
            confirmation = check.get("visual_preparation_confirmation")
            if confirmation is not None:
                result["prepared"] = digest(confirmation)
            label = "visual_terminal_continuation" if endpoint else "visual_continuation"
            link = model.get(label)
            if link is not None:
                previous, step = link["previous"], link["next"]
                if (link != offer.get(label) or previous["event"] != before or previous["next"] != step
                        or step["action"] != event["action"] or step["before"] != origin
                        or step["landing"] != model["destination"] or step["prepares"] == endpoint
                        or previous["landing"] != origin or previous["frontier"] != model["frontier"]):
                    raise ValueError("Contact continuation changed its frozen next step")
                if offer["ready"] and arb["choice"]["question"] == offer["question"]:
                    result["continued"] = digest(previous)
    if retry:
        rows = [r for r in conditions["occurrences"] if r["event"] in retry["sources"]]
        if (not rows or sorted(r["event"] for r in rows) != retry["sources"] or
                retry["binding"] != result["binding"] or retry["current"] != result["signature"] or
                any(r["admitted"] or r["signature"] == retry["current"] or
                    r["binding"] != retry["binding"] for r in rows)):
            raise ValueError("Retry lost a failed binding or the changed condition")
        result.update(rejections=[dict(event=r["event"], signature=r["signature"]) for r in rows],
                      priority=retry_priority_comparison(arb))
    return result


def follow_contact_retries(events, contacts):
    """Follow one paid launch across its contiguous, independently checked receipts."""
    results = []
    path = start = last = None
    fixed = ("binding", "point", "terminal", "terminal_from", "signature", "level")
    linked = False
    for step, ref in enumerate(events, 1):
        c = contacts.get(ref)
        if path is not None:
            linked = bool(linked and c and c.get("continued") and c["continued"] == last.get("prepared"))
            refreshed = bool(linked and c["endpoint"] and "priority" not in c and c["selected_at"] == c["before"])
        if path is not None and (not c or not c["paid"] or not c.get("current") or
                                 (c["selected_at"] != start["selected_at"] and not refreshed) or
                                 c["before"] != last["event"] or c["origin"] != last["after"] or
                                 any(c[k] != start[k] for k in fixed)):
            path.update(status="interrupted", stopped_at=step)
            path = None
        if c and "priority" in c and c["paid"] and "before" in c:
            if path is not None or c["before"] != c["selected_at"] or not c["current"] or not c.get("rejections"):
                raise ValueError("Retry launch is not a new paid condition")
            start = c
            linked = bool(c.get("prepared"))
            path = dict(start=step, event=ref, binding=c["binding"], selected_at=c["selected_at"],
                        sources=[r["event"] for r in c["rejections"]], point=c["point"], signature=c["signature"],
                        terminal=c["terminal"], terminal_from=c["terminal_from"], preparation=[], status="open")
            results.append(path)
        if path is None:
            continue
        if c["event"] != ref or c["step"] != step:
            raise ValueError("Retry lost the order of paid actions")
        if c["endpoint"]:
            if (c["action"] != {"id": start["terminal"]} or c["origin"] != start["terminal_from"]
                    or c["destination"] != start["point"]):
                raise ValueError("Terminal retry changed its frozen intervention")
            if c["outcome"] is not None and (c["outcome"] not in ("entered", "blocked", "progress")
                                              or (c["outcome"] == "progress") != (c["level_after"] > c["level"])):
                raise ValueError("Terminal retry contradicts the public result")
            if c["selected_at"] != start["selected_at"]:
                path.update(terminal_selected_at=c["selected_at"], verified_preparation_links=len(path["preparation"]))
            path.update(endpoint=step, endpoint_event=ref, level=c["level"], level_after=c["level_after"],
                        status=c["outcome"] or "unobserved")
            path = None
        elif c["matched"] is True and c["after"] == c["destination"] and c["level_after"] == c["level"]:
            path["preparation"].append(step)
            last = c
        else:
            path.update(status="preparation_failed", stopped_at=step)
            path = None
    return results


def retry_summary(events, contacts):
    retries = [c for c in contacts.values() if "priority" in c]
    paths = follow_contact_retries(events, contacts)
    summary = dict(priority_changes=sum(c["priority"]["command_changed"] for c in retries),
                   paid_retries=sum(c["paid"] for c in retries),
                   terminal_retries=sum("endpoint" in p for p in paths) +
                   sum(c["endpoint"] for c in retries if "before" not in c))
    # Do not retrofit a route onto a historical summary without frame and
    # predecessor witnesses. Its original counters remain reproducible.
    if paths:
        summary.update(retry_paths=paths, verified_terminal_retries=sum(
            p["status"] in ("entered", "blocked", "progress") for p in paths),
            retry_progress=sum(p["status"] == "progress" for p in paths))
    return summary


def recursive_service_step(decision, check, event, binding, *, prior=None, response=None):
    if binding["event"] != event["event_id"] or event["completion"] != "confirmed":
        raise ValueError("Recursive service lost its confirmed intervention")
    key = action_key(event["action"])
    eligible = (binding["scope"] if key[1:] == [-1, -1] else
                binding["parameters"] and (binding["scope"] or binding.get("version", 1) >= 2))
    previous = next((r["events"] for r in binding["matches"] if r["key"] == key), [])
    domain = check["coverage"]["domain"]["context_coverage"]
    if eligible and (domain["new_binding"] != (not previous) or domain["confirmed_key"] != key):
        raise ValueError("Certified index and the actual coverage consumer disagree")
    roles = []
    answers = (check.get("public_relation_feedback") or {}).get("role_bindings", {})
    for r in decision.get("discovery_obligations", ()):
        if r["kind"] != "role_readout":
            continue
        witness, service = r["witness"], r["service"]
        proposed = witness["reader"] is not None
        receipts = [answers[q] for q in service["served"]] if proposed else []
        if any(a["scope"] != r["scope"] or a["event"] != event["event_id"] for a in receipts):
            raise ValueError("A role read changed its binding or receipt")
        roles.append(dict(scope=r["scope"], reason=witness["reason"], stage=service["stage"],
                          candidates=len(witness["origins"]), readouts=len(receipts),
                          outcomes=[a["status"] for a in receipts]))
    return dict(binding=binding, eligible=eligible, previous=previous, role_readouts=roles,
                contact=contact_use(decision, check, event, prior=prior, response=response))


def recursive_report(steps):
    recorded = [s for s in steps if s.get("recursive_service") is not None]
    if not recorded:
        return None
    events = [s.get("event") for s in steps]
    if len(recorded) != len(steps) or None in events or len(set(events)) != len(events):
        raise ValueError("Recursive service omitted or duplicated a paid intervention")
    positions = {ref: i for i, ref in enumerate(events, 1)}
    trials, phases, stage, roles = Counter(), Counter(), Counter(), Counter()
    methods, comparisons, withdrawals, consumption, families = {}, [], [], [], []
    contacts = {}
    work = Counter()
    for i, step in enumerate(steps, 1):
        run = step["recursive_service"]
        audit = run["binding"]
        contact = run.get("contact")
        if contact:
            if contact["event"] != step["event"] or contact["action"] != step["action"]:
                raise ValueError("Contact changed the paid command")
            for row in contact.get("rejections", ()):
                earlier = contacts.get(row["event"])
                if (not earlier or not earlier["endpoint"] or earlier["outcome"] != "blocked" or
                        earlier["signature"] != row["signature"] or earlier["signature"] == contact["signature"] or
                        any(earlier[k] != contact[k] for k in ("binding", "point", "terminal"))):
                    raise ValueError("Retry has no earlier rejected contact in the same scope")
            contacts[step["event"]] = dict(step=i, **contact)
        if audit["event"] != step["event"] or any(positions[ref] >= i for ref in run["previous"]):
            raise ValueError("Binding lookup leaked a current or future answer")
        for trial in audit["trials"]:
            if positions[trial["event"]] >= i:
                raise ValueError("A method was changed by the action it was about to choose")
            trials[trial["status"]] += 1
            for read in trial.get("steps", ()):
                phase = read.get("phase")
                phases[phase or read["status"]] += 1
                if phase is None:
                    continue
                result = read["result"]
                for lane in ("cold", "order", "reuse", "generated"):
                    work[lane] += result[lane]["work"]
                comparisons.append(dict(step=i, source=trial["event"], groups=trial["ancestors"],
                                        phase=phase, column=read["column"], status=read["status"],
                                        new_solution=result["new_solution"], lost=result["lost"]))
                if read.get("withdrawal"):
                    withdrawals.append(dict(step=i, **read["withdrawal"]))
        withdrawals.extend(dict(step=i, **r) for r in audit["withdrawals"])
        for epoch in audit["epochs"]:
            if epoch["definition"] is not None:
                methods[epoch["definition"]] = epoch
        if audit["scope"] or audit.get("version", 1) >= 2 and audit["parameters"]:
            consumption.append(dict(step=i, event=step["event"], action=step["action"],
                                    eligible=run["eligible"], earlier=run["previous"],
                                    matches=len(audit["matches"]), index_work=audit["work"],
                                    methods=[r["definition"] for r in audit["epochs"] if r["status"] == "certified"]))
        for role in run["role_readouts"]:
            roles[role["stage"]] += 1
            roles.update("receipt_" + status for status in role["outcomes"])
        for r in step.get("family_service", ()):
            stage[r["stage"]] += 1
            families.append(dict(step=i, **r))
    held = [r for r in comparisons if r["phase"] == "holdout"]
    return dict(actions=len(events), trials=dict(trials), phases=dict(phases), methods=list(methods.values()),
                contacts=list(contacts.values()), **retry_summary(events, contacts),
                comparisons=comparisons, holdouts=len(held), new_on_holdout=sum(r["new_solution"] for r in held),
                lost_on_holdout=sum(r["lost"] for r in held), comparison_work=dict(work),
                withdrawals=withdrawals, coverage_reads=consumption,
                eligible_commands=sum(r["eligible"] for r in consumption),
                repeated_commands=sum(bool(r["earlier"]) for r in consumption),
                role_readouts=dict(roles), family_stages=dict(stage), families=families,
                family_paid=sum(r["paid"] for r in families),
                family_reused=sum((r.get("followup") or {}).get("reused", False) for r in families))
