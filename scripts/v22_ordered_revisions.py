"""Recover the refinement program from a held-out obstruction and two other purposes.

The issue path accepts only a visible count vector. The cross-purpose search
knows the previous failed key and its visible rows, not the later rows or a
replacement port. It must discover a new distinguishing operand before the
old repair or the withdrawn map can be consulted for agreement.
"""
from itertools import combinations

from scripts.v22_operational import require
from scripts.v22_revision_binding import bind, learn, problem
from scripts.v22_visible_maps import compose, roots
from tests.bench.v14_computation_process import digest


def constraints(d):
    return {k: d[k] for k in ("purpose", "definition", "roots", "question", "guard", "value",
                               "operands", "supported", "failed", "actual")}


def generator(a, b):
    from scripts.v22_generated_methods import method_definition
    if a["purpose"] == b["purpose"] or not set(a["roots"]).isdisjoint(b["roots"]):
        return
    rule = learn(a, b)
    if not rule or rule["keep"] or len(rule["steps"]) != 1:
        return
    # The original residual question had a single fixed key. Recover the
    # same two reference operands when the key acquires more components.
    step, = rule["steps"]
    keep = len(a["ports"])
    tests = [t if abs(t) == 1 else (keep+2)*(1 if t > 0 else -1) for t in step["tests"]]
    discovery = dict(keep=keep, steps=[dict(step, tests=tests)])
    return dict(parent=method_definition(1, rule), discovery=discovery, source="last_argument",
                condition="separate_by_order", operation="restricted_projection")


def apply_generator(body, d):
    if (body["operation"] != "restricted_projection" or body["source"] != "last_argument" or
            body["condition"] != "separate_by_order" or body["parent"] != d["definition"]):
        return
    original = d["question"]
    selected = bind(body["discovery"], original)
    if not selected:
        return
    p = selected["ports"][-1]
    blocked = original["rows"][-1]
    if (not 2 <= p < len(blocked)-1 or d["guard"] == p or d["failed"] == d["actual"]
            or blocked[p] != d["failed"] or blocked[d["guard"]] != d["value"]):
        return
    witnessed = d["supported"]
    if len(witnessed) < 3 or len(set(witnessed)) < 2 or len(d["operands"]) != len(witnessed):
        return
    if any(row[d["guard"]] != d["value"] or row[p] != v
           for row, v in zip(d["operands"], witnessed, strict=True)):
        return
    # Two order closures are possible. Only a closure containing every
    # earlier success and rejecting the actual conflicting row survives.
    closures = [(up, edge) for up, edge in ((True, min(witnessed)), (False, max(witnessed)))
                if (blocked[p] < edge if up else blocked[p] > edge)]
    if len(closures) != 1:
        return
    up, boundary = closures[0]
    return dict(body=body, port=p, up=up, boundary=boundary, guard=d["guard"], value=d["value"],
                selection=selected)


def derive(a, b, d):
    if (d["purpose"] in (a["purpose"], b["purpose"]) or
            set(d["roots"]).intersection((*a["roots"], *b["roots"]))):
        return
    body = generator(a, b)
    if body:
        return apply_generator(body, d)


def fit(program, row):
    p = program["port"]
    if row[program["guard"]] != program["value"]:
        return None
    if (row[p] >= program["boundary"] if program["up"] else row[p] <= program["boundary"]):
        return row[p]


def integrated(plan):
    previous = {n: c["expected"] for c in plan["calls"] if c["purpose"] == "aggregate" for n in c["members"]}
    for c in plan["challenges"]:
        if c["answer"]["expected"] is not None:
            previous[c["members"][0]] = c["answer"]["expected"]
    for c in plan["visible"]["choices"]:
        previous[c["member"]] = c["expected"]
    return dict(calls=[dict(purpose="aggregate", members=[n], expected=v) for n, v in previous.items()],
                challenges=[])


class OrderRevisions:
    def __init__(self):
        self.witnesses = []
        self.requests = {}
        self.active = {}
        self.tried = set()
        self.used_sources = set()
        self.supported = {}
        self.closed = set()

    def note(self, item, site, query, actual, event, before, group, at):
        if item["method"]:
            if item["new_role"] and item["purpose"] == "aggregate":
                self.supported.setdefault((item["id"], site), dict(event=event, before=before, group=group,
                                                               at=at, actual=actual))
        elif (self.requests and not item["checked"] and not item["failure"] and len(item["ports"]) == 1
              and item["parent"] is None):
            witness = dict(scope=digest(dict(reader=item["scope"], site=site)), purpose=item["purpose"],
                           at=at, test=event, roots=sorted({*item["roots"], event, group, before}),
                           rows=item["rows"], target=item["target"], query=query, actual=actual,
                           ports=item["ports"], failure=None)
            self.witnesses.append(witness)

    def restore_sources(self, library, parent):
        # Resolve the existing declarations and pending independent
        # witnesses only when a real two-reader contradiction arrives.
        witnesses = (w for proof in library.methods[parent]["proofs"] for w in proof["examples"])
        available = [*witnesses, *(w for w, _, _ in library.pending.get((None, 1), ()))]
        seen = {e["scope"] for e in self.witnesses}
        for w in available:
            if "proven_at" not in w or w["scope"] in seen:
                continue
            seen.add(w["scope"])
            self.witnesses.append(dict(scope=w["scope"], purpose=w["purpose"], at=w["proven_at"],
                                       test=w["verified_event"],
                                       roots=w["verified_roots"], rows=w["rows"], target=w["target"],
                                       query=w["query"], actual=w["actual"], ports=w["ports"], failure=None))
        self.witnesses.sort(key=lambda w: w["at"])

    def capture(self, old, now, visible, library, plan, paid):
        result = []
        for v in paid["visible"]["results"]:
            if v["status"] != "refuted":
                continue
            n = v["member"]
            candidates = [u for u in [*paid["uses"], *paid["challenges"]] if u["purpose"] == "aggregate"
                          and n in u["members"] and u["status"] == "refuted" and u["new_role"]
                          and u["actual"] == v["actual"] and (u["id"], n) in self.supported]
            for u in candidates:
                r = old[u["id"]]
                if r["generation"] != 1 or len(r["ports"]) != 1 or r.get("sensors"):
                    continue
                c = next((now[t["id"]] for t in paid["repairs"] if t["failure"] and n in t["members"]
                          and t["parent"] == r["method"] and t["purpose"] == r["purpose"]
                          and t["events"][:-1] == r["events"] and t["events"][-1] == paid["event"]), None)
                if not c:
                    continue
                domain = tuple(r["binding"]), r["rows"][0][0], n
                rows = visible.rows[domain]
                current = rows[-1]
                require(current["event"] == paid["event"] and current["observed"] == v["actual"],
                        "projection and repaired key have different observations")
                guard = v["guard"]
                value = current["row"][guard]
                prior = [s for s in rows[:-1] if s["row"][guard] == value]
                confirmed = self.supported[r["id"], n]
                source = set(r["roots"]) | roots(confirmed)
                for s in rows:
                    source |= roots(s)
                question = problem([*r["rows"], current["row"]], [*r["target"], v["actual"]], r["ports"])
                d = dict(purpose=r["purpose"], generation=r["generation"], parent=r["method"],
                         definition=r["definition"], at=2*plan["sequence"]+1, roots=sorted(source),
                         question=question, domain=domain, event=paid["event"], guard=guard, value=value,
                         operands=[s["row"] for s in prior], supported=[s["observed"] for s in prior],
                         failed=v["expected"], actual=v["actual"], reader=r["id"], confirmed=confirmed,
                         denied="replacement" in u, old_expected=u["expected"], map=v["id"],
                         correction=c["id"], supplied=c["ports"], original_port=v["port"])
                index = "order-request/"+digest(d)
                self.requests[index] = d
                self.restore_sources(library, r["method"])
                result.append(dict(id=index, reader=d["reader"], map=d["map"], parent=d["parent"],
                                   correction=d["correction"], denied=d["denied"], at=d["at"]))
        return result

    def priority(self, job):
        request = self.requests[job]
        return request["at"], request["domain"][-1], job

    def activate(self, at, invalid):
        result = []
        for job in sorted(self.requests, key=self.priority):
            d = self.requests[job]
            if job in self.closed:
                continue
            existing = self.active.get(job)
            if existing:
                if existing["roots"].isdisjoint(invalid) and existing["id"] not in invalid:
                    continue
                if existing["paid"] and existing["basis"].isdisjoint(invalid):
                    existing.update(id=existing["trial"], paid=False, roots=existing["basis"], proof=None)
                    continue
                del self.active[job]
            if at < d["at"] or set(d["roots"]).intersection(invalid) or d["parent"] in invalid or job in invalid:
                continue
            valid = [t for t in self.witnesses if t["at"] <= at and t["purpose"] != d["purpose"] and
                     set(t["roots"]).isdisjoint(invalid) and set(t["roots"]).isdisjoint(d["roots"])]
            if len({x["purpose"] for x in valid}) < 2:
                continue
            for left, right in combinations(valid, 2):
                if left["purpose"] == right["purpose"]:
                    continue
                evidence_key = job, tuple(sorted(set(left["roots"]) | set(right["roots"])))
                if evidence_key in self.used_sources:
                    continue
                key = job, left["scope"], right["scope"]
                if key in self.tried:
                    continue
                self.tried.add(key)
                recipe = derive(left, right, constraints(d))
                if not recipe:
                    continue
                if "supplied" in d and (recipe["selection"]["ports"] != d["supplied"] or
                                        recipe["port"] != d["original_port"]):
                    continue
                sources = [left["scope"], right["scope"]]
                method = dict(parent=d["parent"], sources=sources, body=recipe["body"], at=at,
                              generation=d["generation"]+1, trigger=job)
                generator = "order-generator/"+digest(method)
                claim = dict(generator=generator, request=job, program=recipe, at=at)
                trial = "order-trial/"+digest(claim)
                if generator in invalid or trial in invalid:
                    continue
                evidence = {*left["roots"], *right["roots"], *d["roots"], d["parent"], job, generator, trial}
                self.used_sources.add(evidence_key)
                self.active[job] = dict(id=trial, roots=evidence, paid=False, claim=claim, trial=trial,
                                        basis=evidence, method=method, proof=None)
                result.append(dict(id=trial, method=method, **claim))
                break
        return result

    def offer(self, view, plan, profile):
        offer = dict(probes=[], choices=[])
        if not view:
            return offer
        occupied = {c["member"] for c in plan["visible"]["choices"]}
        for job in sorted(self.active, key=self.priority):
            t = self.active[job]
            domain = self.requests[job]["domain"]
            n = domain[-1]
            if domain[:-1] != (tuple(view["key"]), view["row"][0]) or n in occupied:
                continue
            expected = fit(t["claim"]["program"], view["row"])
            lo, hi = view["limits"][n-1]
            if expected is None or lo == hi or not lo <= expected <= hi:
                continue
            item = dict(id=t["id"], request=job, member=n, expected=expected)
            offer["choices" if t["paid"] else "probes"].append(item)
            occupied.add(n)
        return compose(view, offer, integrated(plan), profile)

    def settle(self, plan, paid, old, now, visible, library, eligible):
        result = dict(results=[], requests=[], derived=[], authorized=[], withdrawn=[])
        if not eligible:
            for t in [*plan["ordered"]["probes"], *plan["ordered"]["choices"]]:
                result["results"].append(dict(t, actual=None, status="unknown", probe=t in plan["ordered"]["probes"]))
            self.__init__()
            return result
        at = 2*plan["sequence"]+1
        for label in ("probes", "choices"):
            for t in plan["ordered"][label]:
                job = t["request"]
                current = self.active[job]
                domain = self.requests[job]["domain"]
                records = visible.rows.get(domain, ())
                actual = None
                if (records and records[-1]["event"] == paid["event"] and records[-1]["at"] == at and
                        current["roots"].isdisjoint((paid["group"], paid["event"]))):
                    actual = records[-1]["observed"]
                status = "unknown" if actual is None else "supported" if actual == t["expected"] else "refuted"
                result["results"].append(dict(t, actual=actual, status=status, probe=not current["paid"]))
                if status == "refuted":
                    result["withdrawn"].append(current["id"])
                    del self.active[job]
                    self.closed.add(job)
                elif status == "supported" and not current["paid"]:
                    proof = dict(trial=current["id"], before=plan["before"], event=paid["event"],
                                 group=paid["group"], at=at)
                    reader = "order-reader/"+digest(proof)
                    current.update(id=reader, paid=True, roots=current["roots"] | roots(proof), proof=proof)
                    result["authorized"].append(dict(proof, id=reader))
        result["requests"] = self.capture(old, now, visible, library, plan, paid)
        result["derived"] = self.activate(at, set())
        self.supported = {k: v for k, v in self.supported.items() if k[0] in now}
        return result
