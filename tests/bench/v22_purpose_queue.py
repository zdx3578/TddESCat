"""Can the new preparation earn a place in the same service round?

A counterfactual may advance only through the very same signed command,
winner, service set, eligibility of every other supplier, and verified prefix.
The new question must have competed and lost on its own merits. Stop at
the first divergence, even when the command remains the same.
"""
import argparse
from collections import Counter
from copy import copy
from pathlib import Path

from scripts.v21_collect import save
from scripts.v21_motion_priority import priority_view
from scripts.v21_permutation_routes import replay
from scripts.v21_source_routes import command, domain
from scripts.v22_forks import file_digest, read
from scripts.v22_operational import action, digest, require
from tests.bench.v21_domain_choices import CompareMenus
from tests.bench.v22_purpose_replay import inspect
from tests.bench.v22_purpose_review import bound_row


def same_use(old, new):
    if not old or not new or old["kind"] != "prepare" or new["kind"] != "prepare":
        return None
    if (old["scope"] == new["scope"] or old["command"] != new["command"]
            or old["plan"]["caller"] != new["plan"]["caller"]):
        return None
    return digest([[p["command"], p["scope"], p["proof"], p["plan"]["caller"],
                    p["plan"]["wanted"], p["plan"]["holds"]] for p in (old, new)])


def admit(prior, old, new):
    """An old parked question remains parked if absent. New eligibility is earned independently."""
    return (old not in prior.remaining and old not in prior.endpoint_pending
            and new not in prior.remaining and new not in prior.blocked and new not in prior.endpoint_pending)


def next_slot(prior, arb, original, proposed, changed, offers, active, row, identity):
    """Rebuild the two unpaid queues from their own offers. No key transfers."""
    actual = command(arb["choice"])
    old, new = original["question"], proposed["question"]
    paid, ready = set(arb["served"]), set(arb["ready"])
    eligible, before = set(changed["eligible"]), set(arb["ranking_ready"])
    if (row["boundary"] != "continuous" or changed["choice"] != actual
            or actual["action"] == proposed["action"] or original["action"] != proposed["action"]
            or old in paid or new in paid or new in ready or new not in eligible or old not in before
            or eligible-{new} != before-{old} or prior.round_number+int(not active) != arb["round"]):
        return None
    base = {p["question"]: p for p in arb["candidates"] if p["ready"]}
    keys = {p["question"]: p for p in offers}
    if (base.get(old) != original or keys.get(new) != proposed or old in keys or new in base
            or {q: t for q, t in keys.items() if q != new} != {q: t for q, t in base.items() if q != old}):
        return None
    retired = set(arb.get("retired_controls", ()))
    blocked = set(prior.remaining)-keys.keys()-retired
    blocked.update(q for name in ("endpoint_blocked", "control_blocked", "repair_blocked") for q in arb.get(name, {}))
    if blocked != set(arb["blocked"]):
        return None
    # All other companions and contracts are unchanged. This action could
    # not serve either original or substitute supplier, even as a companion.
    after = eligible | (ready-before)
    require(paid <= after and {old} == ready-after and {new} == after-ready, "changed independent service")
    return dict(event=row["event"], segment=row["segment"], identity=identity, number=arb["round"],
                original={q: base[q] for q in sorted(ready-paid)}, remaining={q: keys[q] for q in sorted(after-paid)},
                old_blocked=sorted((prior.blocked | blocked)-ready-retired),
                blocked=sorted((prior.blocked | blocked)-after-retired))


def resume(prior, actual, row, identity):
    """An expired, modified or retired opportunity cannot participate."""
    if (not prior or row["before"] != prior["event"] or row["segment"] != prior["segment"]
            or identity != prior["identity"] or actual.round_number != prior["number"]
            or actual.remaining != prior["original"] or sorted(actual.blocked) != prior["old_blocked"]):
        return None
    other = copy(actual)
    other.remaining = prior["remaining"]
    other.blocked = set(prior["blocked"])
    return other


def recover(arb, offers, prior, continued, observed=None):
    initial, active, revised = domain(arb, offers, prior, continued)
    trial = replay(revised, offers, initial, active, "actual", observed=observed,
                   require_new_visit=observed is None)
    return trial, active


class Observer:
    def __init__(self, prior, row):
        self.prior, self.row = prior, row
        self.pending = self.comparison = None

    def observe(self, event, decision, prediction, previous, continued):
        row, alternate = self.row, self.row["alternate"]
        issue = decision["generated_route"]
        key = same_use(issue["offer"], alternate["offer"])
        if not key:
            return
        require(prediction is None and event["before_ref"] == row["before"] and not issue.get("companion")
                and alternate["purpose"]["selection"] == "advance", "different use or prefix")
        arb = decision["task_arbitration"]
        before = priority_view(previous, decision)
        others = [p for p in arb["candidates"] if p["ready"]]
        recorded = arb["source_replay"]["actual"]
        actual, _ = recover(arb, others, before, continued, recorded)
        require(actual == recorded and actual["choice"] == command(arb["choice"]), "unrestored original")
        current, = [p for p in others if "generated_probe" in p]
        replacement = alternate["row"]
        bound_row(row["before"], issue["offer"], claimed=current)
        bound_row(row["before"], alternate["offer"], claimed=replacement)
        trial = [replacement if p is current else p for p in others]
        ordinary, _ = recover(arb, trial, before, continued)
        require(digest(ordinary) == row["vote"]["new_vote"], "changed original point intervention")
        resumed = resume(self.prior, before, row, key)
        old, new = current["question"], replacement["question"]
        available = admit(before, old, new)
        if resumed is None and not available:
            self.comparison = dict(step=row["step"], status="earlier_unverified", action=None)
            return
        context = resumed or before
        changed, active = recover(arb, trial, context, continued)
        removed, _ = recover(arb, [p for p in trial if p is not replacement], context, continued)
        choice = changed["choice"]
        self.pending = next_slot(context, arb, current, replacement, changed, trial, active, row, key)
        status = "unpaid" if self.pending else "unknown" if not choice else "diverged"
        self.comparison = dict(step=row["step"], event=row["event"], before=row["before"], identity=key,
                               status=status, previous=self.prior["event"] if resumed else None,
                               digest=digest(self.pending) if self.pending else None,
                               round=arb["round"], prior_active=sorted(active), selected=issue["selected"],
                               old_parked=old in context.blocked, new_parked=new in context.blocked,
                               separate=row["vote"]["choice"], original=old, proposed=new, served=arb["served"],
                               actual=digest(actual), candidate=changed, withdrawn=removed,
                               action=list(action(choice["action"])) if choice else None,
                               controls=False, credit=False)


def verify(root, build, folder):
    review = inspect(root, build, folder)
    require(review == read(folder/"summary.json") and review["verified"], "different candidate set")
    result = {}
    for game, history in review["games"].items():
        public = root/"captures"/game/game/"public"
        clock = CompareMenus(public)
        last = None
        cases = []
        counts = Counter()
        for row in history["rows"]:
            counts["actions"] += 1
            actual = read(public/"events"/(row["event"]+".json"))
            name = actual["command_ref"]+".json"
            path = public/"decisions"/name
            require(row["event"] in clock.confirmed and file_digest(path) == row["decision"],
                    "different actual service")
            decision, receipt = read(path), read(public/"checks"/name)
            profile = row["alternate"]
            observer = None
            if profile:
                counts["preparations"] += 1
                if profile["offer"]:
                    counts["admitted"] += 1
                    observer = Observer(last, row)
            clock.service.consume(actual, decision, receipt, clock.evidence, clock.continuations[row["event"]],
                                  motion_priority=observer)
            if observer and observer.comparison:
                cases.append(observer.comparison)
                counts[observer.comparison["status"]] += 1
                if observer.pending:
                    require(clock.service.remaining == observer.pending["original"]
                            and sorted(clock.service.blocked) == observer.pending["old_blocked"],
                            "unpaid queue not recovered")
            last = observer.pending if observer else None
        result[game] = dict(counts=dict(counts), cases=cases)
    return dict(review=file_digest(folder/"summary.json"), source=review["source"], results=result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("review", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--build", required=True)
    args = parser.parse_args()
    record = verify(args.source, args.build, args.review)
    if not args.target.exists():
        save(args.target, record)
    require(read(args.target) == record, "different continuity result")
    print(file_digest(args.target), {k: r["counts"] for k, r in record["results"].items()})
