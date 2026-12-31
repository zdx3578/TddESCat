"""Check deferred reads against dense raw preimages, never their reported answers."""
from hashlib import sha256
from itertools import combinations

from scripts.v22_method_clients import compatible
from scripts.v22_operational import require
from tests.bench.v14_computation_process import digest


def conflict_pairs(rows, target, ports):
    def key(row):
        return (row[0], *(row[i] for i in ports))
    pairs = {(i, j) for i, j in combinations(range(len(rows)), 2)
             if key(rows[i]) == key(rows[j]) and target[i] != target[j]}
    require(bool(pairs), "deferred a solved observation")
    return pairs


def discriminate(raw, request):
    pairs = conflict_pairs(request["rows"], request["target"], request["ports"])
    candidates = {}
    for index, values in enumerate(zip(*raw, strict=True), 1):
        if index in request.get("sensors", ()):
            continue
        support = {pair for pair in pairs if values[pair[0]] != values[pair[1]]}
        if support:
            candidates[index] = support
    chosen = []
    need = pairs.copy()
    while need:
        remaining = [(len(need & subset), -key) for key, subset in candidates.items()]
        if not remaining or max(remaining)[0] == 0:
            return []
        index = -max(remaining)[1]
        chosen.append(index)
        need -= candidates[index]
    for index in reversed(chosen.copy()):
        if all(any(n != index and pair in candidates[n] for n in chosen) for pair in pairs):
            chosen.remove(index)
    return chosen


class Delayed:
    def __init__(self, *, repair_all=False):
        self.repair_all = repair_all
        self.history = {}
        self.gaps = {}
        self.parents = {}
        self.opened = []
        self.released = set()

    def begin(self, event, frame):
        self.history[event] = (len(frame[0]), bytes(c for row in frame for c in row))
        self.opened = []

    def source(self, event):
        width, raw = self.history[event]
        column_order = b"".join(raw[j::width] for j in range(width))
        return sha256(column_order).hexdigest()

    def register(self, request):
        images = [self.source(e) for e in request["events"]]
        key = "revision-gap/" + digest(dict(scope=digest(request), images=images))
        require(key not in self.gaps, "reopened the same unresolved request")
        self.gaps[key] = request
        self.parents[key] = request["parent"]
        self.opened.append(dict(id=key, status="waiting",
                                **{k: request[k] for k in ("events", "purpose", "members", "ports", "parent")}))

    def wake(self, requests, profile):
        proposals = []
        for key, r in self.gaps.items():
            if r["purpose"] != "terminal":
                current = (requests or {}).get((r["purpose"], r["rows"][0][0]), set())
                if not compatible(r, profile) or current.isdisjoint(r["members"]):
                    continue
            raw = [self.history[e][1] for e in r["events"]]
            sites = discriminate(raw, r)
            projection = [[frame[n-1] for n in sites] for frame in raw]
            status = "distinguished" if sites else "indistinguishable"
            proposals.append(dict(id=key, status=status, events=r["events"], positions=sites, projection=projection))
        return proposals

    def collect(self, library, active, plan, paid, valid, independent):
        wakes = {x["id"]: x for x in plan["wakes"]}
        for key, r in list(self.gaps.items()):
            reader = None
            if not valid:
                status = "discontinuity"
            elif independent and key in wakes:
                w = wakes[key]
                status = w["status"]
                if w["positions"]:
                    rows = [(*x, *y) for x, y in zip(r["rows"], w["projection"], strict=True)]
                    ports = [*r["ports"], *range(len(r["rows"][0]), len(rows[0]))]
                    inputs = sorted({*r["dependencies"], key})
                    extra = [*r.get("sensors", []), *w["positions"]]
                    program = library.repair(active, 2*plan["sequence"]+1, r["members"], r["events"], r["groups"],
                                             inputs, rows, r["target"], r["purpose"], r["parent"], r["failure"],
                                             r.get("binding"), sensors=extra, selected=ports)
                    require(program, "lost a computed distinction")
                    reader, status = program["id"], "constructed"
                    self.released.add(reader)
                    paid["repairs"].append(program)
            else:
                continue
            del self.gaps[key]
            paid["reopened"].append(dict(id=key, status=status, reader=reader))

    def close(self, active, event, eligible, *, needed=()):
        keep = {event} if eligible else set()
        for action in active.values():
            if self.repair_all or action["method"] or action.get("sensors"):
                keep.update(action["events"])
        for question in self.gaps.values():
            keep.update(question["events"])
        self.history = {k: v for k, v in self.history.items() if k in keep}
        live = set(self.gaps)
        live.update(needed)
        # A second obstruction can outlive its active predecessor. Its
        # dependencies include the first gap, which still carries the
        # original method parent even when the new repair is literal.
        for question in self.gaps.values():
            live.update(question.get("dependencies", ()))
        for item in active.values():
            if item.get("sensors"):
                live.update(item["dependencies"])
        self.parents = {k: v for k, v in self.parents.items() if k in live}
