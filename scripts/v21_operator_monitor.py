"""Check prequential operator judgments against the earlier public prefix."""
from collections import Counter
from fractions import Fraction

from scripts import v21_timing_probes as temporal

from scripts.v21_form_probes import bound_trial, form_probes, ordinary, position
from scripts.v21_placement_probes import bound_placement, placement_probes
from scripts.v21_motion_frontier import motion_offer, motion_probes
from scripts.v21_operator_projection import projection_losses, verify_projection
from scripts.v21_operator_regulation import settlement, verify_regulation
from scripts.v21_regulation_experiments import RegulationAudit
from scripts.v21_sweep_probes import sweep_probes, verify_reconsideration

from scripts.v20_target_audit import require
from scripts.v21_reopening import history_blocks
from scripts.v21_receipt_dimensions import encoded
from scripts.v21_response_clocks import phase_changes


def signal(p):
    if p["status"] != "forecast":
        return p["status"]
    written = any(part["writes"] for part in p["parts"])
    if all(part["kind"] in ("strip", "clock") for part in p["parts"]):
        return "clock_advanced" if written else "clock_held"
    return "writes" if written else "held"


def rate(rows):
    return dict(observations=len(rows), changes=sum(r["changed"] for r in rows)) if rows else None


def judge(rows, p):
    command = p["command"]
    tag = signal(p)
    past = [r for r in rows if r["command"][0] == command[0]]
    return dict(version=1, before=p["before"], command=command, signal=tag, history=rate(past),
                conditioned=rate([r for r in past if r["signal"] == tag]))


def loss(reading, changed):
    if not reading or changed is None:
        return None
    n = reading["observations"]
    return dict(numerator=(n*changed-reading["changes"])**2, denominator=n*n)


def feedback(frozen, check, prior, response):
    observed = check["changed"] is not None and frozen["command"][0] != 7
    changed = prior["frame"][-1] != response["frame"][-1] if observed else None
    edits = sum(p["changes"] for p in phase_changes(prior, response)) if observed else None
    quiet = (observed and check["status"] == "supported" and edits == check["changed"]
             and frozen["signal"] in {"clock_held", "clock_advanced", "held"})
    result = dict(frozen, event=check["event"], status=check["status"], changed=changed, edits=edits, quiet=quiet,
                  history_loss=loss(frozen["history"], changed), conditioned_loss=loss(frozen["conditioned"], changed))
    if "ports" in frozen:
        result["projection_loss"] = projection_losses(frozen["projection"], changed, loss)
    if "regulation" in frozen:
        result["regulation_result"] = settlement(frozen["regulation"], changed, loss)
    return result


def calibration(rows):
    """Same paid outcomes for both predictors. Never pool missing or unissued outcomes."""
    n = known = paired = quiet = 0
    a = b = Fraction(0)
    for record in rows:
        n += 1
        quiet += int(record["quiet"])
        if record["changed"] is None:
            continue
        known += 1
        x, y = record["history_loss"], record["conditioned_loss"]
        if x is not None and y is not None:
            paired += 1
            a += Fraction(x["numerator"], x["denominator"])
            b += Fraction(y["numerator"], y["denominator"])
    return dict(issued=n, observed=known, paired=paired, quiet=quiet,
                public_brier=float(a/paired) if paired else None, conditioned_brier=float(b/paired) if paired else None)


def contrast_context(history, screen, *, rank_duration=False):
    """Build the historical scan once and only if a legal pair actually occurs."""
    from functools import cache

    @cache
    def read():
        return contrasts(history, screen, rank_duration=rank_duration)
    return read


def contrasts(history, screen, *, rank_duration=False):
    """Reconstruct suffixes from successive raw images, including zero ticks."""
    from scripts.v21_response_clocks import predict_clocks, trace

    for _, _, before, after in history:
        if after.ticks is None:
            after.ticks = trace(before, after)
    return history, predict_clocks(history, screen, integral=True, rank_duration=rank_duration)


def contact_residual(before, after, clocks, offset):
    """Subtract the union of covered writes inside the paid suffix."""
    from scripts.v21_response_clocks import face, section

    writes = {(x, y, old, new) for y, (a, b) in enumerate(zip(before.pixels, after.pixels, strict=True))
              for x, (old, new) in enumerate(zip(a, b, strict=True)) if old != new}
    extra = sum(p["changes"] for p in after.phases)-len(writes) if after.phases else 0
    for clock in clocks:
        if not writes or len(clock["loss"]) < offset or not (n := clock["loss"][-offset]):
            continue
        k = clock["edge"]
        key = face(clock["box"], k)
        if after.ticks.get(key) != (n, clock["color"]):
            continue
        x, y, w, h = section(before.faces[key], k, n)
        writes.difference_update((u, v, clock["box"][4], clock["color"])
                                 for u in range(x, x+w) for v in range(y, y+h))
    return len(writes), extra


def contrast(trace, aid, rate):
    history, clocks = trace
    reviewed = 0
    witness = None
    for offset, (event, command, before, after) in enumerate(reversed(history), 1):
        if command[0] != aid:
            continue
        reviewed += 1
        residual, extra = contact_residual(before, after, clocks, offset)
        if residual or extra > 0:
            witness = dict(event=event, residual=residual, extra=extra)
            break
    reason = ("observed_contrast" if witness else "incomplete_prefix"
              if reviewed != (rate or {}).get("observations", 0) else "no_observed_contrast" if reviewed else "untried")
    return dict(reviewed=reviewed, witness=witness, reason=reason,
                eligible=reason in ("observed_contrast", "untried"))


def probe(rows, before, offer, *, context=None, sweeps=None):
    """A paid pair with no unexplained edits can motivate one comparison."""
    aid = offer["action"]["id"]
    if sweeps and aid in sweeps and motion_offer(offer):
        return dict(version=3, history=rate([r for r in rows if r["command"][0] == aid]), sweeps=sweeps[aid])
    if (offer["source"] != "intervention" or offer["reason"] != "sample_action_alternative"
            or offer["control"] or aid not in range(1, 6) or len(rows) < 2):
        return None
    a, b = rows[-2:]
    if (a["event"] != b["before"] or b["event"] != before or a["command"] == b["command"]
            or any(not r["quiet"] or r["command"][0] != 6 for r in (a, b))):
        return None
    result = dict(version=1, source=[{k: r[k] for k in ("event", "command", "signal", "edits")} for r in (a, b)],
                  history=rate([r for r in rows if r["command"][0] == aid]))
    if context is not None:
        result.update(version=2, contrast=contrast(context(), aid, result["history"]))
    return result


def reopen(arb, offers, ranked, priority, resumed):
    """Rebuild the service exception on the unmodified current round."""
    if (not resumed or not ranked or priority or arb.get("branch_continuations")
            or history_blocks(arb)
            or arb.get("service_vote_version") != 1 or not arb.get("action_comparison_version")):
        return []
    domain = [p for p in offers if p["question"] in ranked]
    def ordinary(p):
        return (p["source"] == "intervention" and not p["control"] and p["action"]["id"] == 6
                and p["reason"] == "probe_visible_object"
                and not {"common_probe", "permutation_probe", "slot_probes", "pulse_probe"} & p.keys())

    if not domain:
        return []
    endpoint = [p for p in domain if not ordinary(p)]
    if endpoint:
        if any(p["source"] != "endpoint" or p["control"] or p["reason"] != "test_endpoint_transform"
               or "endpoint_repetition" in p for p in endpoint):
            return []
        ids = {p["action"]["id"] for p in endpoint}
        if len(ids) != 1 or not all("comparison_scope" in p for p in domain) or "service_index" not in arb:
            return []
        from scripts.v21_scope_rotation import service_order
        scopes = service_order(domain, arb)
        if any(p["comparison_scope"] == scopes[arb["service_index"] % len(scopes)] for p in endpoint):
            return []
        return sorted({p["question"] for p in offers if p["question"] not in ranked and not p["control"]
                       and (tests := p.get("operator_probe", {}).get("sweeps"))
                       and all("contact" in t and t["landing"] and t["trigger"] in ids
                               and p["action"]["id"] not in ids for t in tests)})
    directed = {o["question"] for o in offers if o["question"] not in ranked
                and "sweeps" in o.get("operator_probe", {})}
    if directed:
        return sorted(directed)
    eligible = [(o["question"], (o["operator_probe"]["history"] or {}).get("observations", 0)) for o in offers
                if "operator_probe" in o and o["question"] not in ranked
                and o["operator_probe"].get("contrast", {}).get("eligible", True)]
    minimum = min((n for _, n in eligible), default=None)
    return sorted({q for q, n in eligible if n == minimum})


def review_forecasts(rows, arb, selected, trace, *, domain_excluded=()):
    """Rebuild the unissued arms on the same pre-action input. Slot zero is the issued command."""
    from scripts.v21_response_operator import forecast

    comparison = arb.get("comparison") or {}
    decisions, alternatives = [], []
    slots = {tuple(selected["command"]): 0}
    choice = arb.get("choice") or {}

    def consider(key, before, reported=None):
        def command(action):
            return action["id"], action.get("x", -1), action.get("y", -1)

        original = command(before["action"])
        issued = command(choice["action"])
        require(issued == tuple(selected["command"]), "Comparison changed the confirmed action")
        if reported is not None:
            require(reported["changed_command"] is (original != issued)
                    and reported["changed_question"] is (before["question"] != choice["question"]),
                    "Earlier action or question changed")
        if original not in slots:
            prediction = forecast(trace[0], selected["before"], trace[1], original, version=selected["version"],
                                  domain_excluded=domain_excluded)
            alternatives.append(dict(prediction=prediction, judgment=judge(rows, prediction), unissued_outcome=None))
            slots[original] = len(alternatives)
        decisions.append(dict(cause=key, question=before["question"], selected=choice["question"], slot=slots[original]))

    for cause in ("operational_experiment", "common_experiment", "permutation_experiment", "slot_experiment", "pulse_experiment", "form_experiment", "placement_experiment"):
        if cause in comparison:
            experiment = comparison[cause]
            consider(cause, experiment["without"], experiment)
    if history := arb.get("window_history_review"):
        require(all(history["selected"][k] == choice[k] for k in ("action", "question"))
                and history["original"]["action"] != choice["action"], "Detached history command")
        consider("window_history_review", history["original"])
    return dict(version=1, decisions=decisions, alternatives=alternatives) if decisions else None


def request_comparisons(decision, check, observation):
    """Tie a later history intervention or queue change to its own sources."""
    comparisons = {}
    event = observation["event"]
    before = observation["before"]

    def origin(owner, request, reply):
        require(request["owner"] == owner and check["event_ref"] == event
                and all(request[k] == reply[k] for k in ("id", "window")), "Detached request response")
        witnesses = request["source"] if owner == "history" else [request["source"]]
        sources = sorted({r for witness in witnesses for r in witness["events"]})
        if owner == "construction" and "continuation" in request:
            extra = request["continuation"]
            require(set(sources) <= set(extra["support"]) and extra["event"] in extra["support"]
                    and extra["support"] == sorted(set(extra["support"])), "Invalid construction dependency set")
            sources = extra["support"]
        require(sources and event not in sources, "Request used its own receipt")
        return dict(version=1, owner=owner, before=before, event=event, id=request["id"], window=request["window"],
                    status=reply["status"], sources=sources, before_outside=before not in sources)

    if history := check.get("window_history_feedback"):
        review = decision["task_arbitration"]["window_history_review"]
        comparison = origin("history", review["request"], history)
        audit = observation["reviews"]
        choices = [d for d in audit["decisions"] if d["cause"] == "window_history_review"]
        require(len(choices) == 1 and 1 <= choices[0]["slot"] <= len(audit["alternatives"]),
                "Missing original history forecast")
        old = audit["alternatives"][choices[0]["slot"]-1]

        def forecast(offer, branch):
            cmd = offer["action"]
            require(tuple(branch["command"]) == (cmd["id"], cmd.get("x", -1), cmd.get("y", -1))
                    and branch["before"] == before, "Detached history forecast")
            return dict(question=offer["question"], **{k: branch[k] for k in ("command", "signal", "history", "conditioned")})

        require(old["unissued_outcome"] is None, "History attached an unobserved outcome")
        consequence = dict(context=history["context"], receipt=history["receipt"], operator_status=observation["status"],
                           **{k: observation[k] for k in ("changed", "edits", "history_loss", "conditioned_loss")})
        comparisons["history"] = dict(comparison, baseline=forecast(review["original"], old["judgment"]),
                                      selected=forecast(review["selected"], observation),
                                      consequence=consequence, unissued_outcome=None)
    if reply := check.get("window_construction_feedback"):
        request = decision["window_construction_request"]
        comparison = origin("construction", request, reply)
        queue, question = reply.get("candidates"), request["question"]
        require(reply["question"] == question and reply["catalog"] == request["catalog"],
                "Construction feedback changed its task or catalog")
        comparisons["construction"] = dict(
            comparison, question=question, catalog=request["catalog"], baseline=reply.get("original"),
            selected=reply.get("selected"), queued=None if queue is None else len(queue),
            rank=queue.index(question)+1 if queue and question in queue else None,
            constructed_in_intervention=reply.get("constructed_in_intervention"),
            attributed_to_slice=None, without_outcome=None)
    return comparisons


def check_release(offer, wanted, deadlines, prior, ordinal):
    """A pending primitive requires a fresh intersection on every bound trace."""
    if not motion_offer(offer):
        return wanted
    aid = offer["action"]["id"]
    repeats, due = deadlines.get((prior["levels_completed"], aid), (0, 0))
    if ordinal >= due:
        return wanted
    require(aid in prior["available_actions"] and wanted and wanted.get("sweeps")
            and all("contact" in test for test in wanted["sweeps"]), "Premature primitive without new intersection")
    return dict(wanted, version=4, release=dict(repeats=repeats, due=due, ordinal=ordinal))


def check_primitive_contract(session, config):
    """Bind permission to the original plan, including resumes and frozen collection."""
    key = "primitive_probe_version"
    if "timing_probe_version" in session:
        probe = session["timing_probe_version"]
        require(type(probe) is int and probe == session.get(key) and probe in (0, 1)
                and session.get("timing_effect_version") == 1 and session.get("response_operator_version") == 50,
                "Temporal experiment changed plan")
    if session.get("response_operator_version", 0) < 47:
        require(key not in session, "Primitive experiment on a legacy session")
        return
    plan = config.get("planning", {})
    allowed = not session["frozen"] and plan.get("autonomous") is True and "goal" not in plan
    require(type(session.get(key)) is int and session[key] == int(allowed), "Primitive experiment plan changed")


def reset_primitive_schedule(deadlines, prior, response):
    """Mirror OnlineSession's fresh binding. A voluntary retry keeps eligibility dates."""
    if prior is None or prior["state"] == "GAME_OVER" or prior["levels_completed"] != response["levels_completed"]:
        deadlines.clear()


def check_common_admission(decision, prior, deadlines):
    """Reconstruct the menu available when the common operator was attached."""
    ticket = decision.get("adjacent_effect") or {}
    control = ticket.get("control")
    if ticket.get("version", 0) < 5 or not control or control["status"] == "locked":
        return
    arb = decision["task_arbitration"]
    level, ordinal = prior["levels_completed"], arb["service_index"]
    initial = (decision.get("primitive_menu") or {}).get("presented", ())
    eligible, deferred = [], []
    for aid in sorted(set(prior["available_actions"]).intersection(range(1, 6))):
        repeats, due = deadlines.get((level, aid), (0, 0))
        if ordinal < due:
            # A mixed click menu may add a contact later. Only the independently
            # reconstructed primitive menu existed before this service ran.
            released = aid in initial and 6 not in prior["available_actions"]
            deferred.append(dict(id=aid, repeats=repeats, due=due, released=released))
            if not released:
                continue
        eligible.append(aid)
    expected = dict(level=level, ordinal=ordinal, eligible=eligible, deferred=deferred)
    require(encoded(expected) == encoded(control.get("admission")), "Incorrect primitive admission cutoff")
    allowed = set(eligible) | ({6} & set(prior["available_actions"]))
    data = (control.get("backend") or {}).get("input") or {}
    bindings = list(data.get("actions", ()))
    proof = data.get("proof")
    if proof:
        # A continuation keeps the original dictionary for reconstructing the
        # prefix. Its unused keys are no longer proposed commands.
        if control.get("purpose") == "continue":
            bindings.extend(proof["bindings"][key-1] for path in proof["paths"] for key in path)
        else:
            bindings.extend(proof["bindings"])
    if control["status"] == "offered":
        bindings.append(control["command"])
    require(all(key[0] in allowed for key in bindings), "Deferred action reached a common worker")


def ordinary_primitive_offers(decision, presented, scheduled):
    """Do not let an extra offer buy a primitive witness or displace one."""
    ticket = decision.get("adjacent_effect") or {}
    control = ticket.get("control") or {}
    offers = []
    attached = 0
    for p in decision["task_arbitration"]["candidates"]:
        if p["source"] != "intervention":
            continue
        require(motion_offer(p) and p["action"] == {"id": p["action"]["id"]}, "Illegal primitive binding")
        if "common_probe" in p:
            attached += 1
            probe, aid = p["common_probe"], p["action"]["id"]
            require(attached == 1 and ticket.get("version", 0) >= 2 and control.get("status") == "offered"
                    and probe == control.get("probe") and probe["before"] == control["before"] == ticket["before"]
                    and probe["command"] == control["command"] == [aid, -1, -1] and probe["id"] == control["id"]
                    and probe["supplied"] is (aid not in presented), "Unbound common primitive")
            if probe["supplied"]:
                require(aid in scheduled and not {"operator_probe", "motion_probe"} & p.keys(),
                        "Unscheduled or borrowed common primitive")
                continue
        offers.append(p)
    return offers


def verify_primitive_menu(decision, prior, trace, deadlines, ordinal, *, timing=None):
    """Rebuild all permitted proposals, even if the producer dropped the whole comparison."""
    ids = sorted(set(prior["available_actions"]).intersection(range(1, 6)))
    level = prior["levels_completed"]
    scheduled = [aid for aid in ids if ordinal >= deadlines.get((level, aid), (0, 0))[1]]
    potential = {aid: dict(source="intervention", control=False, reason="sample_action_alternative",
                           action=dict(id=aid)) for aid in ids}
    sweeps = sweep_probes(*trace, potential.values(), forks=True, contacts=True)
    released = {aid for aid, paths in sweeps.items() if paths and all("contact" in p for p in paths)}
    eligible = set(scheduled) | released
    motions = motion_probes(*trace, [potential[aid] for aid in eligible])
    offered = set(motions) | eligible.intersection(sweeps)
    if timing is not None:
        timing.update(temporal.opportunities(*trace, set(scheduled)-sweeps.keys()))
        offered.update(timing)
    presented = sorted(offered)
    proof = dict(version=1 if timing is None else 2, ordinal=ordinal, menu=ids, scheduled=scheduled, presented=presented)
    require(encoded(proof) == encoded(decision.get("primitive_menu")), "Primitive opportunity or schedule missing")
    offers = ordinary_primitive_offers(decision, presented, scheduled)
    require(sorted(p["action"]["id"] for p in offers) == presented,
            "Primitive comparison removed a witness or used an ineligible action")
    return motions, sweeps


class OperatorMonitorAudit:
    def __init__(self):
        self.rows = []
        self.deadlines = {}
        self.research = RegulationAudit()
        self.temporal = Counter()

    def verify(self, session, decision, check, event, prior, response, required, baseline=None, *, trace=None,
               domain_excluded=(), groups=None):
        version = session.get("operator_monitor_version", 0)
        enabled = session.get("response_operator_version", 0) >= 9
        require(type(version) is int and version == int(enabled), "Invalid operator monitor version")
        expected = enabled and required
        key = "operator_judgment"
        require((key in decision) == expected and (key in check) == expected, "Missing or unbound operator judgment")
        if not expected or self.rows and self.rows[-1]["event"] != event["before_ref"]:
            self.rows.clear()
        active = expected and session["response_operator_version"] >= 10 and not session.get("frozen")
        self.research.verify(session, decision, check, event, prior, self.rows[-1] if self.rows else None, active)
        arb = decision.get("task_arbitration") or {}
        context = None
        if active and session["response_operator_version"] >= 13:
            require(trace is not None, "Missing observation prefix for contrast review")
            context = contrast_context(*trace, rank_duration=session["response_operator_version"] >= 15)
        candidates = arb.get("candidates", ())
        explore = active and session["response_operator_version"] >= 16
        forms = active and session["response_operator_version"] >= 39
        matches = form_probes(*trace, candidates) if forms else {}
        placed = active and session["response_operator_version"] >= 43
        landings = placement_probes(*trace, candidates) if placed else {}
        primitive = (active and session.get("primitive_probe_version") == 1
                     and 6 not in prior["available_actions"]
                     and any(a in range(1, 6) for a in prior["available_actions"]))
        require(("primitive_menu" in decision) == primitive, "Unbound or missing primitive menu")
        timing = {} if session.get("timing_probe_version") == 1 else None
        if primitive:
            probes, sweeps = verify_primitive_menu(decision, prior, trace, self.deadlines, arb["service_index"],
                                                   timing=timing)
        else:
            probes = motion_probes(*trace, candidates) if explore else {}
            sweeps = (sweep_probes(*trace, candidates, forks=session["response_operator_version"] >= 30,
                                   contacts=session["response_operator_version"] >= 37)
                      if active and session["response_operator_version"] >= 24 else {})
        check_common_admission(decision, prior, self.deadlines)
        for p in candidates:
            match = matches.get(position(p)) if matches and ordinary(p) else None
            require(("form_probe" in p) == bool(match) and encoded(match) == encoded(p.get("form_probe")),
                    "Form probe changed its original click, geometry or comparison")
            landing = landings.get(position(p)) if landings and ordinary(p) else None
            require(("placement_probe" in p) == bool(landing) and encoded(landing) == encoded(p.get("placement_probe")),
                    "Changed prior placements or deferred landing")
            motion = probes.get(p["action"]["id"]) if motion_offer(p) else None
            require(("motion_probe" in p) == bool(motion) and encoded(motion) == encoded(p.get("motion_probe")),
                    "Motion probe lacks a reversible witness or changed its landing")
            wanted = probe(self.rows, event["before_ref"], p, context=context, sweeps=sweeps) if active else None
            if timing and motion_offer(p) and (aid := p["action"]["id"]) in timing:
                wanted = dict(version=5, history=rate([r for r in self.rows if r["command"][0] == aid]),
                              timing=timing[aid])
            if active and session["response_operator_version"] >= 37:
                wanted = check_release(p, wanted, self.deadlines, prior, arb["service_index"])
            require(("operator_probe" in p) == bool(wanted) and encoded(wanted) == encoded(p.get("operator_probe")),
                    "Detached operator probe, count or evidence")
        initial = trace[0][0][2].initial if timing and session.get("timing_origin_version") else ...
        temporal.verify_service(timing or {}, decision, check, event, prior, response, groups, self.temporal,
                                initial=initial)
        if active and session["response_operator_version"] >= 27 and "candidates" in arb:
            verify_reconsideration(arb, check, event, prior, response, trace[0],
                                   adaptive="generated_route" in decision)
        comparison = arb.get("comparison") or {}
        require(("operator_experiment" in comparison) == (baseline is not None), "Unbound operator experiment")
        if "placement_experiment" in comparison:
            require(placed and landings and bound_placement(arb, event["action"]), "Unbound placement experiment")
        if "form_experiment" in comparison:
            require(forms and matches and bound_trial(arb, event["action"]), "Unbound shape experiment")
        motion = comparison.get("motion_experiment")
        require("motion_experiment" not in comparison or explore and bool(motion), "Unlicensed motion experiment")
        if not expected:
            require("window_comparisons" not in check, "Unbound window comparison")
            return
        frozen = judge(self.rows, decision["response_operator"])
        if session["response_operator_version"] >= 29 and not session.get("frozen"):
            frozen.update(verify_projection(self.rows, decision["response_operator"], decision[key].get("projection"),
                                            version=2 if session["response_operator_version"] >= 34 else 1))
            if session["response_operator_version"] >= 31:
                frozen["regulation"] = verify_regulation(self.rows, frozen, decision[key].get("regulation"))
        if session["response_operator_version"] >= 18:
            reviews = review_forecasts(self.rows, arb, decision["response_operator"], trace,
                                       domain_excluded=domain_excluded)
            if reviews:
                frozen["reviews"] = reviews
        if motion:
            from scripts.v21_response_operator import forecast
            old = motion["without"]["action"]
            require(old["id"] in range(1, 6) and old != event["action"] and "motion_probe" in arb["choice"]
                    and motion["changed_command"] is True and motion["changed_question"] is True
                    and arb["choice"]["action"] == event["action"], "Detached motion comparison")
            previous = forecast(trace[0], event["before_ref"], trace[1], (old["id"], -1, -1),
                                version=session["response_operator_version"], domain_excluded=domain_excluded)
            frozen["without_motion"] = dict(prediction=previous, judgment=judge(self.rows, previous),
                                             unissued_outcome=None)
        if baseline is not None:
            trial = comparison["operator_experiment"]
            choice = arb["choice"]
            require(active and trial["changed_command"] is True and trial["changed_question"] is True
                    and baseline["command"][0] == 6 and baseline["before"] == frozen["before"]
                    and "operator_probe" in choice and choice["question"] in trial["reopened"]
                    and choice["action"] == event["action"] and not choice["control"]
                    and frozen["command"][0] in range(1, 6), "Invalid operator comparison")
            frozen.update(without=judge(self.rows, baseline), without_operator=baseline, unissued_outcome=None)
        require(encoded(frozen) == encoded(decision[key]), "Operator judgment used a different prefix")
        actual = feedback(frozen, check["response_operator"], prior, response)
        require(encoded(actual) == encoded(check[key]), "Unverified operator feedback or loss")
        pairs = request_comparisons(decision, check, actual) if session["response_operator_version"] >= 19 else {}
        require(("window_comparisons" in check) == bool(pairs) and encoded(check.get("window_comparisons", {})) == encoded(pairs),
                "Request feedback differs from its frozen comparison")
        schedule = (check.get("intervention_feedback") or {}).get("schedule")
        if active and session["response_operator_version"] >= 37 and schedule:
            self.deadlines[prior["levels_completed"], event["action"]["id"]] = (
                schedule["repeats"], schedule["eligible_at"])
        if actual["changed"] is None:
            self.rows.clear()
        else:
            self.rows.append(actual)
