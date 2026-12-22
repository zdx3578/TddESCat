"""Join recorded operator calls and audit a click-domain change on the same paid commands.

The two populations are deliberately separate. Re-evaluating a dispatched command
with a newer program cannot attribute its issuance to that program.
"""
import argparse
import hashlib
import json
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path

from scripts.v14_public_prefix import (confirmed_public_response, continuous_history, read_public_check,
                                       read_public_decision, receipt_boundary)
from scripts.v20_target_audit import load, require
from scripts.v21_response_operator import OperatorAudit, encoded
from tests.bench.v21_operator_replay import take_capture, verify


def digest(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def command(action):
    return action["id"], action.get("x", -1), action.get("y", -1)


def capture(public):
    identity = load(public.parent.parent / "identity.json")
    session = load(public / "learning/session.json")
    return dict(game=load(public / "arc-source.json")["game_id"], commit=identity["git_commit"],
                solver=identity["solver_sources"], session=digest(session),
                version=session["response_operator_version"])


def confirmed(public, limit):
    """Read the dispatch and predecessor binding before opening each public response."""
    previous = prior = None
    step = segment = 0
    for path in sorted((public / "events").glob("*.json")):
        event = load(path)
        if event["sequence"] > limit:
            break
        name = event["command_ref"] + ".json"
        request = load(public / "commands" / name)
        require(path.stem == event["event_id"] and event["completion"] == "confirmed"
                and request["command_id"] == event["command_ref"] and request["http_status"] == 200
                and request.get("dispatch") == event.get("dispatch")
                and all(request[key] == event[key] for key in ("event_id", "sequence", "before_ref", "completion",
                                                             "request_sha256", "response_blob", "prediction_ref"))
                and hashlib.sha256(request["request_body"].encode()).hexdigest() == event["request_sha256"]
                and event["before_ref"] == (previous and previous["event_id"])
                and (previous is None or previous["sequence"] + 1 == event["sequence"]), "Broken command chain")
        decision = check = None
        if event["action"]["id"]:
            step += 1
            seal = event["dispatch"]
            require(prior is not None and seal["before_response"] == previous["response_blob"]
                    and hashlib.sha256((public / "decisions" / name).read_bytes()).hexdigest() == seal["decision_sha256"]
                    and hashlib.sha256((public / "predictions" / name).read_bytes()).hexdigest() == seal["prediction_sha256"],
                    "Changed pre-action operands")
            decision = read_public_decision(public, name)
            require(decision["action"] == event["action"] and decision["before_ref"] == event["before_ref"]
                    and decision["command_id"] == event["command_ref"], "Changed dispatched command")
        response = confirmed_public_response(public, event, request)
        if decision:
            check = read_public_check(public, name)
            require(check["event_ref"] == event["event_id"], "Detached check")
        yield step, segment, event, prior, response, decision, check
        if not continuous_history(event, prior, response):
            segment += 1
        previous, prior = event, response


def attribution(judgment, comparison):
    plan = judgment.get("projection")
    regulation = judgment.get("regulation")
    result = judgment.get("regulation_result")
    revised = bool(regulation and regulation["reason"] == "revised")
    def loss(arm):
        score = result[arm]
        return Fraction(score["numerator"], score["denominator"])

    return dict(projected=bool(plan), modified=bool(plan and plan["call"]["mode"] == "modified"),
                compared=bool(regulation), revised=revised,
                improved=bool(revised and result and loss("selected") < loss("reference")),
                worse=bool(revised and result and loss("selected") > loss("reference")),
                nonempty=bool(regulation and any(r["key"] for r in regulation["readings"])),
                experiment=bool((comparison.get("operator_experiment") or {}).get("changed_command")))


def recorded(public, limit):
    """Use the source release, including its recorded active modifier and feedback."""
    source = capture(public)
    session = load(public / "learning/session.json")
    history, events = OperatorAudit(), []
    indices = defaultdict(list)
    for step, segment, event, prior, response, decision, check in confirmed(public, limit):
        if not decision:
            history.reset(prior, response, event)
            continue
        history.verify(session, decision, check, event, prior, response)
        j = check.get("operator_judgment")
        row = dict(step=step, segment=segment, event=event["event_id"], before=event["before_ref"],
                   command=command(event["action"]), response=event["response_blob"], dispatch=event["dispatch"])
        if j:
            comp = (decision.get("task_arbitration") or {}).get("comparison") or {}
            flags = attribution(j, comp)
            for key, active in flags.items():
                if active:
                    indices[key].append(step)
            plan = j.get("projection")
            r = j.get("regulation")
            row.update(flags=flags, status=j["status"], quiet=j["quiet"], method=r and r["policy"],
                       result=j.get("regulation_result"), projection_loss=j.get("projection_loss"),
                       epoch=plan and plan["epoch"], modifier=plan and plan["active"] and plan["active"]["claims"])
        events.append(row)
    require(events, "No paid commands")
    return dict(source=source, events=events, indices=dict(indices))


def paired(left, right, old, new):
    """Keep the writes identical even on an abstention. The switch affects eligibility only."""
    def fixed(prediction):
        return {k: v for k, v in prediction.items() if k not in ("domain", "scope", "status")}

    require(encoded(fixed(left)) == encoded(fixed(right)), "Domain switch changed predicted edits")
    if left["status"] == right["status"]:
        require(encoded(old) == encoded(new), "Domain switch changed an unchanged status")
    require(old["event"] == new["event"] and old["changed"] == new["changed"]
            and (old["status"] == new["status"] or "abstained" in (old["status"], new["status"])),
            "Incompatible settlements for the same write")
    return dict(without=old["status"], enabled=new["status"], before_scope=left["scope"],
                after_scope=right["scope"], domain=right.get("domain"),
                writes=[part["writes"] for part in right["parts"] if part["kind"] == "clock"],
                common=digest(fixed(right)))


def matrix(groups):
    cells = {k: {v: [] for v in ("supported", "refuted", "abstained")}
             for k in ("supported", "refuted", "abstained")}
    separate = defaultdict(list)
    opportunities = Counter()
    population = Counter()
    for index, group in enumerate(groups):
        for row in group["events"]:
            key = [index, row["step"]]
            if "julia_pair" in row:
                group_name = (row["domain_probe"] or {}).get("opportunity", "legacy")
                population[group_name] += 1
                if row["julia_pair"]:
                    population["julia_pairs"] += 1
            if row.get("separate"):
                separate[row["separate"]].append(key)
                continue
            cells[row["without"]][row["enabled"]].append(key)
            opportunities[row["opportunity"]] += 1
    return dict(cells=cells, separate=dict(separate), opportunities=dict(opportunities),
                population=dict(population))


def audit_capture(public, batch, limit, *, reviews=False, legacy_domain_log=False):
    source = capture(public)
    pairs, events = [], []
    verify(public, batch, limit, reviews=reviews, domain_pairs=pairs, legacy_domain_log=legacy_domain_log)
    require(len(pairs) == len(batch), "No domain switch in this replay")
    for step, segment, event, prior, response, decision, _ in confirmed(public, limit):
        if not decision:
            events.append(dict(step=step, segment=segment, event=event["event_id"], separate="reset"))
            continue
        row = batch[step-1]
        prediction = row["prediction"]
        version = prediction["version"]
        require(version >= 42, "No domain switch in this replay")
        before, cmd = event["before_ref"], command(event["action"])
        old, original = pairs[step-1]
        require(old["before"] == before and tuple(old["command"]) == cmd and original["event"] == event["event_id"],
                "Domain pair lost its original dispatch")
        new = row["check"]
        boundary = receipt_boundary(event, prior, response)
        separate = boundary if boundary != "continuous" else "isolated" if cmd[0] == 7 else None
        if new["status"] == "boundary" and not separate:
            separate = "incomparable"
        eligible = (cmd[0] == 6 and not prediction["sources"] and prediction["phase"] is None
                    and prediction["parts"] and all(p["kind"] == "clock" for p in prediction["parts"]))
        opportunity = "explained" if "domain" in prediction else "no_explanation" if eligible else "not_applicable"
        probe = row.get("domain_probe")
        events.append(dict(step=step, segment=segment, event=event["event_id"], before=before, command=cmd,
                           domain_probe=probe, julia_pair=row["domain_removed"] is not None,
                           response=event["response_blob"], dispatch=event["dispatch"], replay=version, separate=separate,
                           opportunity=opportunity, **paired(old, prediction, original, new)))
    return dict(source=source, events=events)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reviews", action="store_true")
    parser.add_argument("--replay", type=Path)
    parser.add_argument("--legacy-domain-log", action="store_true")
    parser.add_argument("--limit", type=int, required=True)
    parser.add_argument("public", type=Path, nargs="+")
    args = parser.parse_args()
    if args.replay:
        rows = defaultdict(list)
        for line in args.replay.read_text().splitlines():
            row = json.loads(line)
            rows[row["game"]].append(row)
        groups = [audit_capture(p, take_capture(rows, p, args.limit), args.limit, reviews=args.reviews,
                                legacy_domain_log=args.legacy_domain_log)
                  for p in args.public]
        require(not rows, "Unverified games")
        print(json.dumps(dict(mode="paid_command_replay", groups=groups, **matrix(groups))))
    else:
        print(json.dumps(dict(mode="recorded", groups=[recorded(p, args.limit) for p in args.public])))


if __name__ == "__main__":
    main()
