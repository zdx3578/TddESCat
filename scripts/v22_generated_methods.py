"""Reconstruct finite method induction, requests and payouts from raw commands.

This auditor stores prior *full* images. It has no Julia syntax evaluator,
runtime cache, native quotient, generated answer columns or game selectors.
A table on projected tuples is the independent reference semantics.
"""
from collections import Counter, defaultdict
from functools import lru_cache

from scripts.v22_operational import require
from scripts import v22_method_clients as client
from scripts import v22_revision_binding as binding_search
from scripts.v22_revision_gaps import Delayed
from scripts.v22_revision_evidence import representatives
from tests.bench.v14_computation_process import digest


def syntax(ports, kind="slot"):
    result = [kind, 0]
    for i in ports:
        result = ["call", "join", [result, ["call", "read", [[kind, i]]]]]
    return result


@lru_cache
def definition(n):
    return method_definition(n)


def method_definition(n, search=None):
    slots = range(1, n+1)
    shape = ["call", "edit", [["parameter", 0], syntax(slots, "parameter")]]
    material = dict(version=1, pattern=shape, sorts=["Key"]+["Visible"]*n,
                       bindings=[["old"]]+[["port", j] for j in slots],
                       occurrences=[1, 1, *(i+1 for i in slots)], phase="before", effect="pure")
    if search is not None:
        material.update(version=2, discovery=search)
    return digest(material)


def encode(command):
    if command is None:
        return -1
    a, x, y = command
    return (a*65+x+1)*65+y+1


def ink(grid, n):
    y, x = divmod(n-1, len(grid[0]))
    return grid[y][x]


def inputs(grid, n, command, earlier):
    y, x = divmod(n-1, len(grid[0]))
    adjacent = [grid[i][j] if 0 <= i < len(grid) and 0 <= j < len(grid[0]) else -1
                for i, j in ((y-1, x), (y, x-1), (y+1, x), (y, x+1))]
    return (grid[y][x], encode(command), *adjacent, encode(earlier))


def client_row(frame, n, command, earlier, purpose, value, profile):
    if purpose == "aggregate":
        return (value, encode(command), *profile["requested"], encode(earlier))
    row = inputs(frame, n, command, earlier)
    return row if purpose == "terminal" else (value, *row[1:], row[0])


def observed_row(frame, n, command, earlier, item, profile):
    base = client_row(frame, n, command, earlier, item["purpose"], item["rows"][0][0], profile)
    return (*base, *(ink(frame, m) for m in item.get("sensors", ())))


def project(row, ports):
    return (row[0], *(row[i] for i in ports))


def table(rows, target, ports):
    data = defaultdict(set)
    for row, value in zip(rows, target, strict=True):
        key = project(row, ports)
        if -1 in key:
            return None
        data[key].add(value)
    if all(len(v) == 1 for v in data.values()):
        return {key: next(iter(v)) for key, v in data.items()}


def article(claim, parent, depth, at, desc):
    body = dict(kind="program", locator="revision/"+claim, version=depth, acquired=at,
                definition=desc, purpose="computation", premises=["visible", "separate", "replayed"],
                inputs=["old_key", "permitted_projections"], output="read_program", effect="pure",
                groups=[], distance=None, parents=[parent] if parent else [])
    return "knowledge-source/"+digest(body)


def invocation(method, depth, at, reader, ports, width, result, roots, question=None):
    question = question or dict(old=["slot", 0], ports=ports, width=width)
    body = dict(source=method, version=depth, reader=reader, at=at, purpose="computation",
                argument=digest(question), answer=digest(result), reads=sorted({method, *roots}))
    return "knowledge-use/"+digest(body)


class Publications:
    def __init__(self, version=2):
        self.version = version
        self.delayed = Delayed(repair_all=version >= 4) if version >= 2 else None
        self.methods = {}
        self.pending = defaultdict(list)
        self.probe_meter = None

    def bind(self, rule, question, raw, sensors):
        return binding_search.bind(rule, question, images=raw, skip=sensors, meter=self.probe_meter)

    def proof(self, key, roots, at):
        if key not in self.methods:
            return None
        m = self.methods[key]
        for p in m["proofs"]:
            if p["at"] >= at or roots.intersection(p["roots"]):
                continue
            if m["parent"] is None:
                return p
            upstream = self.proof(m["parent"], roots | p["roots"], at)
            if upstream:
                return dict(p, roots=p["roots"] | upstream["roots"])
        return None

    def admit(self, current, event, group, before, settled, site, inputs=None, verdict=None):
        if current["checked"]:
            return
        current["checked"] = True
        if current["origin"] == "generated":
            return
        current = dict(current, scope=digest(dict(reader=current["scope"], site=site)))
        if self.version >= 3:
            current.update(query=inputs, actual=verdict)
        source = set(current["roots"]) | {event, group, before}
        parent = current["parent"]
        n = len(current["ports"])
        if self.version >= 7 and parent is None and n == 1 and not current["failure"]:
            current.update(proven_at=settled, verified_roots=sorted(source), verified_event=event)
        waiting = self.pending[parent, n]
        for other, roots, _ in waiting:
            if source.intersection(roots):
                continue
            support = roots | source
            ancestry = set()
            ancestor = None
            depth = 1
            if parent is not None:
                prior = self.proof(parent, support, min(current["at"], other["at"]))
                if prior is None:
                    continue
                ancestry = prior["roots"]
                ancestor = self.methods[parent]["definition"]
                depth += self.methods[parent]["generation"]
                for a in (other, current):
                    f = a["failure"]
                    j = f["row"]-1
                    ref = table(a["rows"][:j], a["target"][:j], f["ports"])
                    require(ancestor == f["parent"] and f["expected"] != a["target"][j] and
                            ref[project(a["rows"][j], f["ports"])] == f["expected"],
                            "unverified parent counterexample")
            if self.version >= 4 and parent is None:
                for a in (other, current):
                    f = a["failure"]
                    if f:
                        ref = table(a["rows"][:-1], a["target"][:-1], f["ports"])
                        require(f["parent"] is None and f["event"] == a["events"][-1] and
                                f["row"] == len(a["rows"]) and f["program"] == syntax(f["ports"]) and
                                ref[project(a["rows"][-1], f["ports"])] == f["expected"] != a["target"][-1],
                                "unverified concrete counterexample")
            discovery = None
            if self.version >= 3:
                discovery = binding_search.learn(other, current)
                if discovery is None:
                    continue
            desc = method_definition(n, discovery)
            require(desc != ancestor, "unchanged method")
            fact = dict(definition=desc, roots=sorted(support | ancestry), through=settled,
                        parent=ancestor, generation=depth)
            claim = digest(fact)
            mid = next((i for i, m in self.methods.items()
                        if m["definition"] == desc and m["parent"] == parent), None)
            status = "reproved"
            if mid is None:
                mid = article(claim, parent, depth, settled, desc)
                self.methods[mid] = dict(definition=desc, parent=parent, generation=depth, arity=n, proofs=[], discovery=discovery)
                status = "published"
            proofs = self.methods[mid]["proofs"]
            if any(p["roots"] == support for p in proofs):
                continue
            proofs.append(dict(roots=support, at=settled, examples=(other, current)))
            waiting.clear()
            publication = dict(status=status, id=mid, definition=desc, parent=parent, generation=depth,
                        support=sorted(support), claim=claim, demonstrations=[other["scope"], current["scope"]])
            if discovery is not None:
                publication["discovery"] = discovery
            return publication
        if all(paid != event for _, _, paid in waiting):
            waiting.append((current, source, event))

    def repair(self, state, when, members, events, groups, dependencies, rows, target,
               purpose="terminal", parent=None, failure=None, binding=None, sensors=(), selected=None):
        if len(set(groups)) != len(groups):
            return
        known = failure["ports"] if failure else []
        require(table(rows, target, known) is None, "repair without conflict")
        basis = dict(at=when, events=events, groups=groups, dependencies=dependencies, purpose=purpose,
                     members=members, ports=known, rows=rows, target=target, failure=failure, parent=parent)
        if purpose == "aggregate":
            basis["binding"] = binding
        if sensors:
            basis["sensors"] = sensors
        roots = {*events, *groups, *dependencies}
        search = question = chosen = None
        if self.version >= 3:
            # Attempt the inferred search before concrete repair. The latter
            # stays available even when the method is absent or unhelpful.
            for mid, m in self.methods.items():
                if m["parent"] != parent or m["discovery"]["keep"] != len(known):
                    continue
                if not self.proof(mid, roots, when):
                    continue
                question = binding_search.problem(rows, target, known)
                raw = ([self.delayed.history[e][1] for e in events] if selected is None else None)
                search = self.bind(m["discovery"], question, raw, sensors)
                if search is not None:
                    selected = search["ports"]
                    chosen = mid
                    if search["site"]:
                        site = search["site"]
                        question["images"] = [self.delayed.source(e) for e in events]
                        sensors = [*sensors, site]
                        rows = [(*r, values[site-1]) for r, values in zip(rows, raw, strict=True)]
                        basis.update(sensors=sensors, rows=rows)
                    search["question"] = digest(question)
                    break
        if selected is not None:
            ports = selected
            reference = table(rows, target, ports)
            require(reference is not None, "non-functional late distinction")
        else:
            for port in range(1, len(rows[0])):
                if port in known:
                    continue
                ports = [*known, port]
                reference = table(rows, target, ports)
                if reference is not None:
                    break
            else:
                if self.delayed:
                    self.delayed.register(basis)
                return
        basis["ports"] = ports
        scope = digest(basis)
        program = syntax(ports)
        method = inv = desc = None
        generation = 0
        origin = "literal" if parent is None else "correction"
        unseen = new_role = cross_purpose = False
        teaching = set()
        for mid, m in self.methods.items():
            if self.version >= 3 and mid != chosen:
                continue
            if m["arity"] != len(ports) or m["parent"] != parent:
                continue
            proof = self.proof(mid, roots, when)
            if proof is not None:
                method = mid
                desc = m["definition"]
                generation = m["generation"]
                origin = "generated"
                inv = invocation(method, generation, when, scope, ports, len(rows[0]), program, roots, question)
                unseen = all(x["ports"] != ports for x in proof["examples"])
                new_role = all(x["purpose"] != purpose for x in proof["examples"])
                cross_purpose = new_role and len({x["purpose"] for x in proof["examples"]}) == 2
                teaching = proof["roots"]
                break
        key = "revision-reader/"+digest(dict(scope=scope, method=method, events=events, invocation=inv,
                                             program=program))
        item = dict(id=key, scope=scope, method=method, definition=desc, invocation=inv, generation=generation,
                    purpose=purpose, origin=origin, events=events, groups=groups, members=members, ports=ports,
                    program=program, parent=parent, failure=failure, unseen=unseen, new_role=new_role)
        if search:
            item["search"] = search
        if sensors:
            item["sensors"] = sensors
        state[key] = dict(item, at=when, rows=rows, target=target, checked=False, dependencies=dependencies,
                          reference=reference, roots=roots, teaching=teaching, cross_purpose=cross_purpose, binding=binding)
        return item


class MethodReview:
    def __init__(self, version=2):
        require(type(version) is int and version in (1, 2, 3, 4, 5, 6, 7, 8), "unsupported method protocol")
        self.version = version
        if version >= 6:
            from scripts.v22_visible_maps import VisibleMaps
            self.maps = VisibleMaps()
        if version >= 7:
            from scripts.v22_ordered_revisions import OrderRevisions
            self.ordered = OrderRevisions()
        if version == 8:
            from scripts.v22_fibre_runtime import FibreReview
            from scripts.v22_fibre_policy import FibreReviewPolicy
            self.fibre = FibreReview()
            self.selection = FibreReviewPolicy()
        self.evidence = None
        self.checked_readers = set()
        self.library = Publications(version)
        self.active = {}
        self.previous = None
        self.sequence = -1

    def forecast(self, sequence, before, cmd, frame, requests=None, profile=None, *, review=False):
        p = self.previous
        ready = p and self.sequence+1 == sequence and p["event"] == before and cmd[0] not in (0, 7)
        calls, reads, unknown = [], set(), 0
        occupied, skipped = set(), 0
        # Python preserves insertion order. A digest of an event or an
        # output identifier must never break a tie between demonstrations.
        for key in self.active if ready else []:
            t = self.active[key]
            if not client.compatible(t, profile):
                continue
            cases = defaultdict(list)
            for n in t["members"]:
                if t["purpose"] != "terminal" and n not in (requests or {}).get((t["purpose"], t["rows"][0][0]), ()):
                    continue
                role = (t["purpose"], t["rows"][0][0], n)
                if self.version >= 4 and role in occupied:
                    skipped += 1
                    continue
                row = observed_row(frame, n, cmd, p["command"], t, profile)
                v = project(row, t["ports"])
                answer = t["reference"].get(v)
                if answer is None:
                    unknown += 1
                else:
                    cases[v].append(n)
                    if self.version >= 4:
                        occupied.add(role)
            for v, sites in sorted(cases.items()):
                calls.append(dict(id=key, method=t["method"], generation=t["generation"], purpose=t["purpose"],
                                  inputs=list(v), expected=t["reference"][v], members=sites))
                reads.update(t["events"])
        body = dict(version=self.version, before=before, command=cmd, sequence=sequence, calls=calls, unknown=unknown)
        if self.version >= 4:
            body["skipped"] = skipped
        if self.version >= 5:
            from scripts.v22_revision_bounds import screen
            def read(key, n):
                return observed_row(frame, n, cmd, p["command"], self.active[key], profile)
            body["calls"], body["challenges"] = screen((profile or {}).get("basis"), calls, self.active, read)
        if self.version >= 6:
            from scripts.v22_visible_maps import compose, visible_view
            area = len(frame)*len(frame[0])
            view = visible_view(profile, cmd, p["command"], area) if ready else None
            body["visible"] = compose(view, self.maps.propose(view, sequence), body, profile)
            if self.version >= 7:
                body["ordered"] = self.ordered.offer(view, body, profile)
        if self.library.delayed:
            body["wakes"] = self.library.delayed.wake(requests, profile) if ready else []
            for w in body["wakes"]:
                reads.update(w["events"])
        body["reads"] = sorted(reads)
        if requests:
            body["clients"] = client.client_seal(requests, profile)
        if self.version == 8:
            body["fibre"] = self.fibre.preview(self, body, frame, requests or {}, profile, bool(ready))
            if review:
                body["fibre"] = self.selection.preview(self, body, body["fibre"])
            body["reads"] = sorted(reads.union(body["fibre"]["reads"]))
        return dict(body, seal=digest(body))

    def can_correct(self, item):
        return self.version >= 4 or bool(item["method"])

    def simulate(self, sequence, before, event, group, cmd, frame, frames, continuous, decision=None, check=None):
        require(self.sequence < sequence, "duplicate method settlement")
        requests, profile = client.clients(decision, before, cmd, frame, bounded=self.version >= 5)
        from scripts.v22_fibre_policy import reviewed
        use_policy = self.version == 8 and reviewed(decision)
        plan = self.forecast(sequence, before, cmd, frame, requests, profile, review=use_policy)
        p = self.previous
        eligible = continuous and cmd[0] not in (0, 7)
        valid = eligible and p and p["event"] == before and self.sequence+1 == sequence
        self.sequence = sequence
        issued, settled = sequence*2, sequence*2+1
        after = frames[-1]
        answers = client.measured(requests, frames, event, cmd, check, profile) if eligible else {}
        lost = defaultdict(set)
        paid = dict(version=self.version, event=event, group=group, seal=plan["seal"], conflicts=[], repairs=[],
                    publications=[], uses=[], withdrawn=[], unknown=plan["unknown"])
        delayed = self.library.delayed
        if delayed:
            delayed.begin(event, frame)
            paid.update(obstructions=delayed.opened, reopened=[])
        if self.version == 8:
            paid["fibre"] = self.fibre.settle(self, plan, frame, after, answers, event, group, bool(valid))
            if use_policy:
                paid["fibre"]["policy"] = self.selection.settle(plan, paid["fibre"], event, eligible)
        if self.version >= 5:
            paid["challenges"] = []
        if self.version >= 7:
            ordered_before = {c["id"]: self.active[c["id"]] for c in [*plan["calls"], *plan["challenges"]]
                              if c["purpose"] == "aggregate" and c["method"]}
        for c in [*plan["calls"], *plan.get("challenges", ())]:
            key = c["id"]
            item = self.active[key]
            separate = bool(valid and group and group not in item["groups"] and event not in item["events"]
                            and not item["teaching"].intersection((group, event)))
            outputs = defaultdict(list)
            for n in c["members"]:
                value, state, row = None, "unknown", ()
                purpose, bound = item["purpose"], item["rows"][0][0]
                if separate and (purpose != "aggregate" or (purpose, bound, n) in answers):
                    value = ink(after, n) if purpose == "terminal" else answers[purpose, bound, n]
                    state = "supported" if value == c["expected"] else "refuted"
                    if state == "refuted":
                        row = observed_row(frame, n, cmd, p["command"], item, profile)
                outputs[state, value, row].append(n)
            for (status, actual, row), sites in sorted(outputs.items()):
                outcome = dict(id=key, method=item["method"], generation=c["generation"],
                    purpose=c["purpose"], expected=c["expected"], actual=actual, status=status,
                    unseen=status != "unknown" and item["unseen"],
                    new_role=status != "unknown" and item["new_role"], members=sites)
                if status != "unknown" and item["new_role"]:
                    outcome["cross_purpose"] = item["cross_purpose"]
                if "answer" in c:
                    estimate = c["answer"]["expected"]
                    outcome["replacement"] = ("open" if estimate is None else "unknown" if status == "unknown"
                                              else "supported" if estimate == actual else "refuted")
                    paid["challenges"].append(outcome)
                    if status == "supported":
                        continue
                else:
                    paid["uses"].append(outcome)
                if status == "supported":
                    if self.version == 8 and group == event:
                        self.fibre.note(item, sites[0], event, before, sequence)
                    query_row = (observed_row(frame, sites[0], cmd, p["command"], item, profile)
                              if self.version >= 3 and not item["method"] and not item["checked"] else None)
                    if self.version >= 7:
                        self.ordered.note(item, sites[0], query_row, actual, event, before, group, settled)
                    publication = self.library.admit(item, event, group, before, settled, sites[0], query_row, actual)
                    if publication:
                        paid["publications"].append(publication)
                elif status == "refuted":
                    lost[key].update(sites)
                    if self.can_correct(item):
                        evidence = dict(parent=item["definition"], issued=issued, settled=settled,
                                        row=len(item["rows"])+1, event=event, expected=c["expected"],
                                        ports=item["ports"], program=item["program"])
                        added = self.library.repair(self.active, settled, sites, [*item["events"], event],
                            [*item["groups"], group], sorted({*item["dependencies"], before}),
                            [*item["rows"], row], [*item["target"], actual], item["purpose"],
                            item["method"], evidence, item["binding"], sensors=item.get("sensors", ()))
                        if added:
                            paid["repairs"].append(added)
        for key, sites in sorted(lost.items()):
            t = self.active[key]
            t["members"] = sorted(set(t["members"])-sites)
            if not t["members"]:
                del self.active[key]
            paid["withdrawn"].append(dict(id=key, members=sorted(sites), closed=not t["members"], cause="refutation"))
        if delayed:
            delayed.collect(self.library, self.active, plan, paid, valid, bool(group))
        if not valid:
            for key, t in sorted(self.active.items()):
                paid["withdrawn"].append(dict(id=key, members=t["members"], closed=True, cause="discontinuity"))
            self.active.clear()
        elif group and p["group"] and p["group"] != group:
            issued_set = ({(x["id"], n) for x in plan["calls"] for n in x["members"]}
                          if self.version >= 4 else None)
            blocked = {(n, t["rows"][0][0]) for t in self.active.values()
                       if t["purpose"] == "terminal" for n in t["members"]
                       if issued_set is None or t["at"] == settled or (t["id"], n) in issued_set}
            clashes = defaultdict(list)
            for y, (a, b, d) in enumerate(zip(p["frame"], frame, after, strict=True)):
                for x, (old, prior, value) in enumerate(zip(a, b, d, strict=True)):
                    n = 1+y*len(b)+x
                    if old == prior != value and (n, old) not in blocked:
                        u = inputs(p["frame"], n, p["command"], p["earlier"])
                        v = inputs(frame, n, cmd, p["command"])
                        clashes[u, v, value].append(n)
            for (u, v, value), sites in sorted(clashes.items()):
                events = [p["event"], event]
                paid["conflicts"].append(dict(members=sites, events=events, purpose="terminal"))
                extra = self.library.repair(self.active, settled, sites, events, [p["group"], group],
                                            [p["before"]], [u, v], [u[0], value])
                if extra:
                    paid["repairs"].append(extra)
            if answers:
                def observe(n, purpose, value):
                    return (client_row(p["frame"], n, p["command"], p["earlier"], purpose, value, p["profile"]),
                            client_row(frame, n, cmd, p["command"], purpose, value, profile))
                client.conflicts(self.library, self.active, p, answers, observe, profile, event, group, settled, paid, issued_set)
        if delayed:
            if self.version == 8:
                delayed.close(self.active, event, eligible, needed=self.fibre.references())
            else:
                delayed.close(self.active, event, eligible)
            paid["pending"] = len(delayed.gaps)
        if self.version >= 6:
            from scripts.v22_visible_maps import visible_view
            area = len(frame)*len(frame[0])
            view = visible_view(profile, cmd, p["command"], area) if valid else None
            amounts = ([answers["aggregate", area, n] for n in range(1, profile["binding"][1]+1)]
                       if profile and ("aggregate", area, 1) in answers else None)
            paid["visible"] = self.maps.settle(plan["visible"], view, event, before, group, amounts, bool(valid))
            if self.version >= 7:
                paid["ordered"] = self.ordered.settle(plan, paid, ordered_before, self.active, self.maps,
                                                       self.library, bool(valid))
        self.previous = (dict(event=event, group=group, before=before, command=cmd, frame=frame, answers=answers,
                              earlier=p["command"] if valid else None, profile=profile) if eligible else None)
        return plan, paid

    def verify(self, sequence, before, event, group, cmd, frame, frames, continuous, plan, receipt, decision=None, check=None):
        self.evidence = None
        version = plan.get("version")
        if self.sequence < 0 and self.version != version:
            self.__init__(version)
        require(type(version) is int and self.version == version == receipt["version"], "changed method protocol")
        expected, paid = self.simulate(sequence, before, event, group, cmd, frame, frames, continuous, decision, check)
        require(digest(plan) == digest(expected), "wrong pre-action method invocation")
        require(digest(receipt) == digest(paid), "wrong method lineage, use, withdrawal or settlement")
        result = Counter(conflicts=len(paid["conflicts"]), repairs=len(paid["repairs"]),
                         withdrawn=sum(len(x["members"]) for x in paid["withdrawn"]),
                         unavailable=paid["unknown"], payments=1)
        if self.version == 8:
            for row in paid["fibre"]["uses"]:
                result["fibre_" + row["status"]] += 1
            result["fibre_revisions"] = len(paid["fibre"]["revisions"])
            result["fibre_probes"] = len(plan["fibre"]["probes"])
            result["fibre_publications"] = int(bool(paid["fibre"]["publication"]))
        if self.version >= 7:
            for k in ("requests", "derived", "authorized", "withdrawn"):
                result["ordered_" + k] = len(paid["ordered"][k])
            for v in paid["ordered"]["results"]:
                result["ordered_" + ("probe_" if v["probe"] else "") + v["status"]] += 1
        if self.version >= 6:
            for k in ("proposed", "published", "withdrawn"):
                result["visible_" + k] = len(paid["visible"][k])
            result["visible_probes"] = len(plan["visible"]["probes"])
            for v in paid["visible"]["results"]:
                result["visible_" + v["status"]] += 1
                if v["fresh"]:
                    result["visible_fresh_" + v["status"]] += 1
        if self.library.delayed:
            result["obstructions"] += len(paid["obstructions"])
            result["pending"] += paid["pending"]
            result["wakes"] += len(plan["wakes"])
            for item in paid["reopened"]:
                result["wake_" + item["status"]] += 1
            result["resumed_outputs"] = 0
            for u in paid["uses"]:
                if u["id"] in self.library.delayed.released:
                    size = len(u["members"])
                    result["resumed_" + u["status"]] += size
                    if u["status"] != "unknown":
                        result["resumed_outputs"] += size
                        result["resumed_generated" if u["method"] else "resumed_teacher"] += size
        for issued, recorded in zip(plan.get("challenges", ()), paid.get("challenges", ()), strict=True):
            result["withheld_"+issued["reason"]] += 1
            result["withheld_"+recorded["status"]] += 1
            result["substitution_"+issued["answer"]["kind"]+"_"+recorded["replacement"]] += 1
            result["substitution_probes"] += issued["answer"]["trials"]
        for item in paid["publications"]:
            result[item["status"]] += 1
            result["revised"] += int(item["generation"] > 1)
        for item in paid["repairs"]:
            result[item["origin"]] += 1
        for call in plan["calls"]:
            if call["method"]:
                result["proposed"] += len(call["members"])
        for item in paid["uses"]:
            size = len(item["members"])
            if not item["method"]:
                result["teacher_"+item["status"]] += size
                continue
            result[item["status"]] += size
            if item["status"] == "unknown":
                continue
            result["used"] += size
            result["unseen"] += size*item["unseen"]
            result["new_role"] += size*item["new_role"]
            result["successor"] += size*(item["generation"] > 1)
            result["cross_purpose"] += size*item.get("cross_purpose", False)
            result["role_"+item["purpose"]] += size
            if item["purpose"] == "terminal":
                for n in item["members"]:
                    frozen_correct = item["expected"] == item["actual"]
                    static_correct = ink(frame, n) == item["actual"]
                    key = {(True, True): "both_right", (False, True): "regressed",
                           (True, False): "improved", (False, False): "both_wrong"}
                    result[key[frozen_correct, static_correct]] += 1
        self.evidence = representatives(self.checked_readers, self.active, before, expected, paid)
        return checked_counts(result)


def checked_counts(items):
    keys = ("conflicts", "repairs", "published", "revised", "proposed", "used", "supported", "refuted",
            "withdrawn", "unknown", "new_role", "unseen", "successor", "improved", "regressed", "cross_purpose")
    items = {k: 0 for k in keys} | dict(items)
    require(all(type(v) is int and v >= 0 for v in items.values()) and
            items["used"] == items["supported"] + items["refuted"] and
            items["used"] + items["unknown"] == items["proposed"] and
            items["cross_purpose"] <= items["new_role"] and
            max(items["new_role"], items["unseen"], items["successor"]) <= items["used"],
            "unbalanced generated method outcomes")
    return items


def method_totals(games):
    require(bool(games), "empty revision population")
    rows = {g: checked_counts(sum(map(Counter, values), Counter())) for g, values in games.items()}
    largest = max(sorted(rows), key=lambda g: rows[g]["used"])
    main = max(sorted(rows), key=lambda g: rows[g]["improved"]-rows[g]["regressed"])
    all_rows = sum(map(Counter, rows.values()), Counter())
    remaining = all_rows.copy()
    remaining.subtract(rows[largest])
    reduced = all_rows.copy()
    reduced.subtract(rows[main])
    for item in rows.values():
        item["status"] = ("measured" if item["used"] else "unsettled" if item["proposed"] else
                          "no_use" if item["conflicts"] else "no_opportunity")
    return dict(games=rows, totals=checked_counts(all_rows), most_uses=largest, without_largest=checked_counts(remaining),
                largest_gain=main, without_largest_gain=checked_counts(reduced), baseline="same_precolour",
                unit="program_output_application", authorization="pure_calculation")


def review_method_payment(review, event, decision, check, prior, data, cmd, continuous):
    """Rebuild the independent origin, including controlled no-change actions."""
    from tests.bench.check_effect_confirmation import changed
    has = "generated_methods" in decision
    ticket = decision.get("adjacent_effect") or {}
    mandatory = ticket.get("version", 0) >= 57 and "isolated_probe" not in decision
    require((has or not mandatory) and has == ("generated_methods" in check),
            "missing or unsolicited revision payment")
    if not has:
        return None
    require("isolated_probe" not in decision, "isolated probe admitted revision evidence")
    repeat = decision.get("repeat_confirmation")
    controlled = (decision.get("effect_comparison") or {}).get("stage") == "one_condition"
    eligible = cmd[0] not in (0, 7) and (changed(prior, data) or data.get("full_reset") or controlled)
    event_id = event["event_id"]
    group = repeat["group"] if repeat else event_id if eligible else None
    for record, key in (("source_independence", "group"), ("coverage", "confirmation_group")):
        if record in check:
            require(check[record][key] == group, "altered method confirmation group")
    return review.verify(event["sequence"], event["before_ref"], event_id, group, list(cmd),
                         prior["frame"][-1], data["frame"], continuous,
                         decision["generated_methods"], check["generated_methods"], decision, check)
