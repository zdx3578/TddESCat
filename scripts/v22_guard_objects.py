"""Follow a failed whole-member reading into its first comparable reuse.

The original membership is fixed at the failure.  Unknown answers and
members now in different subgroups remain in the denominator.  The best
constant computed *after* the action is only a bound on the old vocabulary.
"""

from collections import Counter, defaultdict

from scripts.v22_operational import require


def losses(observed, predictions):
    complete = None not in predictions
    current = sum(a != b for a, b in zip(observed, predictions, strict=True)) if complete else None
    return dict(current=current, uniform=len(observed)-max(Counter(observed).values()))


def windows(prefix, declarations):
    """Find different phase claims that an endpoint-only partition would merge."""
    positions = {y*prefix.width+x+1 for row in declarations for x, y in row["members"]}
    if not positions:
        return
    # On a contiguous trajectory the current pixel and all non-identity
    # terminal edits determine its entire ordered sequence of endpoints.
    fibers = {i: group[0] for group, _ in prefix.groups(focus=positions) for i in group if i in positions}
    groups = defaultdict(list)
    for row in declarations:
        for x, y in row["members"]:
            site = y*prefix.width+x+1
            key = row["phase"], int(prefix.current[site-1]), fibers.get(site, 0)
            groups[key].append((site, row))
    for (phase, prior, _), items in groups.items():
        if len({r["value"] for _, r in items}) == 1:
            continue
        sites = [i for i, _ in items]
        require(len(set(sites)) == len(items), "overlapping phase commitments")
        yield dict(phase=phase, prior=prior, sites=sites, predictions=[r["value"] for _, r in items],
                   sources=sorted({e for _, r in items for e in r["sources"]}),
                   claims=list(dict.fromkeys(r["id"] for _, r in items)))


def revised(row, old, repairs):
    if row["status"] != "known":
        return []
    previous = {tuple(t[:2]) for t in old["path"]}
    proof = row["conditions"]
    issued = [proof["guards"][i-1][:2] for i in proof["keys"][0]]
    used = [port[:2] for port in row["path"]]
    return [dict(id=p["id"], conflict=p["conflict"], port=p["added"], primary=p["added"] in issued)
            for k in row["causes"] if old["event"] in (p := repairs[k])["conflict"] and
            p["added"] in used and tuple(p["added"]) not in previous]


def match(prefix, old, index, repairs):
    sites = old["sites"]
    original = set(sites)
    require(original <= index.keys(), "a previously issued member has disappeared")
    parts = []
    for first in sorted({index[i]["sites"][0] for i in sites}):
        row = index[first]
        require(set(row["sites"]) <= original and row["prior"] == old["prior"],
                "rebound to a different original object")
        parts.append(dict(sites=row["sites"], id=row["id"], status=row["status"],
                          value=row["value"], added=revised(row, old, repairs)))
    require(len(parts) > 1 or old["kind"] != "split", "collapsed a known member difference")
    overlap = all(prefix.column((a, b))[-1] == x for a, b, x in old["path"])
    return dict(failure=old, overlap=overlap, parts=parts, predicted=[index[i]["value"] for i in sites])


class ObjectReview:
    def __init__(self):
        self.counts = {name: Counter() for name in ("uniform", "split", "windows")}
        self.waiting = defaultdict(list)
        self.plan = None

    def expire(self, reason="expired"):
        require(self.plan is None, "unsettled object before history loss")
        for pending in self.waiting.values():
            for old in pending:
                self.counts[old["kind"]][reason] += 1
        self.waiting.clear()

    def issue(self, step, prefix, ticket):
        require(self.plan is None, "overlapping member requests")
        command = tuple(prefix.command)
        matched, carry = [], []
        if self.waiting.get(command):
            index = {i: row for row in ticket["rows"] for i in row["sites"]}
            repairs = {p["id"]: p for p in ticket["repairs"]}
            for old in self.waiting[command]:
                require(old["step"] < step, "contemporaneous object feedback")
                if all(prefix.current[i-1] == old["prior"] for i in old["sites"]):
                    matched.append(match(prefix, old, index, repairs))
                else:
                    carry.append(old)
        self.waiting[command] = carry
        self.plan = dict(step=step, before=ticket["before"], command=prefix.command, seal=ticket["seal"],
                         revisits=matched, windows=list(windows(prefix, ticket["phases"])))
        self.rows = ticket["rows"]

    def settle(self, event, sample):
        plan = self.plan
        require(plan is not None and plan["before"] != event and
                (sample is None or (sample.event == event and sample.command == plan["command"] and
                                    sample.before == plan["before"])), "unbound object evidence")
        plan["event"] = event
        for trial in plan["revisits"]:
            old = trial["failure"]
            counts = self.counts[old["kind"]]
            counts["revisited"] += 1
            if sample is None:
                trial["status"] = "boundary"
                counts["boundary"] += 1
                continue
            observed = [int(sample.windows[-1][k-1]) for k in old["sites"]]
            errors = losses(observed, trial["predicted"])
            errors["frozen"] = sum(v != old["value"] for v in observed)
            complete = errors["current"] is not None
            trial.update(observed=observed, losses=errors, status="paid" if complete else "incomplete")
            counts[trial["status"]] += 1
            counts["unanswered"] += trial["predicted"].count(None)
            if not complete:
                continue
            added = [r for p in trial["parts"] for r in p["added"]]
            same = trial["overlap"]
            fresh = any(r["primary"] for r in added)
            counts.update(members=len(observed), current=errors["current"], frozen=errors["frozen"],
                          uniform=errors["uniform"], beats_uniform=int(errors["current"] < errors["uniform"]),
                          fully_correct=int(not errors["current"]), overlap=int(same),
                          new_read=int(bool(added)), new_primary=int(fresh),
                          same_and_new=int(fresh and same))
            for group, allowed in (("overlap", same), ("new", fresh), ("same_and_new", same and fresh)):
                if allowed:
                    counts[group+"_members"] += len(observed)
                    counts[group+"_current"] += errors["current"]
                    counts[group+"_frozen"] += errors["frozen"]
                    counts[group+"_perfect"] += int(not errors["current"])
            # Price the newly used read only on the sites it actually served.
            for part in trial["parts"]:
                if not any(r["primary"] for r in part["added"]):
                    continue
                for k in part["sites"]:
                    actual = int(sample.windows[-1][k-1])
                    counts["served"] += 1
                    counts["served_correct"] += int(part["value"] == actual)
                    if same:
                        counts["same_served"] += 1
                        counts["same_fixed"] += int(part["value"] == actual != old["value"])
                        counts["same_harmed"] += int(part["value"] != actual == old["value"])
        for trial in plan["windows"]:
            counts = self.counts["windows"]
            counts["announced"] += 1
            if sample is None or trial["phase"] > len(sample.windows):
                trial["status"] = "boundary" if sample is None else "missing"
                counts[trial["status"]] += 1
                continue
            values = [int(sample.windows[trial["phase"]-1][k-1]) for k in trial["sites"]]
            costs = losses(values, trial["predictions"])
            trial.update(observed=values, losses=costs, status="paid")
            counts.update(paid=1, members=len(values), **costs,
                          beats_uniform=int(costs["current"] < costs["uniform"]),
                          fully_correct=int(not costs["current"]))
        self.plan = None
        if sample is None:
            self.expire()
        else:
            for row in self.rows:
                if row["status"] != "known":
                    continue
                actual = [int(sample.windows[-1][k-1]) for k in row["sites"]]
                if all(v == row["value"] for v in actual):
                    continue
                kind = "split" if len(set(actual)) > 1 else "uniform"
                self.counts[kind]["failed"] += 1
                old = dict(kind=kind, step=plan["step"], event=event, before=plan["before"], seal=plan["seal"],
                           actual=actual, **{k: row[k] for k in ("sites", "prior", "path", "id", "value")})
                self.waiting[tuple(sample.command)].append(old)
        self.rows = None
        return plan

    def finish(self):
        require(self.plan is None, "unsettled object request")
        result = {key: value.copy() for key, value in self.counts.items()}
        for pending in self.waiting.values():
            for old in pending:
                result[old["kind"]]["pending"] += 1
        for k in ("split", "uniform"):
            c = result[k]
            require(c["failed"] == c["revisited"]+c["pending"]+c["expired"] and
                    c["revisited"] == c["boundary"]+c["incomplete"]+c["paid"], "lost failure")
        return result
