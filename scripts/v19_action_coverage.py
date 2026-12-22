"""Read-only V19 audit. A menu, a binding, a grant and a new intervention have separate denominators."""

import argparse
from collections import Counter
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path

from scripts.v14_click_binding import checked_click_binding
from scripts.v14_effect_alternatives import ConfirmationGroups, record_confirmation_group
from scripts.v14_public_prefix import live_cognitive_progress, public_blob, read_public_file, receipt_boundary
from scripts.v14_public_validation import action_object_observation, checked_contact_candidates, checked_contact_receipt
from scripts.v14_public_windows import original_run_status
from scripts.v18_object_stability import stability_outcomes
from scripts.v19_control_lineages import control_report
from scripts.v19_query_cost import motion_evidence, verified_bytes
from tddesc_tools.deep_review import coverage
from tddesc_tools.window_observer import WINDOW_SIZE

ACTIONS = range(1, 8)


def legal_key(action, menu):
    action_id = action["id"]
    if (type(action_id) is not int or action_id not in menu or len(set(menu)) != len(menu)
            or any(type(i) is not int or i not in ACTIONS for i in menu)):
        raise ValueError("Public dispatch is outside the original action menu")
    if action_id == 6:
        if set(action) != {"id", "x", "y"} or any(type(action[k]) is not int or
                                                   not 0 <= action[k] < 64 for k in ("x", "y")):
            raise ValueError("Invalid public click")
        return (6, action["x"], action["y"])
    if set(action) != {"id"}:
        raise ValueError("Non-click command gained coordinates")
    return (action_id, -1, -1)


def check_domain(decision, check, menu, command):
    """Check coverage against the pre-action menu, including unselected alternatives."""
    domain = check["coverage"]["domain"]
    legal = {i: 4096 if i == 6 else 1 for i in menu}
    if sorted(menu) != domain["available"] or domain["parameter_count"] != sum(legal.values()):
        raise ValueError("Reported domain differs from the actual predecessor")
    if decision.get("action_domain_coverage_version"):
        paid = domain["confirmed_actions"]
        rows = paid["actions"]
        if (list(command) != paid["confirmed_key"] or len(rows) != len(menu)
                or {r["id"]: r["legal"] for r in rows} != legal or
                any(type(r[k]) is not int or r[k] < 0 for r in rows for k in ("confirmed","unvisited","legal"))
                or any(r["confirmed"] + r["unvisited"] != r["legal"] or
                       r["id"] == command[0] and not r["confirmed"] for r in rows)):
            raise ValueError("Reported confirmed action coverage is incomplete")


def click_evidence(trace, event, grid=None):
    point = trace["selected"]["point"]
    component = trace["selected"]["component"]
    if list(legal_key(event["action"], [6])[1:]) != point or not all(type(v) is int for v in point):
        raise ValueError("Grid point changed the public screen command")
    if component and [x+y for x,y in zip(component["origin"],component["relative"],strict=True)] != point:
        raise ValueError("Component offsets do not reconstruct the dispatched point")
    address = None
    if grid is not None:
        hit = grid["address"]
        if (grid["before"] != event["before_ref"] or not hit or hit["point"] != point
                or hit["inverse"] != hit["kind"] or hit["kind"] != trace["selected"]["kind"]
                or hit["root"] != (component and component["root"])):
            raise ValueError("Grid hit lost its original screen role")
        basis = hit["basis"]
        if (component is None) != (basis is None) or (basis is not None and any(
                component[k] != basis[k] for k in ("origin", "template", "pigment", "cells"))):
            raise ValueError("Grid hit changed its visible support")
        address = dict(before=grid["before"], direction=grid["direction"], evidence=grid["evidence"],
                       **hit)
    return dict(screen=point, component=component, kind=trace["selected"]["kind"], partition=trace["partition"],
                grid_to_screen=address,
                coordinate_space="public_screen", component_to_screen_checked=component is not None,
                private_grid_mapping=None, before_frame=event["dispatch"]["before_frame_sha256"],
                phases=dict(Counter(row["component"] for row in trace["phases"])))


def isolated_evidence(decision, check, event):
    """An isolated command can have a visible effect but cannot start a pending trial."""
    category = check.get("action_category") or {}
    if category.get("status") != "isolated" or category.get("target") != event:
        raise ValueError("Seventh command leaked into continuous causal history")
    comparison = check.get("effect_comparison") or {}
    if comparison and comparison.get("event") != event:
        raise ValueError("Isolated effect names another event")
    leaked = (decision.get("repeat_confirmation") or decision.get("effect_comparison")
              or decision.get("controlled_response") or check.get("repeat_confirmation")
              or comparison.get("status") == "pending" or comparison.get("seed") == event)
    return dict(status="violated" if leaked else "verified", comparison=comparison.get("status"),
                seed=comparison.get("seed"))


def checked_boundary_answers(check, ref, boundary):
    """Only the ports marked as unreadable are bound to the unknown obligation."""
    if boundary == "continuous":
        return None
    rows = check.get("effect_query_checks", [])
    if isinstance(rows, dict):
        counts = Counter(rows["slots"])
        if (rows["count"] != counts.total() or any(type(n) is not int or not 1 <= n <= len(rows["templates"])
                                                     for n in counts)):
            raise ValueError("Unbound verdict at boundary")
        answers = ((rows["templates"][n-1], size) for n, size in counts.items())
    else:
        answers = ((row, 1) for row in rows)
    unknown = 0
    for row, n in answers:
        if row.get("observation_reason") != boundary:
            continue
        if (row["event"] != ref or row["observable"] is not False
                or row["status"] in ("supported", "refuted") or row["agreement"] in ("supported", "refuted")):
            raise ValueError("Unreadable boundary was credited as an action outcome")
        if row["status"] == "unknown":
            unknown += n
    return unknown


def withdrawal_trail(units, *, positions=None):
    """Only retire the particular version and interpretation that lost its proof."""
    issued, retired, consumers = {}, {}, {}
    withdrawals = []
    for index, unit in enumerate(units, 1):
        ref = unit["source"]["event"]
        i = index if positions is None else positions[ref]
        for use in unit.get("interpretation_uses", ()):
            if use["event"] != ref or use["consumer"] in consumers or use["version"] not in issued:
                raise ValueError("Reader has no earlier action-object revision")
            if issued[use["version"]] != (use["source"], use["unit"]):
                raise ValueError("Reader changed the original unit")
            key = (use["version"], json.dumps(use.get("model"), sort_keys=True))
            if key in retired:
                raise ValueError("A retired interpretation was reused after withdrawal")
            consumers[use["consumer"]] = (key, i, use)
        for revision in unit["revisions"]:
            version = revision["version"]
            if version in issued or revision["issued_at"] != ref:
                raise ValueError("Repeated or misattributed revision")
            issued[version] = (revision["source"], revision["unit"])
            for row in revision.get("withdrawals", ()):
                consumer = row["consumer"]
                if consumer not in consumers:
                    raise ValueError("Withdrawal lost its reader")
                key, previous, use = consumers[consumer]
                if (row["withdrawn_at"] != ref or key[0] != row["version"]
                        or row["superseded_by"] != version or revision["source"] != use["source"]):
                    raise ValueError("Withdrawal lost its proof")
                retired[key] = ref
                withdrawals.append(dict(step=i, reader_step=previous, source=use["source"], **row,
                                        later_paid_actions=(len(units) if positions is None else len(positions))-i,
                                        later_settled_actions=len(units)-index))
    complete = positions is None or len(positions) == len(units)
    inspected = any(r["later_settled_actions"] for r in withdrawals)
    return dict(revisions=len(issued), consumers=len(consumers), withdrawals=withdrawals,
                later_reuse_of_retired_interpretation=0 if complete and inspected else None)


def reader_contrasts(stability, *, verified_sources):
    """One result per reader identity and confirmation group, never per logical formula."""
    attempts = []
    for scope in stability["scopes"]:
        for group, verdict in scope["required"]["outcomes"].items():
            source = ("unknown" if not verified_sources or group in scope["unknown_groups"] else
                      "outside" if group in scope["outside"]["outcomes"] else "overlap")
            attempts.append(dict(identity=scope["identity"], group=group, action=scope["action"], source=source,
                                 verdict=verdict))
    return dict(probes=stability["probes"], ungrouped=sum(len(r["ungrouped"]) for r in stability["scopes"]),
                attempts=attempts, source_counts=dict(Counter(a["source"] for a in attempts)),
                verdicts=dict(Counter(a["verdict"] for a in attempts)),
                outside_verdicts=dict(Counter(a["verdict"] for a in attempts if a["source"] == "outside")))


def action_domains(rows):
    result = {}
    for action_id in ACTIONS:
        eligible = [r for r in rows if action_id in r["menu"]]
        paid = [r for r in eligible if r["action"]["id"] == action_id]
        positions = {tuple(r["key"]) for r in paid}
        n = len(eligible)
        count = n * (4096 if action_id == 6 else 1)
        reviewed = bool(paid) and all(r.get("reviewed") for r in paid)
        result[str(action_id)] = dict(
            menus=n, parameter_opportunities=count, distinct_commands=len(positions), paid=len(paid),
            not_selected=n-len(paid), selected_fraction=len(paid)/n if n else None,
            ready_menus=sum(action_id in r["ready"] for r in eligible),
            offered_menus=sum(action_id in r["offered"] for r in eligible),
            unselected=dict(Counter("not_offered" if action_id not in r["offered"] else
                                    "not_ready" if action_id not in r["ready"] else "another_choice"
                                    for r in eligible if r["action"]["id"] != action_id)),
            unavailable_menus=len(rows)-n, untried_parameter_opportunities=count-len(paid),
            status="executed" if paid else "available_untried" if n else "no_public_opportunity",
            groups=len({r["group"] for r in paid if r.get("group")}), group_unknown=sum(not r.get("group") for r in paid),
            bindings=dict(Counter(r["binding"] for r in paid)), observed_units=sum(bool(r.get("unit")) for r in paid),
            readable=sum(r.get("readable",False) for r in paid), isolated=sum(r.get("isolated", False) for r in paid),
            isolation_violations=sum(r.get("isolation", {}).get("status") == "violated" for r in paid),
            reported_grants=sum(r.get("reported_grants",0) for r in paid),
            control_adoptions=sum(r.get("control_adoptions",0) for r in paid) if reviewed else None,
            independent_support=sum(r.get("independent_support",0) for r in paid) if reviewed else None,
            causal_minimality="unverified" if paid else "no_paid_opportunity")
    return result


def control_opportunities(offers, grants, controls):
    """A future compatible scope is a revisit, not proof of adoption or independence."""
    matches = {}
    by_scope = {}
    inactive = set()
    for grant in grants.values():
        by_scope[grant["scope"]] = min(by_scope.get(grant["scope"], grant["step"]), grant["step"])
    for offer in offers:
        scope, grant, step = offer["scope"], offer["grant"], offer["step"]
        if grant and (grant not in grants or grants[grant]["step"] >= step or grants[grant]["scope"] != scope):
            raise ValueError("Control permission did not precede its offered scope")
        if not grant:
            if by_scope.get(scope, step) < step:
                inactive.add((step, scope))
            continue
        if grants[grant].get("retired_step", step) < step:
            raise ValueError("An inactive qualification resurfaced after withdrawal")
        match = matches.setdefault((step, grant), dict(grant=grant, ready=False, selected=False))
        match["ready"] |= offer["ready"]
        match["selected"] |= offer["selected"]
    matches = list(matches.values())
    result = dict(offers=len(offers), scopes=len({o["scope"] for o in offers}),
                  revisits=len(matches), ready_grants=sum(m["ready"] for m in matches),
                  inactive_scope_matches=len(inactive),
                  grants_without_reencounter=len(grants)-len({m["grant"] for m in matches}),
                  selections=None, paid=None, verified_adoptions=None, outside_adoptions=None,
                  independent_support=None, refuted=None, withdrawals=None)
    if controls is not None:
        paid = [u for u in controls["receipts"] if u["grant"] and u["controlled"]]
        verified = [u for u in paid if u["verified"] and not u["conflict"] and u["status"] in ("supported","refuted")]
        result.update(selections=sum(bool(m["grant"]) and m["selected"] for m in matches),
                      paid=len(paid), verified_adoptions=len(verified),
                      outside_adoptions=sum(u["outside"] and u["group"] != grants[u["grant"]]["group"] for u in verified),
                      independent_support=controls["independently_supported"],
                      refuted=sum(u["status"] == "refuted" for u in verified), withdrawals=len(controls["withdrawals"]))
    return result


def action_coverage(public, report=None):
    """Read a verified official ledger. Only a full model review can credit a control use."""
    public = Path(public)
    status = original_run_status(public)
    if status.get("launch_identity") != "verified":
        raise ValueError("Expected original supervised public game receipts")
    session = json.loads(read_public_file(public, "learning/session.json")[0])
    reviewed = report is not None
    controls = None
    by_event = {}
    if reviewed:
        audited = [r for w in report["windows"] for r in w["actions"]]
        origin = report["origin"]
        resets = len(report["confirmed_resets"])
        if (report["audit_status"] != "audited_prefix" or origin["receipts"] != len(audited)+resets
                or report["supervision"]["config_sha256"] != status["config_sha256"]
                or report["supervision"]["implementation_commit"] != status["implementation_commit"]
                or [a["step"] for a in audited] != list(range(1,len(audited)+1))
                or len({r["event"] for r in audited}) != len(audited)):
            raise ValueError("Independent verification refers to another prefix")
        records = [dict(row, evidence=row["receipt"]) for row in audited]
        by_event = {r["event"]: r["audit"] for r in audited}
        controls = control_report([(r["audit"] or {}).get("recursive_discovery") or {} for r in audited])
    if not reviewed or sum("check_sha256" in r["evidence"] for r in records) < origin["final_verdicts"]:
        # A late settlement has no check at its original action watermark.
        snapshot = live_cognitive_progress(public, verify_receipts=True, include_windows=True)
        if not snapshot or reviewed and (snapshot["receipt_verification"] != origin or
                list(by_event) != [r["event"] for r in snapshot["confirmed_actions"]]):
            raise ValueError("Missing or changed cognitive prefix")
        records = snapshot["confirmed_actions"]
        origin = snapshot["receipt_verification"]
        resets = len(snapshot["confirmed_resets"])
    groups, units, steps = ConfirmationGroups(), [], []
    groups.allow_empty = session.get("confirmation_source_version", 0) < 2
    samples, known = {}, set()

    @lru_cache(maxsize=16)
    def receipt(ref):
        event = json.loads(read_public_file(public, Path("events")/(ref+".json"))[0])
        if event["event_id"] != ref or event["completion"] != "confirmed":
            raise ValueError("Receipt was replaced after verification")
        return event, json.loads(public_blob(public, event["response_blob"]))

    grants, offers = {}, []
    for i, item in enumerate(records, 1):
        ref = item["event"]
        event, response = receipt(ref)
        before, prior = receipt(event["before_ref"])
        action = event["action"]
        key = legal_key(action, prior["available_actions"])
        if (prior["state"] != "NOT_FINISHED" or before["sequence"] >= event["sequence"]
                or before["event_id"] != item["before"] or response["game_id"] != prior["game_id"]
                or event["response_blob"] != item["response"]):
            raise ValueError("An ordinary opportunity requires a legal active predecessor")
        name = event["command_ref"] + ".json"
        seal = event["dispatch"]["decision_sha256"]
        decision = json.loads(verified_bytes(public, Path("decisions") / name, seal))
        if decision["action"] != action or decision["before_ref"] != item["before"]:
            raise ValueError("Frozen command changed")
        arbitration = decision.get("task_arbitration") or {}
        candidates = arbitration.get("candidates", ())
        chosen = arbitration.get("choice") or {}
        if chosen and chosen["action"] != action:
            raise ValueError("Selected question does not match the frozen decision")
        offered = set()
        ready = set()
        for offer in candidates:
            cmd = offer["action"]
            if cmd["id"] in prior["available_actions"]:
                offered.add(legal_key(cmd, prior["available_actions"])[0])
                if offer.get("ready") is True:
                    ready.add(cmd["id"])
            control = offer.get("control_use") or offer.get("control_refutation")
            if control:
                offers.append(dict(scope=control["scope"], grant=control.get("grant"), step=i,
                                   ready=bool(offer.get("ready")), selected=offer["question"]==chosen["question"]))
        boundary = receipt_boundary(event, prior, response)
        row = dict(step=i, event=ref, before=item["before"], command=event["command_ref"], action=action, key=list(key),
                   decision_sha256=seal, check_sha256=item["evidence"].get("check_sha256"),
                   question=chosen.get("question"), reason=chosen.get("reason"),
                   menu=prior["available_actions"], offered=sorted(offered), ready=sorted(ready),
                   boundary=boundary, isolated=key[0] == 7, previous_action=before["action"],
                   reviewed=reviewed and bool(by_event[ref]), binding="awaiting_verdict")
        steps.append(row)
        known.add(item["before"])
        digest = item["evidence"].get("check_sha256")
        if not digest:
            continue
        check = json.loads(verified_bytes(public, Path("checks") / name, digest))
        check_domain(decision, check, row["menu"], key)
        observed = action_object_observation(event, (before, prior), response, seal)
        unit = check["action_object_unit"]
        if any(observed[k] != unit[k] for k in observed):
            raise ValueError("Action-object observation lost a public observation or frozen command")
        if reviewed and unit != (by_event[ref] or {}).get("action_object_unit"):
            raise ValueError("Independent model reader changed the observed action unit")
        if key[0] == 7:
            row["isolation"] = isolated_evidence(decision, check, ref)
            if reviewed and status["state"] == "FINISHED" and row["isolation"]["status"] != "verified":
                raise ValueError("An isolated command left a pending comparison")
        if (not session.get("confirmation_source_version") and check.get("repeat_confirmation") is None
                and decision.get("repeat_confirmation") is None):
            # Older archives populated some secondary views with the event
            # identifier. Absent confirmation never becomes a fresh group.
            groups[ref] = None
        else:
            record_confirmation_group(groups,event,decision,check,receipt)
        units.append(unit)
        row.update(unit=unit["initial"]["unit"], group=groups[ref], binding="unresolved",
                   alternatives=unit["initial"]["alternatives"], phases=len(unit["phases"]),
                   readable=any(phase["from_before"] is not None for phase in unit["phases"]),
                   unreadable_unknowns=checked_boundary_answers(check,ref,boundary))
        if 6 in row["menu"] and (key[0] == 6 or session.get("click_binding_version") or
                                  decision.get("click_binding_domain") is not None):
            from scripts.v21_click_grid import check_grid_protocol
            check_grid_protocol(session, decision)
            grid = {}
            trace = checked_click_binding(decision,check,event,prior,response,required=True,grid_report=grid)
            row["grid_to_screen"] = {k: v for k, v in grid.items() if k != "address"}
        if key[0] == 6:
            row.update(click=click_evidence(trace,event,grid), binding="click_"+trace["selected"]["kind"])
        elif key[0] == 7:
            row["binding"] = "isolated_command"
        if (decision.get("task_arbitration") or {}).get("spatial_start_version") == 4:
            checked_contact_candidates(decision,prior,known,samples,receipt)
            if check.get("contact_feedback"):
                checked_contact_receipt(samples,event,prior,response,check["contact_feedback"],receipt)
                row["contact"] = check["contact_feedback"]["outcome"]
            motion = motion_evidence(decision,check,ref)
            if motion["destination"] is not None:
                row.update(motion=motion, binding="spatial_forecast")
        qualifications = [q for q in check.get("control_qualifications", ())
                          if q.get("representative",q["question"]) == q["question"]]
        for qualification in qualifications:
            grant = qualification.get("admitted")
            if grant:
                if (grant["id"] in grants or grant["event"] != ref or grant["scope"] != qualification["scope"]
                        or grant["group"] != groups[ref] or not grant["group"]):
                    raise ValueError("Missing or repeated control grant origin")
                grants[grant["id"]] = dict(step=i, scope=grant["scope"], event=ref, group=groups[ref])
        row.update(reported_grants=sum(bool(q.get("admitted")) for q in qualifications),
                   interpretation_reads=len(unit.get("interpretation_uses", ())),
                   withdrawals=sum(len(r.get("withdrawals", ())) for r in unit["revisions"]))
    indexed = {r["event"]: r for r in steps}
    if controls is not None:
        if controls["grants"] != len(grants):
            raise ValueError("Grant count differs from the independent review")
        for loss in controls["withdrawals"]:
            grants[loss["grant"]]["retired_step"] = indexed[loss["event"]]["step"]
        for use in controls["receipts"]:
            row = indexed[use["event"]]
            if use["grant"] and use["controlled"]:
                row["control_adoptions"] = row.get("control_adoptions",0) + 1
                if use["independent_adoption"]:
                    row["independent_support"] = row.get("independent_support",0) + 1
    trail = withdrawal_trail(units,positions={ref:r["step"] for ref,r in indexed.items()})
    stability = stability_outcomes(units, whole_prefix=True)
    if stability["withdrawals"] != len(trail["withdrawals"]):
        raise ValueError("Withdrawals disagree with the original reader inventory")
    trail["contrasts"] = reader_contrasts(
        stability, verified_sources=reviewed and session.get("confirmation_source_version") in (1, 2))
    windows = []
    for start in range(0,len(steps),WINDOW_SIZE):
        rows = steps[start:start+WINDOW_SIZE]
        windows.append(dict(start=start+1,end=start+len(rows),complete=len(rows)==WINDOW_SIZE,
                            domains=action_domains(rows), units=coverage(
                                "verified" if r.get("unit") else "inconclusive" for r in rows)))
    return dict(version=1, build=status["implementation_commit"], game=receipt(records[0]["event"])[1]["game_id"]
                if records else None, origin=origin, resets=resets, ordinary=len(steps),
                domains=action_domains(steps), windows=windows, observations=steps,
                reported_grants=len(grants), interpretation=trail,
                control_opportunities=control_opportunities(offers, grants, controls),
                controls=None if controls is None else {k:v for k,v in controls.items() if k!="receipts"},
                launch_state=status["state"], introspection=report.get("introspection") if reviewed else None,
                independent_model_review=reviewed, reviewed_actions=sum(r["reviewed"] for r in steps),
                independent_model_complete=bool(steps) and all(r["reviewed"] for r in steps),
                independent_sampling=False,
                causal_stability="not_established", detector_calibration="not_established")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--independent",action="store_true",help="Recheck complete committed model evidence")
    args = parser.parse_args()
    report = None
    if args.independent:
        from scripts.v14_public_validation import audit_game
        from scripts.v14_public_windows import public_action_window_report
        report = public_action_window_report(args.public, audit_game)
    result = action_coverage(args.public, report)
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
    print(result["game"],result["ordinary"],result["reported_grants"],sha256(args.output.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
