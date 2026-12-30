"""Score a measured early deletion only once at the original prefix."""
import numpy as np

from scripts.v22_operational import require
from scripts.v22_route_scope import measure
from tests.bench.v22_dispatch_audit import read_invoice
from tests.bench.v22_dispatch_probes import branch_key
from tests.bench.v22_dispatch_witnesses import leading


def extra(plan, label, before, arm, frames):
    predicted = np.asarray(before).copy()
    for x, y, value in plan["predicted"][label]:
        predicted[y, x] = value
    external = arm["external"]
    return dict(errors=int(np.count_nonzero(predicted != frames[-1])),
                cells=int(predicted.size), frames=len(frames),
                outside_touched=external["touched"], outside_restored=external["restored"],
                unexpected=external["unpredicted_write"], wrong_colour=external["wrong_colour"],
                throughout_checked=arm["throughout"]["checked"], endpoint_checked=arm["endpoint"]["checked"])


def contrast(plan, scope, prior, original, paid):
    """Arbiter effect and achieved generated effect have different denominators."""
    (a, first), (b, second) = paid
    require(a["guid"] and b["guid"] and a["guid"] != b["guid"]
            and a["card"] and b["card"] and a["card"] != b["card"] and plan["selected"] != plan["without"],
            "not a contrast")
    comparable = all(proof["status"] == "aligned" for proof, _ in paid)
    reproduced = first is not None and first == original
    progress = [reply["levels_completed"]-prior["levels_completed"] if reply is not None else None for _, reply in paid]
    reported = dict(comparable=comparable, reproduced=reproduced, direct=False, progress=None,
                    target=None, safe=None, outside=None)
    if leading(plan):
        data = dict(progress=progress, comparable=comparable, reproduced=reproduced,
                    **{name: plan[name] for name in ("id", "prefix", "selected", "alternative")})
        values, meta = {}, {}
        if comparable and reproduced:
            before = prior["frame"][-1]
            for label, (_, reply) in zip(("selected", "alternative"), paid, strict=True):
                frames = reply["frame"]
                values[label] = measure(scope, plan, before, frames, label)
                meta[label] = extra(plan, label, before, values[label], frames)
        reported = read_invoice(plan, data, values)
        for label, info in meta.items():
            reported[label].update(info)
    reported.update(proofs=[a, b], levels=progress,
                    arbiter_progress=(progress[0]-progress[1]) if reproduced and None not in progress else None)
    return reported


def bind(job, scopes, outputs):
    """Do not use a comparison against the losing proposal as an early-removal branch."""
    result, history, plans = job
    by_event = {event["event"]: n for n, event in enumerate(history)}
    by_plan = {p["id"]: p for p in plans}
    used = set()
    for row in result["rows"]:
        request = row.get("request")
        if not request or not request["changed"] or not request["pair_id"]:
            continue
        pair = request["pair_id"]
        plan = by_plan[pair]
        scope, demand = scopes[pair]
        require(demand is request and request["pair"] is None and request["direct"] is leading(plan),
                "duplicate or misattributed charge")
        keys = [branch_key(result["game"], row["prefix"], request[k]) for k in ("selected", "without")]
        if not all(k in outputs for k in keys):
            continue
        require(used.isdisjoint(keys), "duplicate control credit")
        used.update(keys)
        n = by_event[row["event"]]
        actual = history[n]["response"]
        report = contrast(plan, scope, history[n-1]["response"], actual, [outputs[k] for k in keys])
        require((not report["reproduced"] or report["levels"][0] == row["progress"])
                and (report["target"] is None or request["current"] is not None and all(
                    report["selected"][k] == v for k, v in request["current"].items())),
                "re-execution differs from original receipt")
        request["pair"] = report
    return used
