"""Do independent visible order scans on identical prefixes with all publications disabled."""
from collections import Counter
import gzip
import json
from pathlib import Path

from scripts.v21_capture_identity import file_digest
from scripts.v22_generated_methods import MethodReview
from scripts.v22_method_clients import clients
from scripts.v22_operational import digest, require
from scripts.v22_ordered_revisions import integrated
from scripts.v22_visible_maps import visible_view
from tests.bench.v22_constraint_effects import assess, compare, residual
from tests.bench.v22_gain_tasks import population
from tests.bench.v22_method_chains import Direct
from tests.bench.v22_revision_review import legacy_argument, review_revisions
from tests.bench.v22_task_cut import archive
from tests.bench.v22_visible_map_effects import join, map_votes, overlay


def full_scan(previous, question, guard, observations, cost):
    """Exhaust both order closures of every count column in the old key's fibre."""
    if len(observations) < 4 or not previous:
        return []
    query = observations[-1]["row"]
    prior = observations[:-1]
    on = [r for r in prior if r["row"][guard] == query[guard]]
    cost["predicate_checks"] += len(prior)
    if len(on) < 3 or len({r["observed"] for r in on}) < 2:
        return []
    rows, target, old = question
    candidates = []
    for p in range(2, len(query)-1):
        if p in old or p == guard:
            continue
        cost["columns"] += 1
        complete, valid = False, True
        for row, y in zip(rows, target, strict=True):
            if y == observations[-1]["observed"] or any(row[k] != query[k] for k in (0, *old)):
                continue
            cost["discriminators"] += 1
            complete = True
            valid &= row[p] != query[p]
        if not valid or not complete or query[p] == observations[-1]["observed"]:
            continue
        cost["projection_checks"] += len(on)
        if not all(r["row"][p] == r["observed"] for r in on):
            continue
        for lower in (False, True):
            cost["closures"] += 1
            edge = (min if lower else max)(r["row"][p] for r in on)
            if (query[p] < edge if lower else query[p] > edge):
                candidates.append((guard, query[guard], p, lower, edge))
    return candidates


def independent_value(rules, row):
    values = {row[p] for g, value, p, lower, edge in rules
              if row[g] == value and (row[p] >= edge if lower else row[p] <= edge)}
    return next(iter(values)) if len(values) == 1 else None


class Rescan:
    def __init__(self):
        self.live = MethodReview(6)
        self.live.library = Direct(6)
        self.packets = {}
        self.confirmed = set()
        self.report = []
        self.cost = Counter()
        self.cached = Counter()

    def before(self, seq, before, cmd, image, ticket):
        req, profile = clients(ticket, before, cmd, image, bounded=True)
        frame_size = len(image)*len(image[0])
        self.plan = self.live.forecast(seq, before, cmd, image, req, profile)
        self.previous = {c["id"]: self.live.active[c["id"]] for c in
                         [*self.plan["calls"], *self.plan["challenges"]] if c["purpose"] == "aggregate"}
        ready = self.live.previous and self.live.previous["event"] == before and seq == self.live.sequence+1
        view = visible_view(profile, cmd, self.live.previous["command"], frame_size) if ready else None
        self.attempts = {}
        if not view:
            return
        covered = {t["member"] for t in self.plan["visible"]["choices"]}
        proposed = {}
        for (domain, trial), packet in self.packets.items():
            n = domain[-1]
            if n in covered or domain[:-1] != (tuple(view["key"]), frame_size):
                continue
            rules = full_scan(*packet["inputs"], self.cost)
            estimate = independent_value(rules, view["row"])
            # Give an ordinary solver the same opportunity to retain its
            # complete search. Never count repeated scans as a required cost.
            require(packet["rules"] == rules and estimate == independent_value(packet["rules"], view["row"]),
                    "retained and recomputed finite searches disagree")
            for tally in (self.cost, self.cached):
                tally["queries"] += 1
                tally["conditions"] += len(rules)
            lo, hi = view["limits"][n-1]
            if estimate is None or lo == hi or not lo <= estimate <= hi:
                continue
            proposed[n] = estimate
            self.attempts[n] = (domain, trial), estimate, not packet["confirmed"], [p for _, _, p, _, _ in rules]
            covered.add(n)
        answers = join(proposed, integrated(self.plan), profile)
        self.attempts = {n: value for n, value in self.attempts.items() if n in answers}

    def after(self, args):
        plan, paid = self.live.simulate(*args)
        require(plan == self.plan and not self.live.library.methods, "direct search used a published revision")
        seq, _, event, group, _, _, _, continuous = args[:8]
        actual, applying = {}, {}
        for n, (key, expected, probe, ports) in self.attempts.items():
            rows = self.live.maps.rows.get(key[0])
            if rows and rows[-1]["event"] == event and rows[-1]["group"] == group:
                actual[n] = rows[-1]["observed"]
                if actual[n] == expected:
                    self.packets[key]["confirmed"] = True
                else:
                    del self.packets[key]
            if not probe:
                applying[n] = expected
            self.report.append(dict(sequence=seq, member=n, expected=expected, actual=actual.get(n),
                                    trial=key[1], probe=probe, ports=ports))
        if not continuous:
            self.packets.clear()
            self.confirmed.clear()
        for v in paid["visible"]["results"]:
            if v["status"] != "refuted":
                continue
            n = v["member"]
            for c in [*paid["uses"], *paid["challenges"]]:
                if c["purpose"] != "aggregate" or n not in c["members"] or c["status"] != "refuted":
                    continue
                reader = self.previous[c["id"]]
                domain = tuple(reader["binding"]), reader["rows"][0][0], n
                rows = self.live.maps.rows[domain]
                question = reader["rows"], reader["target"], reader["ports"]
                inputs = (c["id"], n) in self.confirmed, question, v["guard"], list(rows)
                rules = full_scan(*inputs, self.cost)
                cached = full_scan(*inputs, self.cached)
                require(rules == cached, "different closure before the first test")
                if rules:
                    self.packets[domain, event] = dict(inputs=inputs, confirmed=False, rules=cached)
                    self.cost["packets"] += 1
                    self.cached["packets"] += 1
        self.confirmed.update((u["id"], n) for u in paid["uses"] if u["purpose"] == "aggregate"
                              and u["status"] == "supported" for n in u["members"])
        original = assess(plan, paid) | map_votes(paid["visible"]["results"])
        return original, overlay(original, applying, actual)


class Audit:
    def __init__(self):
        self.live = MethodReview(7)
        self.control = Rescan()
        self.counts = {k: Counter() for k in ("all", "residual", "work")}
        self.events = {}
        self.evidence = []
        self.active = {}

    def observe(self, args, pair=None):
        seq, before, event, group, cmd, image, _, _, ticket, check = args
        self.events[event] = seq
        operands = clients(ticket, before, cmd, image, bounded=True)
        plan = self.live.forecast(seq, before, cmd, image, *operands)
        self.control.before(seq, before, cmd, image, ticket)
        same, paid = self.live.simulate(*args)
        require(same == plan, "post-hoc order forecast")
        if pair:
            raw, received = pair
            for other, computed in ((raw, plan), (received, paid)):
                if raw["version"] == 6:
                    strip = {"version", "ordered", "seal"}
                    computed = {k: v for k, v in computed.items() if k not in strip}
                    other = {k: v for k, v in other.items() if k not in strip}
                require(digest(computed) == digest(other), "changed historical computation")
        direct, closure = self.control.after(args)
        callers = paid["ordered"]
        work = self.counts["work"]
        work["checked"] += 1
        for name in ("requests", "derived", "authorized", "withdrawn"):
            work[name] += len(callers[name])
        baseline = assess(plan, paid) | map_votes(paid["visible"]["results"])
        ordered = map_votes([c for c in callers["results"] if not c["probe"]])
        views = dict(v6=baseline, v7=baseline | ordered, direct=direct, closure=closure)
        if operands[1]:
            count = operands[1]["binding"][1]
            forced, residuals = residual(ticket["capability"], check["capability"], views)
            for cohort, n, values in (("all", count, views), ("residual", count-len(forced), residuals)):
                metrics = self.counts[cohort]
                metrics["ports"] += n
                for label, answers in values.items():
                    metrics[label+"_missing"] += n-len(answers)
                    for _, _, state in answers.values():
                        metrics[label+"_"+state] += 1
                    if label != "v7":
                        result = Counter()
                        compare(values["v7"], answers, result)
                        metrics.update({"vs_"+label+"_"+k: v for k, v in result.items()})
        elif any(views.values()):
            raise ValueError("unrequested count invoice")
        for r in callers["requests"]:
            d = self.live.ordered.requests[r["id"]]
            require(d["event"] == event and d["at"] == 2*seq+1 and d["confirmed"]["at"] < 2*seq,
                    "unsettled old reader")
            self.evidence.append(dict(sequence=seq, event=event, request=r, old=d))
        for item in callers["derived"]:
            q = self.live.ordered.requests[item["request"]]
            proofs = [next(w for w in self.live.ordered.witnesses if w["scope"] == step)
                      for step in item["method"]["sources"]]
            sources = [set(w["roots"]) for w in proofs] + [set(q["roots"])]
            require(len({q["purpose"], *(p["purpose"] for p in proofs)}) == 3 and
                    all(not sources[i].intersection(sources[j]) for i in (1, 2) for j in range(i))
                    and all(self.events[e] <= seq for s in sources for e in s) and
                    all(self.events[e] <= q["at"]//2 for e in q["roots"]),
                    "aliased source, future outcome, or non-held-out use")
            self.active[item["id"]] = set.union(*sources)
            self.evidence.append(dict(sequence=seq, event=event, generation=item,
                                      sources=[dict(role=w["purpose"], at=w["at"], scope=w["scope"],
                                                    observations=sorted(self.events[e] for e in w["roots"]))
                                               for w in proofs],
                                      obstruction=sorted(self.events[e] for e in q["roots"])))
        for c in callers["results"]:
            roots = self.active[c["id"]]
            require(c["status"] == "unknown" or roots.isdisjoint((event, group)), "self-confirmation")
            work[("probe_" if c["probe"] else "used_")+c["status"]] += 1
            self.evidence.append(dict(sequence=seq, event=event, command=cmd, call=c,
                                      answers={k: v.get(c["member"]) for k, v in views.items()}))
        for row in callers["authorized"]:
            self.active[row["id"]] = self.active[row["trial"]] | {event, group, before}
            self.evidence.append(dict(sequence=seq, event=event, admission=row))

    def report(self):
        for key in ("all", "residual"):
            stats = self.counts[key]
            for name in ("v6", "v7", "direct", "closure"):
                require(sum(stats[name+"_"+status] for status in ("missing", "supported", "refuted", "unknown"))
                        == stats["ports"], "different order population")
        return dict(**self.counts, evidence=self.evidence, direct_scan=self.control.report,
                    scan_work=self.control.cost, cached_work=self.control.cached)


def inspect(directory, *, legacy=None):
    pop = population()
    pins = {p: file_digest(p) for p in (directory/"frozen.json", directory/"lineages.json",
                                       directory/"report.json", directory/"review.jsonl.gz")}
    contract = json.loads((directory/"frozen.json").read_bytes())
    require(contract["method_protocol"] in (6, 7), "non-comparable order study")
    reviewed = review_revisions(directory, pop, Path(contract["command"][-1]).parents[1], legacy=legacy)
    results = {}
    with gzip.open(directory/"review.jsonl.gz") as stream:
        for game, source in sorted(pop["captures"].items()):
            state = Audit()
            previous = prior = None
            for i, item in enumerate(archive(game, source)):
                event, cmd, data = digest([source, i]), item["action"], item["response"]
                if cmd[0]:
                    row = json.loads(next(stream))
                    require(row["event"] == event, "changed game order")
                    issue, paid = row["issue"], row["closed"]
                    args = (i, previous, event, event, cmd, prior["frame"][-1], data["frame"],
                            paid["boundary"] == "continuous", issue["ticket"], paid["check"])
                    state.observe(args, (issue["plan"], paid["receipt"]))
                else:
                    state.events[event] = i
                previous, prior = event, data
            results[game] = state.report()
        require(not next(stream, None), "additional paid command")
    require(all(file_digest(p) == h for p, h in pins.items()), "changed evidence after audit")

    def totals(games):
        return {key: sum((Counter(results[g][key]) for g in games), Counter())
                for key in ("work", "all", "residual", "scan_work", "cached_work")}

    best = max(sorted(results), key=lambda g: results[g]["residual"]["v7_supported"]-
               results[g]["residual"]["v6_supported"])
    return dict(scope="ordered_projection_historical_controls", authority=False, games=results,
                totals=totals(results), omitted=best, without_best=totals(results.keys()-{best}),
                original={p.name: h for p, h in pins.items()}, reviewed=reviewed)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("history", type=Path)
    legacy_argument(parser)
    options = parser.parse_args()
    print(json.dumps(inspect(options.history, legacy=options.legacy_source), sort_keys=True,
                     separators=(",", ":"), allow_nan=False))
