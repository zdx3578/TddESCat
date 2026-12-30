"""Reconstruct the applicability of a generated Boolean answer from past observations.

The first consumer already predicts its own endpoint or preservation. The
generated alternative only challenges it. Keep a separate ballot per full
command, segment, source root, finite role diagram and client. Within one
confirmation event a single lost member defeats a group-level win.
"""
from collections import defaultdict

from scripts.v22_operational import require
from tests.bench.v14_computation_process import digest


def reviewed(decision):
    if decision is None or "step_review_version" not in decision:
        return False
    version = decision["step_review_version"]
    require(type(version) is int and version == 1, "invalid method review contract")
    return True


def question(anchor, command, source, scope, purpose):
    return anchor, tuple(command), source, tuple(scope), purpose


def profile(history, source, excluded, scope, purpose, through):
    # Reconstruct each net measure from the actual group results. Unlike
    # an arrival-count average, these two denominators keep a large group
    # from licensing a replacement if most other events were harmed.
    events = [r["event"] for r in history]
    times = [r["sequence"] for r in history]
    require(len(set(events)) == len(events) and times == sorted(set(times))
            and all(t < through for t in times), "future or repeated comparison")
    failed = [i for i, r in enumerate(history) if r["losses"]]
    evidence = history[failed[-1]+1 if failed else 0:]
    witness = next((r["event"] for r in reversed(evidence)
                    if r["source"] == source and r["event"] not in excluded), None)
    correct = sum(r["wins"] for r in history)
    wrong = sum(r["losses"] for r in history)
    bad = len(failed)
    good = len(events)-bad
    if not history:
        reason = "new"
    elif witness is None:
        reason = "failed" if bad else "dependent"
    elif min(good-bad, correct-wrong) <= 0:
        reason = "unproven"
    else:
        reason = "recover" if bad else "adopt"
    return dict(scope=scope, purpose=purpose, source=source, correct=correct, wrong=wrong,
                good=good, bad=bad, withdrawn=0, witness=witness,
                proofs=[r["proof"] for r in history], reason=reason)


def score(selected, calls, uses):
    original = generated = correct = opened = unknown = wrong = switched = better = worse = 0
    require(len(selected) == len(calls) == len(uses), "missing policy payment")
    for pick, c, u in zip(selected, calls, uses, strict=True):
        actual = u["actual"]
        raw = c["answer"]
        require(c["call"] == u["call"] and u["answer"] == raw, "wrong method comparison")
        if raw is None:
            require(pick is None and actual is None and u["status"] == "open", "open method spent")
            opened += 1
            continue
        require(type(pick) is int and pick in (1, raw), "unauthorized override")
        if actual is None:
            require(u["status"] == "unknown", "unknown answer counted")
            unknown += 1
            continue
        require(type(actual) is int and actual in (0, 1)
                and u["status"] == ("supported" if actual == raw else "refuted"),
                "unbound method outcome")
        original += actual == 1
        generated += actual == raw
        correct += actual == pick
        wrong += actual != pick
        if pick != raw:
            switched += 1
            better += pick == actual
            worse += pick != actual
    return dict(opportunities=len(calls), opened=opened, unknown=unknown, correct=correct, wrong=wrong,
                old=original, generated=generated, switched=switched, better=better, worse=worse,
                net_original=correct-original, net_generated=correct-generated)


class FibreReviewPolicy:
    """Keep a compact history of changed ballots, never the signed answers of a future command."""

    def __init__(self):
        self.history = defaultdict(list)
        self.anchor = None
        self.last = None
        self.sequence = -1

    def preview(self, live, plan, fibre):
        before, command, seq = plan["before"], plan["command"], plan["sequence"]
        anchor = self.anchor if self.last == before and self.sequence+1 == seq else before
        calls = fibre["calls"]
        groups = {}
        slots = [0]*len(calls)
        for i, c in enumerate(calls):
            require(c["purpose"] in ("reuse", "protection") and
                    (c["answer"] is None or type(c["answer"]) is int and c["answer"] in (0, 1)),
                    "foreign fibre question")
            if c["answer"] != 0:
                continue
            key = tuple(c["scope"]), c["purpose"]
            if key not in groups:
                groups[key] = len(groups)+1, c["source"], set()
            slot, source, ids = groups[key]
            require(source == c["source"], "mixed generator scopes")
            slots[i] = slot
            ids.add(c["id"])
        reads = set()
        profiles = []
        for (scope, purpose), (_, source, ids) in groups.items():
            excluded = {before, anchor}
            for name in ids:
                reader = live.active[name]
                for key in ("events", "groups", "teaching", "dependencies"):
                    excluded.update(reader[key])
            history = self.history.get(question(anchor, command, fibre["source"], scope, purpose), ())
            reads.update(term for r in history for term in (r["event"], r["before"]))
            profiles.append(profile(history, source, excluded, list(scope), purpose, seq))
        selected = [None if c["answer"] is None else
                    0 if i and profiles[i-1]["reason"] in ("recover", "adopt") else 1
                    for i, c in zip(slots, calls, strict=True)]
        frozen = dict(version=1, anchor=anchor, slots=slots, profiles=profiles,
                      selected=selected, reads=sorted(reads))
        return dict(fibre, policy=frozen, reads=sorted(reads.union(fibre["reads"])))

    def settle(self, plan, paid, event, eligible):
        seq, command = plan["sequence"], plan["command"]
        require(self.sequence < seq, "duplicate method payment")
        p = plan["fibre"]
        policy = p["policy"]
        anchor = policy["anchor"]
        ballots = defaultdict(list)
        totals = score(policy["selected"], p["calls"], paid["uses"])
        for c, u in zip(p["calls"], paid["uses"], strict=True):
            if u["actual"] is not None:
                ballots[tuple(c["scope"]), c["source"]].append(
                    [c["call"], c["purpose"], c["answer"], u["actual"]])
        for (scope, source), records in ballots.items():
            changed = {purpose for _, purpose, answer, _ in records if answer == 0}
            scores = []
            for kind in sorted(changed):
                actual = [v for _, purpose, answer, v in records if purpose == kind and answer == 0]
                scores.append(dict(purpose=kind, wins=actual.count(0), losses=actual.count(1)))
            proof = "method-comparison/" + digest(dict(event=event, before=plan["before"], at=2*seq+1,
                scope=scope, anchor=anchor, command=command, source=source, scores=scores, records=records))
            for row in scores:
                key = question(anchor, command, p["source"], scope, row["purpose"])
                self.history[key].append(dict(row, event=event, before=plan["before"], sequence=seq,
                                              source=source, proof=proof))
        self.sequence = seq
        self.anchor = anchor if eligible else None
        self.last = event if eligible else None
        return totals
