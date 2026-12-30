"""The same proposed successor on both measured preparation outcomes."""
import numpy as np

from scripts.v22_operational import digest, require
from tests.bench.v22_dispatch_continuations import sealed
from tests.bench.v22_dispatch_paths import license_for
from tests.bench.v22_handoff_arms import continuous
from tests.bench.v22_handoff_scope import consequence
from tests.bench.v22_purpose_arms import immediate, obligation
from tests.bench.v22_reversible_arms import caller_claim, forecast_before, learning


def use(case, history, selected, actual):
    """The physical next command may serve a different question."""
    if not selected:
        return dict(same_command=False, used=False, reproduced=None)
    n = case["index"]+1
    entered = case["history_use"]["next"]
    same = n < len(history) and list(history[n]["action"]) == case["caller"]
    if entered and entered["status"] == "executed":
        require(same and entered["action"] == case["caller"] and entered["step"] == history[n]["step"]
                and entered["event"] == history[n]["event"], "unearned historical caller")
    return dict(same_command=same, used=bool(entered and entered["status"] == "executed"),
                reproduced=(actual == history[n]["response"] if same and actual else None))


def admission(first, status):
    return bool(status == "natural" and first["goal"] and not first["throughout"] and not first["endpoint"])


def branch(session, case, history, name):
    """An admissible measurement remains diagnostic even after a successful binding."""
    n, selected = case["index"], name == "selected"
    scope, offer = case["scope"], case["offer"]
    plan, job = case["plan"], obligation(offer)
    action, caller = case["arms"][name]["action"], case["caller"]
    require(plan["kind"] == offer["kind"] == "prepare" and offer["plan"]["caller"] == caller,
            "mismatched activation")
    prior = history[n-1]["response"]
    require(license_for(action, prior, case["remaining"]) == "eligible", "unavailable original command")
    basis = dict(case, before=plan["before"], selected=plan["selected"], alternative=plan["alternative"],
                 proof=dict(use=job))
    samples, predicted = forecast_before(basis, history[:n])
    proof, first = session.receive(case["game"], history[:n], action, existing=case["arms"][name])
    same = history[n]["response"] == first if selected else None
    out = dict(status=proof["status"], opening=action, proof=proof, reproduced=same, trace=[],
               progress=first["levels_completed"]-prior["levels_completed"] if first else None,
               record=use(case, history, selected, None))
    if not first or same is False or proof["status"] != "aligned" or not continuous(prior, first):
        return dict(out, status="divergent" if not first or same is False else "boundary")
    initial = prior["frame"][-1]
    out["first"] = immediate(prior, first, scope, job)
    out["first_error"] = int(np.count_nonzero(predicted[tuple(action)] != first["frame"][-1]))
    binding, guesses = caller_claim(basis, samples, prior, first, action, "isolated/"+proof["sha256"])
    legal = license_for(caller, first, case["remaining"]-1)
    eligible = admission(out["first"], binding["status"])
    permit = dict(seal=session.seal, previous=proof["sha256"], action=action, caller=caller,
                  activation=binding, permission=legal, eligible=eligible, granted=False)
    out["activation"] = permit
    if legal != "eligible":
        return dict(out, status=legal)
    require(guesses is not None, "missing forecast before caller")
    key = digest([case["game"], case["question"]["prefix"], name, "preparation"])
    path = session.path/(key+".json")
    stamp = sealed(path, permit, session.base is not None)
    prefix = [*history[:n], dict(action=tuple(action), response=first)]
    next_proof, after = session.receive(case["game"], prefix, caller, stamp=stamp, key=key)
    sealed(path, permit, False)
    out["trace"].append(dict(action=caller, forecast=stamp, certificate=next_proof))
    record = use(case, history, selected, after)
    out.update(record=record, progress=after["levels_completed"]-prior["levels_completed"] if after else None)
    if not after or record["reproduced"] is False:
        return dict(out, status="divergent")
    if next_proof["status"] != "aligned" or not continuous(first, after):
        return dict(out, status="boundary")
    goal = consequence(scope, initial, first["frame"], after["frame"], job)
    before = sum(initial[y][x] == value for x, y, value in job["output"])
    goal.update(total=len(job["output"]), initial=before, ready=sum(
        first["frame"][-1][y][x] == value for x, y, value in job["output"]))
    require(goal["achieved"]-before == goal["net"], "wrong original target or extension")
    meter = learning(*guesses, after["frame"][-1], job["output"])
    result = dict(goal=goal, eligible=eligible, progress=out["progress"], errors=meter["all"]["updated"], loss=meter)
    return dict(out, status="complete", result=result)


def paired(left, right):
    if not left["reproduced"] or any(r["status"] != "complete" for r in (left, right)):
        return None
    a, b = left["result"], right["result"]
    x, y = a["goal"], b["goal"]
    return dict(progress=a["progress"]-b["progress"], both=a["eligible"] and b["eligible"],
                compatible=int(a["eligible"] and x["compatible"])-int(b["eligible"] and y["compatible"]),
                net=x["net"]-y["net"], hits=x["achieved"]-y["achieved"],
                extra_outside=x["net_outside"]-y["net_outside"], errors=a["errors"]-b["errors"])
