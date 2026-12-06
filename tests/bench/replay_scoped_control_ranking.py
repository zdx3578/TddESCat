"""Recompute the scoped control history and the ranking after its counterexample."""

import argparse
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

from scripts.v14_control_qualification import checked_control_ranking, checked_control_results
from scripts.v14_public_validation import check_ledger


def replay(packet):
    receipts = {}
    previous = None
    for row in packet["entries"]:
        event, raw = row["event"], row["response"]
        body = json.dumps(raw, ensure_ascii=False, separators=(",", ":")).encode()
        if (event["before_ref"] != previous or event["sequence"] != len(receipts)+1
                or event["action"] != raw["action_input"] or event["response_blob"] != sha256(body).hexdigest()):
            raise ValueError("Control trace changed its consecutive public receipts")
        previous = event["event_id"]
        receipts[previous] = event, raw

    registry, decisions = {}, []

    def reject(call, message):
        try:
            call()
        except ValueError as error:
            if message in str(error):
                return 1
            raise
        raise ValueError("Accepted a changed scoped control ranking")

    rejected = 0
    for row in packet["packets"]:
        event, response = receipts[row["event"]["event_id"]]
        _, prior = receipts[event["before_ref"]]
        decision, check, prediction = row["decision"], row["check"], row["prediction"]
        if (event,prior,response) != (row["event"],row["prior"],row["response"]):
            raise ValueError("Control ranking substituted its confirmed public receipt")

        def rank(d=decision, p=prediction):
            return checked_control_ranking(d,check,p,event,prior,receipt=receipts.__getitem__,registry=registry)

        result = rank()
        retired_questions = [p["question"] for p in result["retired"]]
        pending = set(decision["pending_before"])
        after = check_ledger(decision,check,event,prior,response,pending,
                             prior_sequence=receipts[event["before_ref"]][0]["sequence"],retired_controls=retired_questions)
        if result["retired"]:
            retired, = result["retired"]
            if retired["question"] not in pending or retired["question"] in after:
                raise ValueError("A retired scope remained pending after confirmation")
            changed = deepcopy(decision)
            candidate = next(p for p in changed["task_arbitration"]["candidates"] if p.get("control_refutation"))
            candidate["ready"] = True
            rejected += reject(lambda: rank(changed), "escaped its original public counterexample")
            changed = deepcopy(decision)
            changed["task_arbitration"]["retired_controls"] = []
            rejected += reject(lambda: rank(changed), "lost from the original service round")
            changed = deepcopy(decision)
            candidate = next(p for p in changed["task_arbitration"]["candidates"] if p.get("control_refutation"))
            candidate["control_refutation"]["refutation"]["event"] = "adopted"
            rejected += reject(lambda: rank(changed), "escaped its original public counterexample")
            without = set(prediction["event_reads"]) - {retired["refutation"]["event"]}
            rejected += reject(lambda: rank(p=dict(prediction,event_reads=sorted(without))),
                               "escaped its original public counterexample")
            alternate, = result["available"]
            without = set(prediction["event_reads"]) - {alternate["grant_event"]}
            rejected += reject(lambda: rank(p=dict(prediction,event_reads=sorted(without))),
                               "did not read its original grant")
            changed = deepcopy(decision)
            candidate = next(p for p in changed["task_arbitration"]["candidates"] if p.get("control_refutation"))
            candidate["control_use"] = dict(scope=candidate.pop("control_refutation")["scope"],mode="validate",grant=None)
            rejected += reject(lambda: rank(changed), "refuted control scope re-entered arbitration")
            changed = deepcopy(decision)
            changed["spatial_experiment"]["destination"] = [3,1]
            rejected += reject(lambda: rank(changed), "changed its original outputs")
            changed = deepcopy(decision)
            changed["task_arbitration"]["ranking_ready"] = []
            rejected += reject(lambda: rank(changed), "did not select its recorded public action")
        confirmed = checked_control_results(decision,check,prediction,event,prior,response,(),(),
            receipt=receipts.__getitem__,registry=registry,groups={},before_typed=(),typed=(),required=True)[decision["task_arbitration"]["choice"]["question"]]
        if not confirmed["verified"]:
            raise ValueError("Control example lacks its independent response read")
        decisions.append(dict(result, confirmation=confirmed["receipt"]))
    first, adopted, alternate, counterexample, next_choice = decisions
    first_grant = first["confirmation"]["admitted"]
    other_grant = alternate["confirmation"]["admitted"]
    refutation = counterexample["confirmation"]["withdrawal"]
    retired, = next_choice["retired"]
    preserved, = next_choice["available"]
    if (adopted["confirmation"]["grant"] != first_grant or adopted["confirmation"]["status"] != "supported"
            or refutation["grant"] != first_grant["id"] or retired["refutation"] != refutation
            or next_choice["confirmation"]["grant"] != other_grant or preserved["grant"] != other_grant["id"]
            or next_choice["confirmation"]["status"] != "supported"
            or next_choice["selected"]["question"] != preserved["question"]
            or next_choice["selected"]["action"] != retired["action"]):
        raise ValueError("The original control use and its alternative do not form a verified history")
    return dict(first=first["event"],adopted=adopted["event"],counterexample=counterexample["event"],
                retained=other_grant["event"],selected=next_choice["event"],action=retired["action"],
                corruptions_rejected=rejected)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("packet", type=Path)
    print(json.dumps(replay(json.loads(parser.parse_args().packet.read_bytes()))))
