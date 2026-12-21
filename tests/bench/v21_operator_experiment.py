"""Find the first change to a frozen round. No outcomes for the new policy."""
import argparse
import json
from pathlib import Path

from scripts.v20_target_audit import load, require
from scripts.v21_operator_monitor import contrast_context, feedback, judge, probe, reopen
from scripts.v21_response_operator import OperatorAudit, Screen, forecast, settle
from tests.bench.check_real_public import frozen_history_priority, frozen_offer_ranking


def compare(arb, rows, before, context=None):
    if not arb or not arb.get("action_comparison_version"):
        return None
    require("operator_experiment" not in (arb.get("comparison") or {}), "Use a passive capture")
    offers = [p.copy() for p in arb["candidates"] if p["ready"]]
    priority = frozen_history_priority(arb)
    ready = set(arb.get("ranking_ready", arb["ready"]))
    for p in offers:
        value = probe(rows, before, p, context=context)
        if value:
            p["operator_probe"] = value
    # A fresh round already contains all legal alternatives. Any reopened
    # candidate is outside this set, so this cannot change a fresh round.
    added = reopen(arb, offers, ready, priority, True)
    if not added:
        return None
    old = frozen_offer_ranking([p for p in arb["candidates"] if p["ready"]], ready, arb["service_index"],
                               priority=priority, compatible=True, arbitration=arb, check_report=True)[0]
    require(old == arb["choice"], "Passive ranking changed")
    active = dict(arb, candidates=offers, comparison=dict(arb["comparison"], operator_experiment=dict(reopened=added)))
    new = frozen_offer_ranking(offers, ready | set(added), arb["service_index"], priority=priority, compatible=True,
                               arbitration=active)[0]
    require("operator_probe" in new and old["action"] != new["action"], "Wrong replacement")
    return dict(without=old["action"], with_probe=new["action"], evidence=new["operator_probe"], unissued_outcome=None)


def first_change(public, version):
    history = OperatorAudit()
    session = dict(response_operator_version=version, operator_monitor_version=1)
    prior = previous = None
    n = 0
    for path in sorted((public / "events").glob("*.json")):
        event = load(path)
        require(event["before_ref"] == previous and event["completion"] == "confirmed", "Incomplete capture")
        previous = event["event_id"]
        cmd = event["action"]
        if cmd["id"]:
            n += 1
            decision = load(public / "decisions" / f'c{event["sequence"]:09d}.json')
            require(decision["action"] == cmd and decision["before_ref"] == event["before_ref"], "Unbound decision")
            current = Screen(prior["frame"][-1])
            context = contrast_context(history.history, current) if version >= 13 else None
            trial = compare(decision.get("task_arbitration"), history.monitor.rows, event["before_ref"], context)
            if trial:
                return dict(game=public.parent.name, step=n, **trial)
            hypothesis = forecast(history.history, event["before_ref"], current,
                                  (cmd["id"], cmd.get("x", -1), cmd.get("y", -1)), version=version)
            frozen = judge(history.monitor.rows, hypothesis)
        blob = event["response_blob"]
        response = load(public / "blobs" / blob, blob)
        if cmd["id"]:
            check = settle(hypothesis, event, prior, response)
            verified = feedback(frozen, check, prior, response)
            history.verify(session, dict(query_batch=dict(transfer=False), response_operator=hypothesis,
                                         operator_judgment=frozen), dict(response_operator=check,
                                         operator_judgment=verified), event, prior, response)
        else:
            history = OperatorAudit()
        prior = response
    return dict(game=public.parent.name, step=None, through=n)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", nargs="+", type=Path)
    parser.add_argument("--version", type=int, choices=range(10, 14), default=10)
    args = parser.parse_args()
    for public in args.public:
        print(json.dumps(first_change(public, args.version)), flush=True)
