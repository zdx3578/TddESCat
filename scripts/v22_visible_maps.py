"""Independent recovery of guarded projections on exposed finite counts.

The control law is a projection of a visible count, not a lookup of the
forecast. A differing pair creates a trial, a later pre-issued test may
authorize it, and every further independent contradiction retires it.
"""
from collections import defaultdict

from scripts.v22_operational import require
from tests.bench.v14_computation_process import digest


def independent_search(records, *, guarded=True):
    """Rebuild viable projections by exhaustive, single-guard partitioning."""
    if len(records) < 2:
        return {}
    width = len(records[0]["row"])
    result = {}
    # Slot zero is the fixed type bound. The immediately issued and
    # preceding command codes are valid predicates, never count outputs.
    for port in range(2, width-1):
        negative = next((r for r in records if r["row"][port] != r["observed"]), None)
        guards = [0] if negative is None else (range(1, width) if guarded else ())
        for guard in guards:
            if guard == port:
                continue
            partitions = defaultdict(list)
            for r in records:
                value = r["row"][guard]
                if value != -1:
                    partitions[value].append(r)
            for value, rows in partitions.items():
                if len(rows) < 2 or any(s["row"][port] != s["observed"] for s in rows):
                    continue
                if len({s["observed"] for s in rows}) < 2:
                    continue
                result[guard, value, port] = rows, negative
    return result


def hidden(record, invalid):
    return record["id"] in invalid or record["trial"] in invalid or not record["reads"].isdisjoint(invalid)


def roots(row):
    return {row["before"], row["event"], row["group"]}


def visible_view(profile, command, earlier, area):
    if not profile:
        return None
    from scripts.v22_generated_methods import client_row
    from scripts.v22_revision_bounds import intervals

    row = client_row(None, 1, command, earlier, "aggregate", area, profile)
    bounds = intervals(profile["basis"])
    return dict(key=profile["binding"], row=list(row), limits=[list(bounds([n])) for n in range(1, profile["binding"][1]+1)])


def compose(view, offer, plan, profile):
    """An alternative must coexist with the other already admitted answers."""
    if not offer["choices"]:
        return offer
    from scripts.v22_revision_bounds import intervals, joint

    prior = {n: c["expected"] for c in plan["calls"] if c["purpose"] == "aggregate" for n in c["members"]}
    for c in plan["challenges"]:
        if c["answer"]["expected"] is not None:
            prior[c["members"][0]] = c["answer"]["expected"]
    bounds = intervals(profile["basis"])
    candidates = {c["member"]: c for c in offer["choices"]}
    while candidates:
        current = prior | {n: c["expected"] for n, c in candidates.items()}
        conflict = joint(bounds, current)
        if not conflict:
            break
        drop = set(candidates).intersection(conflict["subset"])
        require(drop, "inconsistent baseline invoices")
        for n in drop:
            del candidates[n]
    return dict(offer, choices=list(candidates.values()))


class VisibleMaps:
    def __init__(self, *, guarded=True):
        self.rows = defaultdict(list)
        self.rules = defaultdict(dict)
        self.guarded = guarded
        self.sequence = -1

    def propose(self, view, sequence, *, invalid=()):
        require(sequence > self.sequence, "out of order map request")
        choices, probes, reads = [], [], set()
        if view:
            q = view["row"]
            for n, (lo, hi) in enumerate(view["limits"], 1):
                if lo == hi:
                    continue
                domain = tuple(view["key"]), q[0], n
                if invalid and any(not roots(s).isdisjoint(invalid) for s in self.rows.get(domain, ())):
                    continue
                contenders = []
                for (guard, value, port), t in sorted(self.rules.get(domain, {}).items()):
                    if q[guard] != value or hidden(t, invalid):
                        continue
                    forecast = q[port]
                    item = dict(id=t["id"], member=n, expected=forecast, guard=guard, port=port)
                    if t["published"]:
                        if lo <= forecast <= hi:
                            contenders.append((t["size"], item))
                    else:
                        probes.append(item)
                        reads.add(t["id"])
                if contenders:
                    best = max(size for size, _ in contenders)
                    supported = [c for size, c in contenders if size == best]
                    if len({c["expected"] for c in supported}) == 1:
                        c = supported[0]
                        fresh = all(s["observed"] != c["expected"] for s in self.rows[domain])
                        choices.append(dict(c, support=best, fresh=fresh))
                        reads.add(c["id"])
        return dict(sequence=sequence, probes=probes, choices=choices, reads=sorted(reads))

    def settle(self, offer, view, event, before, group, amounts, eligible, *, invalid=()):
        seq = offer["sequence"]
        require(seq > self.sequence, "replayed visible count receipt")
        self.sequence = seq
        res = dict(results=[], proposed=[], published=[], withdrawn=[])
        if not eligible:
            self.rows.clear()
            self.rules.clear()
            res["results"] = [dict(c, actual=None, status="unknown") for c in offer["choices"]]
            return res
        probes = {t["id"]: t for t in offer["probes"]}
        choices = {t["member"]: t for t in offer["choices"]}
        if not view:
            return res
        q = view["row"]
        for n, (lo, hi) in enumerate(view["limits"], 1):
            if lo == hi:
                continue
            domain = tuple(view["key"]), q[0], n
            previous, records = self.rules[domain], self.rows[domain]
            if invalid:
                if any(not roots(s).isdisjoint(invalid) for s in records):
                    previous.clear()
                    records[:] = [s for s in records if roots(s).isdisjoint(invalid)]
                for k, rule in list(previous.items()):
                    if hidden(rule, invalid):
                        del previous[k]
            fresh = bool(eligible and amounts is not None and group and
                         not set((group, event, before)).intersection(invalid)
                         and all(group not in (r["group"], r["event"]) and event not in
                                 (r["group"], r["event"]) for r in records))
            actual = amounts[n-1] if fresh else None
            if n in choices:
                c = choices[n]
                valid = fresh and any(t["id"] == c["id"] for t in previous.values())
                status = "unknown" if not valid else "supported" if actual == c["expected"] else "refuted"
                res["results"].append(dict(c, actual=actual if valid else None, status=status))
            if not fresh:
                continue
            require(lo <= actual <= hi, "unreachable actual count")
            observed = dict(event=event, before=before, group=group, row=q, observed=actual, at=2*seq+1)
            records.append(observed)
            valid = independent_search(records, guarded=self.guarded)
            for k, t in sorted(list(previous.items())):
                if k not in valid:
                    require(q[k[0]] == k[1] and q[k[2]] != actual, "retirement without a contradiction")
                    res["withdrawn"].append(dict(id=t["id"], member=n, expected=q[k[2]], actual=actual,
                                                 published=t["published"]))
                    del previous[k]
            for k, (cases, negative) in sorted(valid.items()):
                guard, value, port = k
                if k not in previous:
                    witness = negative["event"] if negative else None
                    draft = dict(domain=domain, guard=guard, value=value, port=port, negative=witness,
                                 events=[r["event"] for r in cases], at=2*seq+1)
                    index = "visible-trial/"+digest(draft)
                    evidence = cases if not negative else [*cases, negative]
                    source = set().union(*(roots(r) for r in evidence))
                    if index not in invalid:
                        previous[k] = dict(id=index, trial=index, size=len(cases), published=False, reads=source)
                        res["proposed"].append(dict(draft, id=index))
                    continue
                t = previous[k]
                t["size"] = len(cases)
                if not t["published"] and t["id"] in probes:
                    test = probes[t["id"]]
                    require(test["expected"] == actual and q[guard] == value and q[port] == actual,
                            "unwitnessed projection")
                    proof = dict(trial=t["id"], member=n, event=event, group=group, before=before, at=2*seq+1)
                    index = "visible-map/"+digest(proof)
                    t.update(id=index, published=True, reads=t["reads"] | roots(observed))
                    res["published"].append(dict(proof, id=index))
        return res
