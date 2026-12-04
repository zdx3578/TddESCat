"""Independently settle native frontier preparation captures from the public receipts."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from scripts.v14_public_validation import checked_frontier_preparations, checked_question_outcomes
from tests.bench.v14_program_process import CoverageHistory


def replay(packet):
    raw = packet["raw"]
    receipts = {row["event"]["event_id"]: (row["event"],row["response"]) for row in raw}
    event, response = receipts[raw[-1]["event"]["event_id"]]
    _, prior = receipts[event["before_ref"]]
    history = CoverageHistory()
    for row in raw[:-1]:
        descriptor, after = row["event"],row["response"]
        if not descriptor["action"]["id"]:
            history.previous = None
            continue
        _, before = receipts[descriptor["before_ref"]]
        history.consume(descriptor,{},{},before,after)
    original, check, question = packet["decision"],packet["check"],packet["question"]

    def audit(decision, settled, prediction):
        answers = checked_frontier_preparations(decision,event,prior,response,receipts.__getitem__,history,{},required=True)
        outcomes = checked_question_outcomes(decision,settled,event,prior,response,(),(),
                                             prediction=prediction,frontier_preparations=answers)
        return outcomes[question]

    result = audit(original,check,packet["prediction"])

    def changed(change):
        decision = deepcopy(original)
        contract = next(row for row in decision["question_contracts"] if row["question"]==question)
        offer = next(row for row in decision["task_arbitration"]["candidates"] if row["question"]==question)
        change(contract["frontier_preparation"])
        offer["frontier_preparation"] = contract["frontier_preparation"]
        return decision

    missing = deepcopy(original)
    for row in missing["question_contracts"]:
        row.pop("frontier_preparation",None)
    wrong = deepcopy(check)
    answer = next(row["frontier_preparation_answer"] for row in wrong["question_settlement"]["questions"]
                  if row["question"]==question)
    answer["matched"] = not answer["matched"]
    mutations = [
        (missing,check,packet["prediction"],"lost its frozen path"),
        (changed(lambda p: p.update(successor_scope="guaranteed")),check,packet["prediction"],"changed the frozen"),
        (changed(lambda p: p["steps"][0].update(observed=99)),check,packet["prediction"],"observation group"),
        (changed(lambda p: p["steps"][0].update(before="different-receipt")),check,packet["prediction"],"witnessed successor"),
        (changed(lambda p: p["question"].update(action={"id": 9})),check,packet["prediction"],"unavailable"),
        (changed(lambda p: p["question"].update(action={"id": 2})),check,packet["prediction"],"experiment identity"),
        (original,wrong,packet["prediction"],"own frozen receipt"),
        (original,check,dict(packet["prediction"],event_reads=[]),"own frozen receipt"),
    ]
    for decision, settled, prediction, message in mutations:
        try:
            audit(decision,settled,prediction)
        except ValueError as exc:
            if message in str(exc):
                continue
            raise
        raise ValueError("Accepted a changed frontier preparation capture")
    return dict(event=event["event_id"],outcome=result,mutations_rejected=len(mutations))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("capture",type=Path)
    rows = [replay(packet) for packet in json.loads(parser.parse_args().capture.read_bytes())]
    if {tuple(row["outcome"]) for row in rows} != {
            ("resolved","frontier_step_observed"),("resolved","frontier_step_refuted")}:
        raise ValueError("Capture must distinguish a witnessed match from a contrary receipt")
    print(json.dumps(rows))
