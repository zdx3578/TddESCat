"""Reopen the sealed branches and assess complete members against their first deadline."""
import argparse
import gzip
import json
from pathlib import Path

from scripts.v22_forks import file_digest
from scripts.v22_operational import require
from tests.bench.v22_dispatch_audit import classify_effect
from tests.bench.v22_dispatch_continuations import sealed
from tests.bench.v22_dispatch_schedule import attest
from tests.bench.v22_public_control_forks import Forks
from tests.bench.v22_public_control_study import study
from tests.bench.v22_public_control_value import aggregate, baseline, changes, membership, obligation, withdrawn


EFFECT = ("target", "members", "matched", "safe", "throughout", "endpoint", "outside", "read_changes")
PURPOSE = ("initial", "hits", "total", "maintained", "restored", "new", "lost", "still_missing",
           "net", "complete", "newly_complete", "outside", "visits", "transient", "preconditions")


def horizon(row, responses, level, expected=None, *, length=None):
    """A physical boundary can pay progress without supplying a comparable picture."""
    require(len(responses) == 1+sum("certificate" in s for s in row["trace"]), "missing or excess physical reply")
    valid = responses[0] is not None and (expected is None or responses[0] == expected)
    require(length is None or row["status"] != "complete" or len(responses) == length+1, "wrong deadline")
    at_stop = length and len(responses) == length+1 and row["status"] == "boundary"
    final = valid and row["reproduced"] is not False and (row["status"] == "complete" or at_stop)
    return dict(first=responses[0]["levels_completed"]-level if valid else None,
                later=responses[-1]["levels_completed"]-level if final else None,
                verified=valid if expected is not None else None)


def gross(goal, start, fixed, receipts):
    frames = [f for step in (*fixed, *receipts) for f in step["frame"]]
    return membership(goal, start, frames)


def compare(a, b):
    out = dict(progress=changes(a["progress"], b["progress"], ("first", "later")))
    for label in ("immediate", "deadline", "residual"):
        out[label] = changes(a[label], b[label], EFFECT if label == "immediate" else PURPOSE)
    return out


def side(case, stream, rows, reports, label, replies):
    n = case["index"]
    i = baseline(case, stream, rows)
    kind = case["offer"]["kind"]
    data = reports[label]
    active = label == "selected"
    base = stream[i]["response"]
    prior = stream[n-1]["response"]
    scheduled = 1 if kind == "prepare" else len(case["continuation"])
    progress = horizon(data, replies, prior["levels_completed"], stream[n]["response"] if active else None,
                       length=scheduled)
    immediate = classify_effect(reports["initial"].get(label))
    # Only the first deadline belongs to the prepared target. The rest is a
    # fixed-command diagnostic, with a separate, possibly longer deadline.
    result = dict(action=data["opening"], progress=progress, status=data["status"],
                  immediate=immediate, deadline=None, residual=None,
                  steps=len(replies), history=None)
    if not immediate:
        return result
    role = case["offer"]["effect"]
    require(role["phase"] == 0, "different consumer horizon")
    targets = [[x, y, role["value"]] for x, y in role["members"]]
    fixed = [e["response"] for e in stream[i+1:n]]
    paid = progress["later"] is not None and data["status"] == "complete"
    clear = not immediate["throughout"] and not immediate["endpoint"]
    eligible = obligation(case, stream, rows, clear)
    if kind == "prepare":
        require(i == n-1 and not fixed, "different preparation")
        result["history"] = data["record"] if active else None
        if not paid:
            return result
        require(len(replies) == 2, "preparation has exactly one consumer")
        achieved = gross(targets, base["frame"][-1], [], replies)
        observed = data["result"]["goal"]
        require(achieved["hits"] == observed["achieved"] and achieved["net"] == observed["net"]
                and achieved["outside"] == observed["net_outside"], "different consumer assessment")
        result["deadline"] = dict(achieved, preconditions=bool(data["result"]["eligible"] and eligible))
        return result
    require(case["plan"]["generated_arm"] == "selected"
            and {(x, y, v) for x, y, _, v, _ in case["plan"]["goals"]} == set(map(tuple, targets)),
            "different terminal target")
    actual = gross(targets, base["frame"][-1], fixed, replies[:1])
    require(immediate["matched"] == actual["hits"], "different first receipt")
    result["deadline"] = dict(actual, preconditions=eligible)
    if paid:
        residual = gross(targets, base["frame"][-1], fixed, replies)
        latest = data["result"]
        require(residual["hits"] == latest["whole"]["hits"], "different terminal receipt")
        result["residual"] = dict(residual, preconditions=None)
        result["reader"] = {k: latest["final"][k] for k in ("same_members", "same_role", "member_errors", "errors")}
    return result


def actual(case, pairs, stream, rows, replies):
    row = rows[case["step"]-1]
    request = row["request"]
    require(row["event"] == stream[case["index"]]["event"] and row["prefix"] == pairs["prefix"]
            and row["decision"] == pairs["issue"] == case["signature"] and request["direct"]
            and request["pair_id"] == case["plan"]["id"] and request["qualification"] == pairs["use"]["qualification"]
            and request["selected"] == pairs["selected"]["opening"] == row["action"]
            and request["without"] == pairs["alternative"]["opening"], "unrelated original exposure")
    i = baseline(case, stream, rows)
    names = ("selected", "alternative")
    arms = {name: side(case, stream, rows, pairs, name, replies[name]) for name in names}
    current = arms["selected"]["immediate"]
    if current:
        require(current == request["current"], "changed first control payment")
    return dict(game=case["game"], step=row["step"], event=row["event"], role=request["kind"],
                budget_prefix=row["prefix"], basis=stream[i]["event"], basis_step=stream[i]["step"],
                category=case["category"], initial=case["selection"]["initial"], tier=case["selection"]["tier"],
                coverage=request["qualification"], native=row["native"].get("training", "unknown"),
                exposure=withdrawn(request), arms=arms, effects=compare(*arms.values()))


class Value(Forks):
    """Observe only what the original measurement verifier has already read."""
    def __init__(self, *args, shipment, reference, result, **kwargs):
        super().__init__(*args, **kwargs)
        self.shipment = shipment
        self.reference = reference
        self.result = result
        self.game = self.rows = None

    def receive(self, game, history, command, **options):
        proof, response = super().receive(game, history, command, **options)
        if options.get("existing"):
            self.chains.append([])
        self.chains[-1].append(response)
        return proof, response

    def inspect(self, case, stream):
        game = case["game"]
        if game != self.game:
            self.game = game
            self.rows = None
            path = self.shipment/(game+".json.gz")
            require(file_digest(path) == self.reference[game]["detail"], "changed analysis of the original voter")
            with gzip.open(path, "rb") as source:
                self.rows = json.load(source)["ledger"]["rows"]
        self.chains = []
        pair = super().inspect(case, stream)
        replies = dict(zip(("selected", "alternative"), self.chains, strict=True))
        self.result[game].append(actual(case, pair, stream, self.rows, replies))
        return pair


def review(args):
    source = attest(args.shipment, args.summary)
    proof = attest(args.destination, args.study)
    output = {k: [] for k in source["games"]}

    def observer(*parts, **options):
        return Value(*parts, **options, shipment=args.shipment, reference=source["games"], result=output)

    args.adopt = args.collect = False
    study(args, inspector=observer)
    require(file_digest(args.destination/"summary.json") == args.study
            and proof["games"].keys() == output.keys()
            and all([p["step"] for p in proof["games"][k]] == [p["step"] for p in output[k]] for k in output),
            "different appointments or incomplete denominator")
    result = dict(source=source["source"], summary=args.summary, study=args.study, games=output,
                  totals=aggregate(row for items in output.values() for row in items), no_new_authority=True)
    print(sealed(args.report, result, not args.report.exists()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shipment", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--summary", required=True)
    parser.add_argument("--study", required=True)
    parser.add_argument("--build", required=True)
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--earlier", type=Path, action="append", default=[])
    review(parser.parse_args())
