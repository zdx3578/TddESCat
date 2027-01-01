"""Small independent evaluator for frozen integer terms, with no synthesis hooks."""

from itertools import product
from operator import add, eq, le, sub
from tests.bench.v21_unseen_protocol import require
from tests.bench.v22_directed_live import sha


def run(term, row):
    name, *args = term
    if name == "get":
        (k,) = args
        require(type(k) is int and 0 <= k < len(row), "bad read")
        return row[k]
    if name == "lit":
        (v,) = args
        require(type(v) is int, "bad literal")
        return v
    if name == "case":
        test, x, y = args
        v = run(test, row)
        require(type(v) is bool, "condition is not a predicate")
        return run(x if v else y, row)
    f = {"eq": eq, "le": le, "add": add, "sub": sub}[name]
    a, b = (run(x, row) for x in args)
    require(type(a) is int and type(b) is int, "bad operands")
    return f(a, b)


def expand(program, points):
    if "gap" in program:
        return [], True
    data = points
    if program["detailed"]:
        y, x = zip(*points)
        rest = (len(points), min(y), min(x), max(y), max(x))
        data = [(*u, j, *rest) for j, u in enumerate(points)]

    def column(term):
        z = tuple(run(term, row) for row in data)
        return z if all(type(a) is int and 0 <= a < 64 for a in z) else None

    a, b = [[column(t) for t in group] for group in program["programs"]]
    # Methods yield complete paired results. Independent alternatives
    # in one field are never tied to a choice in the other field.
    choices = zip(a, b, strict=True) if program["method"] else product(set(a), set(b))
    invalid = False
    outputs = set()
    for y, x in choices:
        if x is None or y is None:
            invalid = True
        else:
            proposed = set(zip(y, x))
            if len(proposed) != len(data):
                invalid = True
            else:
                outputs.add(sha(sorted(proposed)))
    return sorted(outputs), invalid


class Predictions:
    def __init__(self):
        self.seen = {}
        self.plans = {}
        self.cache = {}

    def verify(self, site, actor, settled, cmd, points, plan_index, cut):
        for plan in actor["plans"]:
            require(plan["site"] == site and plan["event"] == actor["event"], "wrong plan generation")
            identity = sha(plan["port"])
            evidence = self.seen.get(identity, {})
            require(set(plan["evidence"]) == set(evidence.values()), "wrong construction history")
            self.plans[identity] = plan["id"]
        for row in actor["offers"]:
            require(row["fibres"].keys() == points.keys(), "unregistered fibre")
            for label, v in row["fibres"].items():
                identity = sha([row["command"], int(label)])
                if identity not in self.seen:
                    require(
                        v["state"] == "prior"
                        and "plan" not in v
                        and not v["undefined"]
                        and v["alternatives"] == [sha(points[label])],
                        "bad initial forecast",
                    )
                    continue
                pid = v["plan"]
                plan = plan_index[pid]
                require(
                    pid == self.plans[identity]
                    and v.get("method") == plan.get("method")
                    and not (cut and plan.get("paths")),
                    "stale or foreign program",
                )
                key = (pid, sha(points[label]))
                if key not in self.cache:
                    self.cache[key] = expand(plan, points[label])
                results, bad = self.cache[key]
                state = plan.get("gap") or (
                    "undefined"
                    if bad
                    else "disagreement"
                    if len(results) != 1
                    else "generated"
                    if plan["method"]
                    else "synthesized"
                )
                require(
                    v["state"] == state and v["alternatives"] == results and v["undefined"] is bad,
                    "different execution",
                )
        for label, item in settled["settlements"].items():
            identity = sha([cmd, int(label)])
            history = self.seen.setdefault(identity, {})
            before = sha(points[label])
            require(item["new_input"] is all(a != before for a, b in history), "reused training point")
            history.setdefault((before, item["actual"]), actor["event"])
