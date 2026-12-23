"""Follow one measured grant through three paid launches, stopping causality at first divergence."""
import argparse
import json
from pathlib import Path
import tomllib

from scripts.v14_public_validation import checked_capture
from scripts.v20_target_audit import load, require
from scripts.v21_goal_settlements import service_scope
from scripts.v21_metered_motion import MASK, check_motion_exclusion
from tests.bench.v21_domain_matrix import command, confirmed, digest
from tests.bench.v21_matched_motion import observe, paid_forecasts, pair
from tests.bench.v21_native_withdrawal import ROLES, invariant, normalize, observed


def contract(build, session, config, role, target):
    require(role in ROLES and type(target) is int and target > 0 and session.get("metered_motion_version") == 1,
            "Unexpected motion trial")
    check_motion_exclusion(config["execution"], session)
    masked = role == "masked"
    for data in (build.get("diagnostic_overrides", {}), config["execution"], session):
        require("withdraw_click_sequence" not in data and "withdraw_scoped_use" not in data and
                (type(data.get(MASK)) is int and data[MASK] == target if masked else MASK not in data),
                "Missing or mixed exclusion")

    def clean(row):
        return {k: v for k, v in row.items() if k != MASK}
    # Reuse the original launch comparison: accept only a varying localhost
    # port, case digest and exactly the predeclared exclusion.
    return invariant(dict(build, diagnostic_overrides=clean(build.get("diagnostic_overrides", {}))),
                     clean(session), dict(config, execution=clean(config["execution"])), "recorded", None)


def signature(d, keys, sessions):
    context, t = d["context"], d["target"]
    m = t["meter_motion"]["binding"]
    require(context["guid"] in sessions and all(k in keys for k in (m["face"]["source"], m["calibrated_at"])),
            "Motion uses a foreign session, calibration or future receipt")
    return digest(normalize(dict(d, context=dict(context, guid=sessions[context["guid"]])), keys))


def proof_key(proof, scope, keys):
    require(proof["scope"] == scope and all(r in keys for r in [proof["boundary"], *proof["reads"], *proof["witnesses"]]),
            "Proof outside the compared prefix")
    return digest(normalize({k: v for k, v in proof.items() if k != "scope"}, keys))


def service(choice, decision, check):
    reader = choice["question"]
    use, = [c["control_use"] for c in decision["question_contracts"] if c["question"] == reader]
    answer, = [a for a in check["control_qualifications"] if a["question"] == reader]
    part, = [p for p in check["control_components"] if p["question"] == reader]
    require(use["participation"] == answer["participation"] == part["participation"] == "dispatch"
            and use["definition"]["action"] == choice["action"] == decision["action"]
            and answer["event"] == part["event"] == check["event_ref"]
            and use["scope"] == answer["scope"] == part["scope"] == choice["control_use"]["scope"]
            and reader in decision["task_arbitration"]["served"], "A co-reader cannot make a primary dispatch")
    return use, answer, part


def granted(choice, decision, check, keys, sessions):
    if not choice.get("metered_offer") or choice["control"]:
        return None
    use, answer, part = service(choice, decision, check)
    grant = answer.get("admitted")
    if not grant:
        return None
    require(use["grant"] is None and grant["scope"] == use["scope"] and grant["event"] == check["event_ref"]
            and grant["sequence"] == keys[grant["event"]] and grant["before"] == decision["before_ref"]
            and part["binding"] in ("located", "supported") and part["joint"] == "not_required"
            and answer["source_outside"] and not answer["scope_conflict"] and answer["status"] == "supported"
            and answer["result"]["meter_motion"]["complete"] and answer["proof_paths"]
            and all(p["mode"] == "replication" for p in answer["proof_paths"]), "Invalid motion authorization")
    return dict(grant=grant, definition=signature(use["definition"], keys, sessions), question=use["question"],
                training=sorted(keys[r] for r in use["training"]),
                proof=proof_key(use["replication"], use["scope"], keys), measurement=answer["result"]["meter_motion"])


def encounter(decision, check, target, keys, sessions):
    arb = decision["task_arbitration"]
    cuts = decision.get("withheld_motions", [])
    if target is None:
        return None
    grant = target["grant"]
    scope = grant["scope"]
    posted = [p for p in arb["candidates"] if (p.get("control_use") or {}).get("grant") == grant["id"]]
    omitted = [r for r in cuts if r["grant"] == grant]
    require(len(posted) + len(omitted) <= 1, "Duplicate or simultaneously retained and withheld permission")
    if not (posted or omitted):
        return None
    row = (posted or omitted)[0]
    offer = row["metered_offer"] if posted else row
    proof = proof_key(offer["proof"], scope, keys)
    payment = row.get("return_receipt")
    if payment:
        require(payment["previous"] == grant["event"] and payment["grant"] == grant["id"]
                and payment["event"] in keys and grant["sequence"] < keys[payment["event"]]
                <= keys[decision["before_ref"]], "Return payment outside the active prefix")
    evidence = dict(proof=proof, previous=keys[grant["event"]], return_step=keys[payment["event"]] if payment else None)
    if payment:
        evidence.update(request=payment["request"], resolution=payment["resolution"])
    if omitted:
        return dict(evidence, status="withheld")
    require(row["control"] and row["control_use"]["mode"] == "adopt" and row["control_use"]["scope"] == scope
            and signature(offer["definition"], keys, sessions) == target["definition"],
            "Re-encounter changed its original target")
    chosen = arb["choice"]
    if row["question"] != chosen["question"] or chosen["action"] != row["action"]:
        return dict(evidence, status="other_reader" if chosen["action"] == row["action"] else "other_command",
                    eligible=row["ready"] and row["question"] in arb["ranking_ready"])
    use, answer, part = service(chosen, decision, check)
    require(row == chosen and use["grant"] == answer["grant"] == grant and use.get("return_receipt") == payment,
            "Selected a different permission")
    r = check["scoped_settlement"]
    paid = service_scope(use["question"], scope)
    fact, = [f for f in r["facts"] if f["scope"] == paid and f["reader"] == use["question"]]
    revised, = [u for u in r["updates"] if u["scope"] == paid]
    measurement = answer["result"].get("meter_motion")
    if decision.get("motion_application_version") in (1, 2, 3) and payment:
        require("application" in use and "motion_application" in r, "Missing paid application")
        evidence["forecasts"] = paid_forecasts(use, r["motion_application"], fact, keys)
    complete = (fact["eligible"] and fact["outcome"] == "supported" and revised["judgment"]["status"] == "supported"
                and answer["status"] == "supported" and answer["source_outside"] and not answer["scope_conflict"]
                and part["binding"] in ("located", "supported") and part["joint"] == "not_required"
                and bool(measurement and measurement["complete"]))
    return dict(evidence, status="dispatched", supported=complete, measurement=measurement,
                binding=part["binding"], joint=part["joint"], fact=fact, judgment=revised["judgment"],
                withdrawal=answer["withdrawal"])


def capture(directory, role, sequence, *, priority=None, reaudit_template=None):
    verified = checked_capture(directory, reaudit_template=reaudit_template)
    summary, public = verified["summary"], verified["public"]
    build, origin = summary["build"], summary["origin"]
    session = load(public / "learning/session.json")
    require(origin["status"] == "verified_bounded_launch" and summary["source_unchanged"]
            and (summary["WIN"] or summary["actual_actions"] == build["ordinary_action_budget"]),
            "Incomplete native launch")
    config = tomllib.loads((public / "agent.toml").read_text())
    policy = (contract(build, session, config, role, sequence) if priority is None else
              priority.policy(summary, session, config, role, sequence))
    policy["game"] = load(public / "arc-source.json")
    keys, sessions, groups, events, target, prefix = {}, {}, {}, [], None, None
    receipts = iter(verified["receipts"])
    domains = {row["event"]: row["control"] for row in summary["command_domains"]["rows"]}
    observer, payments = None, {}
    for step, seg, event, prior, after, decision, check in confirmed(public, float("inf")):
        receipt = next(receipts, None)
        ref, n = event["event_id"], event["sequence"]
        require(receipt and receipt["event"] == ref and receipt["response_sha256"] == event["response_blob"]
                and ref not in keys, "Missing original event")
        keys[ref] = n
        guid = sessions.setdefault(after["guid"], len(sessions))
        group = groups.setdefault(event["intervention_group"], len(groups))
        confirmed_by = verified["confirmed_origins"].get(ref)
        require(confirmed_by is None or confirmed_by in keys, "Future confirmation group")
        confirmation = keys.get(confirmed_by)
        visible = digest(dict(after, guid=guid))
        row = dict(seq=n, step=step, segment=seg, event=ref, command=command(event["action"]), prefix=prefix,
                   visible=visible, group=group, confirmation=confirmation, blob=event["response_blob"], encounter=None)
        prefix = digest([prefix, n, seg, group, confirmation, row["command"], visible])
        if decision:
            arb = decision["task_arbitration"]
            domain = domains.pop(ref)
            if n == sequence:
                target = granted(arb["choice"], decision, check, keys, sessions)
                if target:
                    observer = arb["choice"]["metered_offer"]["definition"]["target"]
                    target["verified"] = target["grant"]["id"] in domain["verified_grants"]
            if n > sequence:
                visit = encounter(decision, check, target, keys, sessions)
                row["encounter"] = visit
                if visit:
                    row["motion_observation"] = observe(observer, event, prior, after)
                    if visit["return_step"] is not None:
                        paid = payments.get(visit["resolution"])
                        require(paid and paid["outcome"] == "supported" and paid["independent"]
                                and paid["grant"] == target["grant"]["id"] and paid["request"] == visit["request"]
                                and paid["authority"] == target["grant"]["scope"]
                                and paid["previous"] == target["grant"]["event"]
                                and keys[paid["event"]] == visit["return_step"], "Unsettled or substituted return")
                    if visit["status"] == "dispatched":
                        require(domain["adopted"] == target["grant"]["id"] and domain["fact"] == visit["fact"]["id"],
                                "Adoption differs from the independently settled primary service")
                        visit["independent"] = bool(domain["verified"] and domain["qualified"] and target["verified"])
                        if "forecasts" in visit:
                            actual = row["motion_observation"]["phases"][-1]
                            sample = visit["forecasts"]["sample"]
                            require(actual["pixels"] == sample["actual"] and actual["meter"] == sample["observed"],
                                    "Post-dispatch meter or display was substituted")
            c = arb["choice"]
            scoped = check["scoped_settlement"]
            if settled := scoped.get("motion_payment"):
                require(settled["id"] not in payments and settled["event"] == ref, "Duplicate return")
                payments[settled["id"]] = settled
            row.update(choice=c["question"], winner=(c["source"], c["reason"], c["control"]),
                       outcome=observed(prior, after), seal=event["dispatch"]["decision_sha256"],
                       candidate_count=len(arb["candidates"]), ready_count=len(arb["ranking_ready"]),
                       question_count=len(check["question_settlement"]["questions"]),
                       request=scoped.get("motion_request"), payment=scoped.get("motion_payment"),
                       exclusions=len(decision.get("withheld_motions", [])), seconds=check["round_trip_seconds"])
            if priority is not None:
                priority.observe(row, decision, target, keys)
        events.append(row)
    if priority is not None:
        priority.finish()
    require(not domains and next(receipts, None) is None and events and events[-1]["step"] == summary["actual_actions"],
            "Incomplete native command chain")
    cost = summary["cost"]
    return dict(contract=digest(policy), chain=origin["receipt_chain_sha256"], target=target,
                **({"independent_recheck": summary["independent_recheck"]} if reaudit_template is not None else {}),
                build=build["git_commit"], case=build["case_sha256"], directory=str(directory.resolve()),
                budget=build["ordinary_action_budget"], game=summary["game_id"], actions=summary["actual_actions"],
                win=summary["WIN"], events=events,
                cost={k: cost[k] for k in ("cold_capture_through_close_seconds", "solver_usage", "stored_public_bytes")})


def compare(runs):
    ordered = [runs[k] for k in ROLES]
    baseline, masked, restored = ordered
    require(len({x["chain"] for x in ordered}) == 3 and len({x["contract"] for x in ordered}) == 1,
            "Reused, mixed or inconsistent native launch")
    require(len({(x["game"], x["build"], x["budget"]) for x in ordered}) == 1,
            "Different game, commit or ordinary budget")
    require(all(not row.get("exclusions") for run in (baseline, restored) for row in run["events"]),
            "Unrequested exclusion")
    observed_keys = ("seq", "step", "segment", "prefix", "visible", "command", "group", "confirmation")
    full_restore = len(baseline["events"]) == len(restored["events"]) and all(
        all(a[k] == b[k] for k in observed_keys)
        for a, b in zip(baseline["events"], restored["events"], strict=True))
    result = dict(commands_and_frames_restored=full_restore, first_exclusion=None, first_split=None,
                  matched_through=None, status="no_primary_motion_grant")
    if not all(x["target"] for x in ordered):
        if any(x["target"] for x in ordered):
            result["status"] = "unmatched_primary_motion_grant"
        result["grants"] = {role: bool(run["target"]) for role, run in runs.items()}
        return result
    identity = ("definition", "training", "proof", "measurement")
    if not all(all(x["target"][k] == baseline["target"][k] for k in identity) for x in ordered):
        return dict(result, status="different_original_validation")
    result["status"] = "no_reencounter"
    for a, b, c in zip(*(x["events"] for x in ordered)):
        if not all(a[k] == b[k] == c[k] for k in ("prefix", "seq", "step", "segment")):
            return dict(result, status="different_input_prefix")
        paid, cut, back = a["encounter"], b["encounter"], c["encounter"]
        if any((paid, cut, back)):
            if not (paid and cut and back and cut["status"] == "withheld" and b["exclusions"] == 1):
                return dict(result, status="different_activation")
            if not all(paid[k] == cut[k] == back[k] for k in ("proof", "previous", "return_step")):
                return dict(result, status="different_fresh_proof")
            if result["first_exclusion"] is None:
                result["first_exclusion"] = a["seq"]
                result["status"] = "permission_changed_only"
        if result["first_exclusion"] is None and a.get("winner") != b.get("winner"):
            return dict(result, status="different_preexisting_ranking")
        if a["command"] != c["command"] or a["visible"] != c["visible"] or a.get("winner") != c.get("winner"):
            return dict(result, status="restoration_diverged")
        if a["command"] != b["command"]:
            result["first_split"] = dict(sequence=a["seq"], ordinary=a["step"], recorded=a["command"],
                                         masked=b["command"], restored=c["command"],
                                         observations=[r.get("outcome") for r in (a, b, c)])
            if not paid or result["first_exclusion"] != a["seq"]:
                return dict(result, status="no_same_step_grant_effect")
            if paid["status"] != "dispatched" or back["status"] != "dispatched":
                return dict(result, status="different_command_without_primary_adoption")
            inspected = [row.get("motion_observation") for row in (a, b, c)]
            require(all(inspected), "Missing a paid observation at first command divergence")
            result["intervention"] = pair((a, b, c))
            if not paid["supported"] or not back["supported"] or any(
                    visit.get("independent") is not True for visit in (paid, back)) or any(
                    x["target"].get("verified") is not True for x in ordered):
                return dict(result, status="dispatch_without_independent_support")
            if "forecasts" in paid or "forecasts" in back:
                require("forecasts" in paid and "forecasts" in back, "Missing restored forecasts")
                if paid["forecasts"]["sample"] != back["forecasts"]["sample"]:
                    return dict(result, status="restored_forecasts_differ")
                result["forecasts"] = paid["forecasts"]["sample"]
            if paid["measurement"] != back["measurement"]:
                return dict(result, status="different_actual_cost_or_landing")
            return dict(result, status="confirmed_command_effect", returned=paid["return_step"] is not None)
        if not all(a[k] == b[k] == c[k] for k in ("visible", "group", "confirmation")):
            return dict(result, status="receipts_diverged_under_same_command")
        if paid and paid["status"] == "dispatched":
            result["status"] = "adopted_same_command"
        result["matched_through"] = a["seq"]
    if len({len(r["events"]) for r in ordered}) != 1:
        return dict(result, status="different_length_before_effect")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sequence", type=int, required=True)
    for role in ROLES:
        parser.add_argument("--"+role, type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    runs = {role: capture(getattr(args, role), role, args.sequence) for role in ROLES}
    result = compare(runs)
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(dict(sequence=args.sequence, result=result, runs=runs), handle, indent=2, ensure_ascii=False)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
