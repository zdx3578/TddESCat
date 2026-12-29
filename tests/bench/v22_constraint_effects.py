"""Pair old and bounded history invoices, including omissions and repair ablations.

This observer never dispatches or promotes predictions. Every policy receives
the same public prefix. An unanswered request has no vote, and a suppressed
reader's counterexample cannot be counted as its own successful application.
"""
from collections import Counter
from pathlib import Path
import gzip
import json

from scripts.v21_capture_identity import file_digest
from scripts.v22_generated_methods import MethodReview, Publications, observed_row, project, table
from scripts.v22_method_clients import clients
from scripts.v22_operational import digest, require
from tests.bench.v22_gain_tasks import population
from tests.bench.v22_method_chains import Direct
from tests.bench.v22_projection_limits import envelope
from tests.bench.v22_revision_review import legacy_argument, review_revisions
from tests.bench.v22_task_cut import archive


class WithoutImmediateRepair(Publications):
    """Withdraw a failed shadow projection, but do not extend it on that failure."""
    def repair(self, state, when, members, events, groups, dependencies, rows, target,
               purpose="terminal", parent=None, failure=None, binding=None, sensors=(), selected=None):
        if failure and (purpose, tuple(members), tuple(events[:-1]), tuple(failure["ports"]), parent) in self.muted:
            return None
        return super().repair(state, when, members, events, groups, dependencies, rows, target,
                              purpose, parent, failure, binding, sensors, selected)


class RetireOnly(MethodReview):
    def __init__(self):
        super().__init__(5)
        self.library = WithoutImmediateRepair(5)

    def forecast(self, *args, **kwargs):
        plan = super().forecast(*args, **kwargs)
        self.library.muted = set()
        for c in plan["challenges"]:
            r = self.active[c["id"]]
            self.library.muted.add((r["purpose"], tuple(c["members"]), tuple(r["events"]),
                                    tuple(r["ports"]), r["method"]))
        return plan


def residual(cap, settled, views):
    """Keep constant caller answers in their own ledger, even where no learner tried."""
    forced = {}
    if cap and cap["proof"]["definition"] is not None:
        for n in range(1, len(cap["proof"]["program"]["roots"])+1):
            lo, hi = envelope(cap, [n])
            if lo == hi:
                if settled["status"] == "settled":
                    require(lo == settled["values"]["totals"][n-1], "contradiction in caller's own total")
                forced[n] = lo
    return forced, {name: {n: answer for n, answer in values.items() if n not in forced}
                    for name, values in views.items()}


class WithoutFeedback(MethodReview):
    """Screen as usual but do not let suppressed counterexamples teach the learner."""
    def forecast(self, *args, **kwargs):
        plan = super().forecast(*args, **kwargs)
        self.suppressed = plan["challenges"]
        if not self.suppressed:
            return plan
        empty = {k: v for k, v in plan.items() if k != "seal"}
        empty["challenges"] = []
        return dict(empty, seal=digest(empty))


def answers(payments):
    result = {}
    for c in payments:
        if c["purpose"] != "aggregate":
            continue
        for n in c["members"]:
            require(n not in result, "duplicate aggregate vote")
            result[n] = c["expected"], c["actual"], c["status"]
    return result


def assess(plan, paid, *, omit=False, projection=True):
    values = answers(paid["uses"])
    if not omit:
        for p, u in zip(plan["challenges"], paid["challenges"], strict=True):
            n, = p["members"]
            val = p["answer"]
            require(n not in values and u["id"] == p["id"] and u["members"] == [n], "duplicate fallback")
            if val["expected"] is not None and (projection or val["kind"] != "projection"):
                values[n] = val["expected"], u["actual"], u["replacement"]
    return values


def compare(left, right, tally):
    for n in sorted(set(left) | set(right)):
        a, b = left.get(n), right.get(n)
        if a and b:
            if "unknown" in (a[2], b[2]):
                tally["unpaid_overlap"] += 1
                continue
            require(a[1] == b[1], "control changed an actual count")
            tally["same" if a[0] == b[0] else "better" if a[2] == "supported"
                  else "worse" if b[2] == "supported" else "different_wrong"] += 1
        elif a:
            tally["live_only_"+a[2]] += 1
        else:
            tally["other_only_"+b[2]] += 1


def alternative(query, history, low, high):
    """Enumerate all one-coordinate substitutions without checking the new result."""
    before = history["ports"]
    options = []
    for k in range(len(before)):
        for p in range(1, len(query)):
            if p in before:
                continue
            cols = [*before[:k], p, *before[k+1:]]
            seen = {}
            for old, y in zip(history["rows"], history["target"], strict=True):
                x = project(old, cols)
                if -1 in x or seen.setdefault(x, y) != y:
                    break
            else:
                x = project(query, cols)
                if x in seen and low <= seen[x] <= high:
                    options.append((cols, x, seen[x]))
    return options


def verify_challenge(before, out, old, cap, query, c):
    n, = before["members"]
    original = project(query, old["ports"])
    require(list(original) == before["inputs"] and table(old["rows"], old["target"], old["ports"])[original]
            == before["expected"] == out["expected"] and out["members"] == [n] and out["id"] == old["id"],
            "unrelated old estimate")
    lo, hi = envelope(cap, before["subset"])
    require((lo, hi) == (before["lower"], before["upper"]) and not lo <= sum(before["proposals"]) <= hi,
            "not a contradiction")
    own_lo, own_hi = envelope(cap, [n])
    if out["actual"] is not None:
        require(own_lo <= out["actual"] <= own_hi, "paid count outside input range")
    proposal = before["answer"]
    selected = proposal["expected"]
    kind = proposal["kind"]
    if before["reason"] == "single":
        require(before["subset"] == [n] and before["proposals"] == [before["expected"]]
                and out["status"] in ("unknown", "refuted"), "hidden supported single")
        if lo == hi:
            require(kind == "forced" and selected == lo and not proposal["trials"], "changed known count")
        else:
            options = alternative(query, old, lo, hi)
            vals = sorted({v[-1] for v in options})
            require(vals == proposal["candidates"], "omitted or extra legal substitutions")
            if kind == "projection":
                require(vals == [selected] and options[0] ==
                        (proposal["ports"], tuple(proposal["inputs"]), selected), "wrong rebind choice")
    else:
        require(len(before["subset"]) > 1 and kind == "open", "blamed one side of a joint conflict")
    expected_status = ("open" if selected is None else "unknown" if out["actual"] is None else
                       "supported" if selected == out["actual"] else "refuted")
    require(expected_status == out["replacement"], "changed rebind verdict")
    c[before["reason"]+"_withheld_"+out["status"]] += 1
    c["reader_generation_"+str(before["generation"])] += 1
    c[kind+"_"+expected_status] += 1
    c["probes"] += proposal["trials"]
    c["multiple_legal_values"] += len(proposal["candidates"]) > 1


def branch_without_payment(study, args):
    """All inputs available before issue. Evaluate its held-out fallback separately."""
    i, before, event, group, cmd, frame, frames, valid, ticket, check = args
    old = {r["id"]: r for r in study.active.values() if r["purpose"] == "aggregate"}
    _, paid = study.simulate(*args)
    results = answers(paid["uses"])
    for q in study.suppressed:
        n, = q["members"]
        value = q["answer"]["expected"]
        if value is None:
            continue
        require(n not in results, "duplicate no-feedback substitute")
        reader = old[q["id"]]
        key = ("aggregate", reader["rows"][0][0], n)
        truth = (study.previous or {}).get("answers", {}).get(key)
        if not valid or not group or group in reader["groups"] or event in reader["events"] or \
                not reader["teaching"].isdisjoint((event, group)):
            truth = None
        status = "unknown" if truth is None else "supported" if value == truth else "refuted"
        results[n] = value, truth, status
    return results


def inspect_case(game, source, first, second):
    v5 = MethodReview(5)
    direct = MethodReview(5)
    direct.library = Direct(5)
    shadow = WithoutFeedback(5)
    retire = RetireOnly()
    details = {}
    changes = {}
    meters = {}
    failures = {}
    rebuilt = {}
    generated = {}
    c = Counter()
    for i, item in enumerate(archive(game, source)):
        event = digest([source, i])
        command, data = item["action"], item["response"]
        if not command[0]:
            prior, before = data, event
            continue
        a, b = json.loads(next(first)), json.loads(next(second))
        require(event == a["event"] == b["event"] and a["issue"]["ticket"] == b["issue"]["ticket"]
                and a["closed"]["check"] == b["closed"]["check"]
                and a["closed"]["boundary"] == b["closed"]["boundary"], "different preconditions or outcome")
        plan, paid = b["issue"]["plan"], b["closed"]["receipt"]
        ticket, check = b["issue"]["ticket"], b["closed"]["check"]
        cap = ticket.get("capability")
        frame = prior["frame"][-1]
        continuous = b["closed"]["boundary"] == "continuous"
        args = (i, before, event, event, command, frame, data["frame"], continuous, ticket, check)
        _, profile = clients(ticket, before, command, frame)
        live = assess(plan, paid)
        for n, (expected, actual, status) in live.items():
            lo, hi = envelope(cap, [n])
            require(lo <= expected <= hi and (actual is None or lo <= actual <= hi), "impossible result issued")
        if len(live) > 1:
            lo, hi = envelope(cap, sorted(live))
            require(lo <= sum(x[0] for x in live.values()) <= hi, "jointly impossible result issued")
        for p, u in zip(plan["challenges"], paid["challenges"], strict=True):
            n, = p["members"]
            old = v5.active[p["id"]]
            query = observed_row(frame, n, command, v5.previous["command"], old, profile)
            verify_challenge(p, u, old, cap, query, c)
            detail = dict(sequence=i, event=event, before=before, command=command, query=query, issued=p, paid=u,
                          rows=old["rows"], targets=old["target"], ports=old["ports"], prior_events=old["events"])
            name = p["answer"]["kind"]+"_"+u["replacement"]+"_"+u["status"]
            details.setdefault(name, detail)
            retired = any(w["id"] == p["id"] and n in w["members"] and w["cause"] == "refutation"
                          for w in paid["withdrawn"])
            require(retired == (u["status"] == "refuted"), "wrong reader withdrawal")
            if retired:
                failures[event, tuple(old["events"]), n] = detail
                c["retired"] += 1
        v5.verify(*args[:8], plan, paid, ticket, check)
        for r in paid["repairs"]:
            old = r.get("failure")
            if old and r["purpose"] == "aggregate":
                for n in r["members"]:
                    prior_issue = failures.get((old["event"], tuple(r["events"][:-1]), n))
                    if not prior_issue:
                        continue
                    require(old["expected"] == prior_issue["issued"]["expected"] and
                            r["ports"][:len(old["ports"])] == old["ports"] == prior_issue["ports"] and
                            r["parent"] == prior_issue["issued"]["method"] and
                            len(r["ports"]) > len(old["ports"]), "unrelated correction")
                    rebuilt[r["id"], n] = dict(source=prior_issue, repaired_at=i, repaired=r)
                    c["rebuilt"] += 1
                    c["rebuilt_by_method"] += bool(r["method"])
        for t in paid["uses"]:
            if t["purpose"] != "aggregate":
                continue
            for n in t["members"]:
                key = (t["id"], n)
                if key not in rebuilt:
                    continue
                record = rebuilt[key]
                require(i > record["repaired_at"], "self-application in same response")
                c["rebuilt_"+t["status"]] += 1
                if t["status"] != "unknown":
                    generated[key] = True
                details.setdefault("rebuilt_"+t["status"], dict(record, event=event, sequence=i, recollected=t))
        views = dict(live=live, previous=answers(a["closed"]["receipt"]["uses"]),
                     decline=assess(plan, paid, omit=True), forced=assess(plan, paid, projection=False),
                     direct=assess(*direct.simulate(*args)), dormant=branch_without_payment(shadow, args),
                     retired=assess(*retire.simulate(*args)))
        forced, uncertain = residual(cap, check.get("capability"), views)
        c["constant_ports"] += len(forced)
        if cap and cap["proof"]["definition"] is not None:
            c["offered_ports"] += len(cap["proof"]["program"]["roots"])
            c["settled_constants"] += len(forced)*(check["capability"]["status"] == "settled")
        for label, values in uncertain.items():
            tally = meters.setdefault("residual_"+label, Counter())
            tally.update(x[2] for x in values.values())
            if label != "live":
                compare(uncertain["live"], values, changes.setdefault("residual_"+label, Counter()))
        for label, values in views.items():
            tally = meters.setdefault(label, Counter())
            tally.update(x[2] for x in values.values())
            if label != "live":
                compare(live, values, changes.setdefault(label, Counter()))
        prior, before = data, event
    c["reused_readers"] += len(generated)
    c["rebuilt_without_payment"] += len(set(rebuilt)-set(generated))
    return dict(counts=dict(c), results={k:dict(v) for k,v in meters.items()},
                changes={k:dict(v) for k,v in changes.items()}, witnesses=details)


def inspect(earlier, candidate, *, previous_legacy=None, candidate_legacy=None):
    pins = []
    pop = population()
    for directory, expected, legacy in ((earlier, 4, previous_legacy), (candidate, 5, candidate_legacy)):
        frozen = json.loads((directory/"frozen.json").read_bytes())
        require(frozen["method_protocol"] == expected, "wrong policy order")
        pins.extend((p, file_digest(p)) for p in (directory/"frozen.json", directory/"lineages.json",
                                                  directory/"report.json", directory/"review.jsonl.gz"))
        review_revisions(directory, pop, Path(frozen["command"][-1]).parents[1], legacy=legacy)
    cases = {}
    with gzip.open(earlier/"review.jsonl.gz") as a, gzip.open(candidate/"review.jsonl.gz") as b:
        for game, source in sorted(pop["captures"].items()):
            cases[game] = inspect_case(game, source, a, b)
        require(not next(a, None) and not next(b, None), "additional time step")
    total = sum((Counter(v["counts"]) for v in cases.values()), Counter())
    groups = {}
    for metric in ("results", "changes"):
        groups[metric] = {label: dict(sum((Counter(v[metric][label]) for v in cases.values()), Counter()))
                          for label in next(iter(cases.values()))[metric]}
    require(all(file_digest(p) == h for p, h in pins), "source changed during payment comparison")
    return dict(games=cases, counts=dict(total), **groups, originals=[h for _,h in pins],
                scope="aggregate_projections_on_frozen_commands", authority=False)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("candidate", type=Path)
    legacy_argument(parser, flag="--previous-legacy")
    legacy_argument(parser, flag="--candidate-legacy")
    args = parser.parse_args()
    print(json.dumps(inspect(args.previous, args.candidate, previous_legacy=args.previous_legacy,
                             candidate_legacy=args.candidate_legacy), sort_keys=True, allow_nan=False, ensure_ascii=False))
