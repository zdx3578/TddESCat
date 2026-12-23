"""Read the same declared role, destination and meter on each actual command at first divergence."""
from scripts.v14_public_validation import spatial_role_binding
from scripts.v20_target_audit import require
from scripts.v21_metered_motion import reading, transition
from scripts.v21_motion_applications import pixels
from tests.bench.public_coverage import parameter_key
from tests.bench.v21_domain_matrix import digest


def visible_binding(frame, role):
    status, found = spatial_role_binding(frame, [role])
    return dict(status=status, point=found and found["point"])


def observe(target, event, before, after):
    """A withheld arm has no control permission. Measure its own paid output without granting one."""
    require(event["completion"] == "confirmed" and event["action"]["id"] in before["available_actions"]
            and parameter_key(event["action"]) == parameter_key(after["action_input"]),
            "Motion observation detached from the public receipt")
    scene = before["frame"][-1]
    role = target["role"]
    start, end, motion = target["binding"]["point"], target["destination"], target["meter_motion"]
    origin = visible_binding(scene, role)
    require(origin["point"] == start, "Original role is not uniquely bound at the tested origin")
    compatible = (not after.get("full_reset") and before["state"] == after["state"] == "NOT_FINISHED"
                  and all(before[k] == after[k] for k in ("game_id", "guid", "levels_completed"))
                  and sorted(before["available_actions"]) == sorted(after["available_actions"])
                  and 7 not in (event["action"]["id"], before["action_input"]["id"]))
    previous = scene
    phases = []
    for frame in after["frame"]:
        aligned = list(map(len, scene)) == list(map(len, frame))
        comparable = aligned and list(map(len, scene)) == list(map(len, previous))
        changes = None
        if comparable:
            changes = sum(a != b for x, y in zip(previous, frame, strict=True) for a, b in zip(x, y, strict=True))
        phases.append(dict(edits=changes, pixels=pixels(frame), aligned=aligned,
                           binding=visible_binding(frame, role) if aligned else None,
                           meter=reading(frame, motion) if aligned else None))
        previous = frame
    require(phases, "Empty public response")
    motion_read = None
    if compatible and len(phases) == 1 and phases[0]["aligned"]:
        motion_read = transition(role, start, end, motion, before, after)
    value = reading(scene, motion)
    final = phases[-1]
    observed = final["meter"]
    ready = bool(motion_read and value is not None and observed is not None
                 and final["binding"]["status"] == "observed")
    return dict(event=event["event_id"], command=parameter_key(event["action"]),
                input=digest([before["game_id"], before["levels_completed"], before["state"], pixels(scene),
                              len(scene), len(scene[0]), sorted(before["available_actions"]),
                              parameter_key(before["action_input"])]),
                origin=origin["point"], destination=end, role=digest(role), value=value, cost=motion["cost"],
                phases=phases, stable_context=compatible, readable=ready,
                debit=value-observed if ready else None, landing=final["binding"]["point"] if ready else None,
                exact=motion_read["complete"] if ready else None)


def pair(events, *, adoption="recorded"):
    """Estimate only the observed difference. Repeating the retained arm does not add a new prefix."""
    first, other, last = events
    observations = [row["motion_observation"] for row in events]
    for row, read in zip(events, observations, strict=True):
        require(row["event"] == read["event"] and tuple(x for x in row["command"] if x != -1) == tuple(read["command"]),
                "Observation belongs to a different action")
    a, b, c = observations
    require(first["prefix"] == other["prefix"] == last["prefix"] and first["prefix"] is not None
            and a["command"] == c["command"] != b["command"]
            and all(a[k] == b[k] == c[k] for k in ("input", "origin", "destination", "role", "value", "cost"))
            and {k: v for k, v in a.items() if k != "event"} == {k: v for k, v in c.items() if k != "event"},
            "Original and restored observations do not support the same comparison")
    result = dict(prefix=first["prefix"], prefixes=1, launches=3, clock_excluded=False,
                  population_stability="unknown", status="unreadable", same_debit=None,
                  different_landing=None, different_display=a["phases"][-1]["pixels"] != b["phases"][-1]["pixels"])
    if not all(r["readable"] for r in observations):
        return result
    result.update(same_debit=a["debit"] == b["debit"], different_landing=a["landing"] != b["landing"])
    selected = {"recorded": a, "masked": b}[adoption]
    if (not selected["exact"] or selected["landing"] != selected["destination"]
            or selected["debit"] != selected["cost"]):
        return dict(result, status="declared_transition_refuted")
    if not result["same_debit"]:
        return dict(result, status="unequal_debit")
    return dict(result, status="different_landing" if result["different_landing"] else "same_landing")


def paid_forecasts(use, result, fact, keys):
    """Tie the original selected control to the paid request and both earlier public samples."""
    a = use["application"]
    ref = result["event"]
    p = use["return_receipt"]
    require(ref in keys and a["payment"] == p and p["previous"] == use["grant"]["event"]
            and keys[p["previous"]] < keys[p["event"]] <= keys[use["before_ref"]] < keys[ref]
            and result["grant"] == a["grant"] == use["grant"]["id"] == p["grant"]
            and result["before_ref"] == a["before_ref"] == use["before_ref"]
            and result["scope"] == a["scope"] == use["scope"]
            and result["question"] == a["question"] == use["question"] == fact["reader"]
            and result["request"] == p["request"] and result["resolution"] == p["resolution"]
            and result["control"] == fact["id"] and result["control_outcome"] == fact["outcome"]
            and result["control_eligible"] is fact["eligible"] and fact["event"] == ref
            and all(a[k] == result[k] for k in ("input", "expected", "separate")),
            "Motion application detached from its original paid control")
    require([r["method"] for r in a["rows"]] == [r["method"] for r in result["results"]]
            == ["same_site", "displacement"] and len({r["id"] for r in result["results"]}) == 2,
            "Missing separate motion predictions")
    selected = None
    rows = []
    for sample, actual in zip(a["rows"], result["results"], strict=True):
        require(sample["scope"] == actual["scope"] and len(sample["sources"]) == 2
                and all(keys[s] < keys[ref] for s in sample["sources"])
                and (actual["status"] != "supported" or (sample["prediction"] == result["actual"]
                     and result["expected"] == result["observed"])),
                "Wrong or post-dispatch motion forecast")
        if actual["method"] == a["preferred"]:
            selected = actual["id"]
        rows.append(dict(method=actual["method"], sources=[keys[k] for k in sample["sources"]],
                         prior=sample["prior"]["status"], prior_groups=sample["prior"]["groups"],
                         prediction=sample["prediction"], eligible=actual["eligible"], outcome=actual["status"]))
        if "member" in sample:
            route = sample["member"]
            require(actual["method"] == "displacement" and route["sources"]
                    and all(keys[k] < keys[ref] for k in route["sources"])
                    and route["method"] in route["evidence"], "Missing applied member sources")
            rows[-1]["member"] = dict(sources=sorted(keys[k] for k in route["sources"]), ink=route["ink"],
                                      changes=route["changes"], translated=route["translated"],
                                      repainted=route["repainted"])
    require(selected == result["selected"] and (a["preferred"] is None or selected is not None)
            and all(keys[s] < keys[ref] for s in a["common"]), "Changed selected forecast or calibration")
    from scripts.v21_motion_applications import valid_motion_supports
    paths = result.get("supports")
    require(not paths or valid_motion_supports(result), "Unverified payment alternatives")
    sample = dict(common=sorted(keys[s] for s in a["common"]), rows=rows,
                  preferred=a["preferred"], separate=a["separate"], actual=result["actual"],
                  input=a["input"], expected=a["expected"], observed=result["observed"])
    require(("repaint" in a) == ("repaint" in result) == ("disjoint" in result),
            "Unmatched additional motion proof")
    if "repaint" in a:
        plain, outcome = a["repaint"], result["repaint"]
        same, away = a["rows"]
        require("member" in away and "member" not in plain and not a["separate"]
                and not set(same["origins"]).isdisjoint(away["member"]["origins"])
                and len(set(same["origins"] + plain["origins"]) - {None}) == 4
                and all(plain[k] == away[k] for k in ("method", "debit", "sources", "origins", "from", "to", "prediction"))
                and plain["scope"] == outcome["scope"] != away["scope"]
                and outcome["method"] == plain["method"] and outcome["id"] != selected
                and (outcome["status"] != "supported" or (plain["prediction"] == result["actual"]
                     and result["expected"] == result["observed"])), "Changed disjoint projection")
        sample["repaint"] = dict(sources=[keys[k] for k in plain["sources"]], prior=plain["prior"]["status"],
                                 prior_groups=plain["prior"]["groups"], prediction=plain["prediction"],
                                 outcome=outcome["status"], eligible=outcome["eligible"])
    proofs = dict(supports=paths) if paths is not None else {}
    return dict(request=result["request"], resolution=result["resolution"], control=result["control"],
                scopes=[r["scope"] for r in a["rows"]], sample=sample, **proofs)
