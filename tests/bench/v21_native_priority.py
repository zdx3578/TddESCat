"""Independently charge the first action changed by a prior paid motion service."""

import argparse
from collections import defaultdict
import json
from pathlib import Path

from scripts.v20_target_audit import require
from scripts.v21_metered_motion import EXCLUSIONS, PRIORITY_MASK
from scripts.v21_motion_priority import check_session
from tests.bench.v21_domain_matrix import command, digest
from tests.bench.v21_matched_motion import pair
from tests.bench.v21_native_motion import capture
from tests.bench.v21_native_withdrawal import ROLES, invariant


def contract(build, session, config, role, target):
    require(role in ROLES and type(target) is int and target > 0 and session.get("motion_priority_version") == 1,
            "Unknown priority experiment")
    check_session(config["execution"], session)
    for values in (build.get("diagnostic_overrides", {}), session, config["execution"]):
        require((EXCLUSIONS.intersection(values) == {PRIORITY_MASK}
                 and type(values.get(PRIORITY_MASK)) is int and values[PRIORITY_MASK] == target)
                if role == "masked" else not EXCLUSIONS.intersection(values), "Mismatched priority trial")

    def clean(d):
        return {k: v for k, v in d.items() if k != PRIORITY_MASK}

    return invariant(dict(build, diagnostic_overrides=clean(build.get("diagnostic_overrides", {}))),
                     clean(session), dict(config, execution=clean(config["execution"])), "recorded", None)


def question_domains(arb, comparison=None):
    """Compare voting attributes and the question partition. Local proof ids stay in each original."""
    questions = defaultdict(list)
    for p in arb["candidates"]:
        offer = {k: p[k] for k in ("source", "reason", "action", "unit", "unvisited", "contrast", "control",
                                   "separation", "information", "ready")}
        if p["source"] == "spatial":
            offer["site"] = p["subject"]
        questions[p["question"]].append(digest(offer))
    owners = {k: digest(sorted(items)) for k, items in questions.items()}

    def ranks(rank):
        choice = rank["choice"]
        return dict(eligible=sorted(owners[q] for q in rank["eligible"]),
                    branches=sorted(owners[q] for q in rank["branches"]),
                    choice=None if choice is None else (owners[choice["question"]], command(choice["action"])))

    actual = ranks(dict(branches=arb["branch_continuations"], eligible=arb["ranking_ready"], choice=arb["choice"]))
    result = dict(domain=digest(sorted(owners.values())), service=arb["service_index"], actual=actual)
    if comparison:
        require(actual == ranks(comparison["actual"]), "Dispatched ranking not independently reconstructed")
        result["alternative"] = ranks(comparison["alternative"])
    return result


class Trial:
    def __init__(self, service):
        self.service = service
        self.pending = defaultdict(list)

    def policy(self, summary, session, config, role, sequence):
        priority = summary["motion_priority"]
        require(type(self.service) is int and 0 < sequence < self.service and priority["version"] == 1,
                "Priority must follow the original authorization")
        for r in priority["receipts"]:
            self.pending[r["event"]].append(r)
        return contract(summary["build"], session, config, role, self.service)

    def observe(self, row, decision, target, keys):
        rows = self.pending.pop(row["event"], [])
        arb = decision["task_arbitration"]
        require(len(rows) == len(decision.get("motion_priority", ()))
                and command(arb["choice"]["action"]) == row["command"] and not row["exclusions"],
                "Unmatched priority receipt or different primary command")
        chosen = None
        for r in rows:
            p = r["payment"]
            related = bool(target and p["grant"] == target["grant"]["id"])
            require(r["sequence"] == row["seq"] and (not r["withheld"] or related),
                    "Intervention on an unrelated service")
            if not related:
                continue
            visit = row["encounter"]
            require(visit and chosen is None and r["primary"] == (visit["status"] == "dispatched")
                    and target["grant"]["scope"] == r["target"] and p["request"] == visit["request"]
                    and p["resolution"] == visit["resolution"] and keys[p["event"]] == visit["return_step"]
                    and keys[p["previous"]] == visit["previous"] and r["primary"] == (r["reader"] == row["choice"]),
                    "Receipt is not the paid reader")
            chosen = r
        if chosen is not None:
            row["priority"] = chosen
        if row["seq"] >= self.service:
            row["ballot"] = question_domains(arb, (chosen or {}).get("comparison"))

    def finish(self):
        require(not self.pending, "Detached priority rows")


def authorized(row):
    visit, priority = row.get("encounter"), row.get("priority")
    return bool(visit and priority and priority["primary"] and priority["status"] == "fresh"
                and not priority["issued"] and priority["first"] and not priority["withheld"]
                and visit["status"] == "dispatched" and visit["independent"] and visit["supported"]
                and visit["return_step"] is not None and visit.get("forecasts")
                and visit["forecasts"]["control"] == visit["fact"]["id"]
                and visit["fact"]["reader"] == priority["reader"] and visit["fact"]["scope"] == priority["scope"]
                and visit["fact"]["sequence"] == row["seq"] and visit["fact"]["event"] == row["event"])


def bound(row, paid, masked):
    """Only one independent payment may explain the changed first-service priority."""
    p = row.get("priority")
    if not p or "comparison" not in p:
        return False
    first = paid["priority"]
    main = paid["encounter"]
    record = dict(id=main["fact"]["id"], event=paid["event"], sequence=paid["seq"], retained=True)
    paths = main["forecasts"].get("supports")
    if paths:
        record.update(available=paths, read=paths[0])
    return (row["seq"] > paid["seq"] and p["status"] == "supported"
            and all(p[k] == first[k] for k in ("reader", "target", "scope", "payment"))
            and p["issued"] == [record]
            and p["withheld"] is masked and p["first"] is masked)


def method_update(first, later, previous_scopes=None, next_scopes=None):
    """Separate entering the score from a changed method and from a different prediction."""
    a, b = first["rows"], later["rows"]
    require([r["method"] for r in a] == [r["method"] for r in b] == ["same_site", "displacement"],
            "Forecast reader changed between the two applications")
    paid = []
    # Scope ids are local to the masked run. A learned strip and the
    # general renderer may agree on every pixel but do not share payments.
    require(previous_scopes is next_scopes is None or
            (previous_scopes and next_scopes and len(previous_scopes) == len(next_scopes) == len(a)),
            "Missing local motion prediction scopes")
    for i, (x, y) in enumerate(zip(a, b, strict=True)):
        require(x["prior"] == "new" and not x["prior_groups"], "Earlier service is not fresh")
        if previous_scopes and previous_scopes[i] != next_scopes[i]:
            require(x["method"] == "displacement" and ("member" in x or "member" in y)
                    and y["prior"] == "new" and not y["prior_groups"], "Forecast inherited another scope")
            paid.append(dict(method=y["method"], prior=y["prior"], groups=0, replaced_scope=True,
                             selected=y["method"] == later["preferred"]))
            continue
        require(("member" in x) == ("member" in y), "Mixed member and unrestricted prediction payments")
        valid = x["eligible"] and x["outcome"] in ("supported", "refuted")
        expected = x["outcome"] if valid else "unresolved"
        groups = int(valid and expected == "supported")
        require(y["prior"] == expected and y["prior_groups"] == groups, "Lost the earlier forecast outcome")
        paid.append(dict(method=y["method"], prior=y["prior"], groups=groups, selected=y["method"] == later["preferred"]))
    return dict(earlier=first["preferred"], later=later["preferred"], reads=paid,
                different_method=first["preferred"] != later["preferred"],
                different_predictions=b[0]["prediction"] != b[1]["prediction"])


def compare(runs, service):
    ordered = [runs[k] for k in ROLES]
    a0, _, c0 = ordered
    require(len({x["chain"] for x in ordered}) == 3 and len({x["contract"] for x in ordered}) == 1
            and len({(x["game"], x["build"], x["budget"]) for x in ordered}) == 1,
            "Mixed native builds, budgets, sessions or interventions")
    match = ("seq", "step", "segment", "prefix", "visible", "command", "group", "confirmation")
    restored = len(a0["events"]) == len(c0["events"]) and all(
        all(x[k] == z[k] for k in match) for x, z in zip(a0["events"], c0["events"], strict=True))
    result = dict(service=service, commands_and_frames_restored=restored, matched_through=None, first_split=None,
                  first_activation=None, status="no_origin")
    if not all(x["target"] and x["target"]["verified"] for x in ordered):
        return result
    if any(any(x["target"][k] != a0["target"][k] for k in ("definition", "training", "proof", "measurement"))
           for x in ordered):
        return dict(result, status="different_grant")
    paid = None
    result["status"] = "no_confirmed_application"
    for rows in zip(*(x["events"] for x in ordered)):
        a, b, c = rows
        n = a["seq"]
        if any(not a[k] == b[k] == c[k] for k in ("seq", "step", "segment", "prefix")):
            return dict(result, status="different_input_prefix")
        if any(a[k] != c[k] for k in match) or a.get("winner") != c.get("winner"):
            return dict(result, status="restoration_diverged")
        active = (b.get("priority") or {}).get("withheld", False)
        if n == service:
            if not all(authorized(r) for r in rows):
                return result
            paid = rows
            if any(len({digest(r["encounter"][k]) for r in rows}) != 1
                   for k in ("proof", "previous", "return_step", "measurement")) or len({
                       digest(r["encounter"]["forecasts"]["sample"]) for r in rows}) != 1:
                return dict(result, status="different_original_service")
            result.update(status="no_later_read", forecasts=a["encounter"]["forecasts"]["sample"],
                          original_command=a["command"], grant=a["encounter"]["previous"],
                          returned=a["encounter"]["return_step"])
        if active:
            if result["first_activation"] is None:
                result.update(first_activation=n, status="priority_read_same_command")
            if paid is None or not all(bound(r, s, role == "masked")
                                       for role, r, s in zip(ROLES, rows, paid, strict=True)):
                return dict(result, status="unmatched_service")
            if any(len({digest(r["encounter"][k]) for r in rows}) != 1 for k in ("proof", "previous", "return_step")):
                return dict(result, status="different_fresh_proof")
        if a["command"] != b["command"]:
            result["first_split"] = dict(sequence=n, ordinary=a["step"], commands=[r["command"] for r in rows],
                                         observations=[r.get("outcome") for r in rows])
            if not active or result["first_activation"] != n:
                return dict(result, status="split_without_same_step_priority")
            left, right, back = [r["ballot"] for r in rows]
            if (left != back or left["domain"] != right["domain"] or left["service"] != right["service"]
                    or left["actual"] != right.get("alternative") or left.get("alternative") != right["actual"]):
                return dict(result, status="ranking_not_reproduced")
            if not all(r["priority"]["comparison"]["changed_command"] and r["priority"]["comparison"]["changed_reader"]
                       for r in rows) or a["priority"]["primary"] or not b["priority"]["primary"] or c["priority"]["primary"]:
                return dict(result, status="no_direct_priority_effect")
            visit = b["encounter"]
            require(visit["status"] == "dispatched" and visit["fact"]["event"] == b["event"]
                    and visit["fact"]["id"] != paid[1]["encounter"]["fact"]["id"], "Reused payment as a new result")
            result["intervention"] = pair(rows, adoption="masked")
            result.update(qualifications=[len(r["ballot"]["actual"]["eligible"]) for r in rows],
                          repeat_supported=visit["supported"], repeat_independent=visit["independent"],
                          repeat_forecasts=visit["forecasts"]["sample"])
            earlier = paid[1]["encounter"]["forecasts"]
            result["method_update"] = method_update(earlier["sample"], result["repeat_forecasts"],
                                                    earlier.get("scopes"), visit["forecasts"].get("scopes"))
            return dict(result, status="confirmed_service_priority_effect")
        if any(a[k] != b[k] for k in ("visible", "group", "confirmation")):
            return dict(result, status="different_receipts")
        if not active and (a.get("winner") != b.get("winner") or a.get("ballot") != b.get("ballot")
                           or a.get("ballot") != c.get("ballot")):
            return dict(result, status="different_prior_ranking")
        result["matched_through"] = n
    if len({len(x["events"]) for x in ordered}) != 1:
        return dict(result, status="different_length")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--grant", type=int, required=True)
    parser.add_argument("--service", type=int, required=True)
    for role in ROLES:
        parser.add_argument("--" + role, type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--reaudit-masked-template", type=Path,
                        help="Reopen the masked launch with the exact original template and record both verdicts")
    args = parser.parse_args()
    runs = {role: capture(getattr(args, role), role, args.grant, priority=Trial(args.service),
                          reaudit_template=args.reaudit_masked_template if role == "masked" else None)
            for role in ROLES}
    result = compare(runs, args.service)
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(dict(grant=args.grant, service=args.service, result=result, runs=runs), handle,
                  indent=2, ensure_ascii=False)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
