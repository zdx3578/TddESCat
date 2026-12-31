"""Independently recover protocol 8 from historical inputs and the live work list."""
from collections import Counter, defaultdict
from hashlib import sha256

from scripts.v22_fibre_invention import facts, induce, interpret, invoke, lower, pattern, solve, target
from scripts.v22_generated_methods import client_row, ink, invocation, syntax, table, project
from scripts.v22_method_clients import compatible
from scripts.v22_operational import require
from tests.bench.v14_computation_process import digest


def flatten(image):
    return bytes(c for row in image for c in row)


def checksum(raw):
    return sha256(raw).hexdigest()


def normalized(t):
    count = len(t.get("sensors", ()))
    return dict(rows=[list(x[:len(x)-count]) for x in t["rows"]], labels=t["target"],
                events=t["events"], old=t["failure"]["ports"])


def candidate(t):
    f = t["failure"]
    if not f or len(f["ports"]) != 1 or len(t["rows"]) != 3 or len({r[0] for r in t["rows"]}) != 1:
        return False
    j, = f["ports"]
    if j <= 0 or j >= len(t["rows"][0]) or any(r[j] == -1 for r in t["rows"]) or t["rows"][0][j] == t["rows"][1][j]:
        return False
    previous = table(t["rows"][:2], t["target"][:2], [j])
    return (len(set(t["events"])) == len(set(t["groups"])) == 3 and f["event"] == t["events"][-1]
            and f["issued"] < f["settled"] <= t["at"] and f["program"] == syntax([j])
            and f["row"] == 3 and previous.get(project(t["rows"][2], [j])) == f["expected"] != t["target"][2])


def lesson(q):
    x, f = q["origins"], q["old"]
    require(f["issued"]+1 == f["settled"] <= q["created"] < 2*q["verified_at"] < 2*q["through"]
            and f["row"] == 3 and f["event"] == x["events"][-1] and f["ports"] == x["old"]
            and f["program"] == syntax(x["old"]) and q["role"] and len(set(q["roots"])) == len(q["roots"])
            and len(set([*x["events"],q["test"],q["verified"]])) == 5
            and set(q["roots"]) >= {*x["events"],q["test"],q["verified"]}
            and list(q["probe"]) not in x["rows"] and len(q["probe"]) == len(x["rows"][0])
            and q["probe"][0] == x["rows"][0][0], "unverified teaching input")
    raw = [bytes.fromhex(v) for v in q["raw"]]
    visible = bytes.fromhex(q["visible"])
    require(all(len(z) == 4096 for z in [*raw, visible]), "different raw size")
    problem = target(x,raw,visible)
    require(problem[0][1] == f["expected"] and q["actual"] in [v for g,v in problem],
            "unpaid or unknown teaching role")
    identity = dict(role=q["role"], roots=sorted(q["roots"]), events=x["events"], verified=q["verified"],
                    test=q["test"], verified_at=q["verified_at"], through=q["through"], created=q["created"],
                    issued=f["issued"], settled=f["settled"], old=f["expected"], ports=f["ports"],
                    rows=x["rows"], labels=x["labels"], probe=q["probe"], raw=[checksum(v) for v in raw],
                    visible=checksum(visible), actual=q["actual"])
    return dict(role=q["role"], roots=[*q["roots"],"fibre-example/"+digest(identity)],
                probe=problem, actual=q["actual"])


def clauses(node, path=""):
    if not isinstance(node, list):
        return []
    k, code, a, b = node
    return [dict(address=path, arity=k, code=code), *clauses(a,path+"0"), *clauses(b,path+"1")]


def publisher(program, roots, at, parent=None, scope=()):
    before = clauses(parent["term"]) if parent else []
    after = clauses(program)
    require(all(row in after for row in before), "missing persistent branch")
    changes = dict(kept=before, deleted=[], added=[row for row in after if row not in before])
    generation = 1 if parent is None else parent["generation"]+1
    body = dict(generation=generation, scope=scope, term=program, changes=changes)
    ancestors = [] if parent is None else [parent["id"]]
    token = digest(dict(roots=sorted(set(roots)), at=at, body=body, ancestors=ancestors))
    article = dict(kind="program",locator="fibre/"+token,version=generation,acquired=at,definition=digest(body),
                   purpose="computation",premises=["prior","own","valid"],inputs=["ordered_conflict","history"],
                   output="read_program",effect="pure",groups=[],distance=None,parents=ancestors)
    return dict(id="knowledge-source/"+digest(article), **body)


def tested(graph, checks):
    counts = Counter(pattern(v) for v in graph.words if len(set(v))>1)
    first = second = 0
    for arity,code,sites in checks:
        if arity == 1:
            first += len(graph.shapes(1))
        else:
            a,b = code[:4],pattern(code[4:])
            second += counts[a]*counts[b] if a != b else counts[a]*(counts[a]-1)//2
    return first, second


def read(task, source, problem, places, seq, before):
    history = [g.scope() for g,_ in problem]
    programs = [lower(source["term"],h) for h in history]
    reader = digest(dict(id=task["id"],needed=places,sequence=seq))
    question = dict(history=history,events=task["events"])
    grant = invocation(source["id"],source["generation"],2*seq,reader,(),0,
                       dict(programs=programs),[*task["events"],task["id"]],question=question)
    answer,_ = invoke(source["term"],problem)
    paths = [interpret(program,g) for program,(g,v) in zip(programs,problem,strict=True)]
    scores = [path[0] for path in paths]
    require(answer == (problem[0][1] if scores == [True,False] else
                       problem[1][1] if scores == [False,True] else None), "changed specialized reader")
    checks = [ps for _,ps in paths]
    work = [tested(g,v) for (g,_),v in zip(problem,checks,strict=True)]
    sig = digest([dict(frames=[checksum(f) for f in g.frames],value=y) for g,y in problem])
    for pos,n in enumerate(places):
        payload = dict(key=grant,before=before,at=2*seq,tag=str(n),digest=sig,checks=checks,answer=answer)
        yield dict(id=task["id"],purpose=task["purpose"],head=task["rows"][0][0],member=n,
                   scope=list(min(history)),source=source["id"],generation=source["generation"],
                   grant=grant,programs=programs,answer=answer,checks=checks,call="fibre-call/"+digest(payload),
                   tested=[0,0] if pos else list(map(sum,zip(*work))))


class FibreReview:
    def __init__(self):
        self.verified, self.pool = {}, []
        self.root = None
        self.models, self.samples = {}, {}
        self.support = defaultdict(set)
        self.grants = defaultdict(set)
        self.certificates = []
        self.terms = {}

    def references(self):
        """Keep slim gap ownership while a teaching proof can outlive its reader."""
        if self.root is not None:
            yield from self.dependencies
        for row in self.pool:
            yield from row["roots"]

    def withdraw(self, invalid):
        """Called only on the ablation copy. A new root must train from live proofs."""
        self.verified = {k: v for k, v in self.verified.items() if k[0] not in invalid}
        self.pool = [r for r in self.pool if invalid.isdisjoint(r["roots"])]
        if self.root is None or invalid.isdisjoint(self.dependencies):
            return None
        old = self.root["id"]
        self.root = None
        self.dependencies.clear()
        self.teachers.clear()
        self.seed.clear()
        self.models.clear()
        self.terms.clear()
        self.samples.clear()
        self.support.clear()
        self.grants.clear()
        self.certificates.clear()
        return old

    def install(self,rows,seq):
        require(not self.root and len(rows)==2 and all(r["through"] <= seq for r in rows),
                "premature or repeated instruction")
        teachers = [lesson(r) for r in rows]
        model = induce(teachers)
        self.dependencies = set(teachers[0]["roots"] + teachers[1]["roots"])
        self.teachers = list(rows)
        self.seed = [x for s in teachers for x in facts(s["probe"],s["actual"])]
        self.root = publisher(model,self.dependencies,2*seq+1)
        self.terms[self.root["id"]] = self.root
        return {k:self.root[k] for k in ("id","generation","term")}

    def note(self,t,member,event,before,sequence):
        if candidate(t):
            self.verified.setdefault((t["id"],member),(event,before,sequence))

    def problem(self,live,t,image):
        # The previous program may itself have used a delayed sensor.
        # Only a new teaching probe is projected to the base client width.
        b = dict(rows=t["rows"], labels=t["target"], events=t["events"], old=t["failure"]["ports"])
        raw = [live.library.delayed.history[e][1] for e in b["events"]]
        sites = t.get("sensors", ())
        if sites:
            require(len(sites) == len(set(sites)) and all(
                all(type(n) is int and 1 <= n <= len(frame) for n in sites) and
                list(row[-len(sites):]) == [frame[n-1] for n in sites]
                for row, frame in zip(b["rows"], raw, strict=True)), "detached historical sensor")
        return target(b,raw,image)

    def preview(self,live,plan,frame,req,profile,ready):
        covered = {(c["purpose"],c["inputs"][0],n) for c in [*plan["calls"],*plan["challenges"]]
                   if c["purpose"]!="terminal" for n in c["members"]}
        terminal = {n for c in plan["calls"] if c["purpose"]=="terminal" for n in c["members"]}
        seq = plan["sequence"]
        chosen,reads = set(),set()
        calls,probes = [],[]
        eligible = skipped = unserved = 0
        image = None
        for t in live.active.values() if ready else ():
            if not candidate(t) or not compatible(t,profile):
                continue
            role,head = t["purpose"],t["rows"][0][0]
            places = []
            for n in t["members"]:
                d = role,head,n
                if role=="terminal":
                    if n in terminal or ink(frame,n)!=head:
                        continue
                elif n not in req.get((role,head),()) or d in covered:
                    continue
                eligible += 1
                if d in chosen:
                    skipped += 1
                    continue
                if self.root is None:
                    paid = self.verified.get((t["id"],n))
                    if not paid or seq<=paid[2]:
                        unserved += 1
                        continue
                    probe = list(client_row(frame,n,plan["command"],live.previous["command"],role,head,profile))
                    b = normalized(t)
                    if probe in b["rows"] or b["old"][0]>=len(probe):
                        unserved += 1
                        continue
                    probes.append(dict(id=t["id"],purpose=role,member=n,probe=probe,rows=b["rows"],verified=paid[0]))
                    reads.update([*t["events"],paid[0]])
                elif role in ("reuse","protection"):
                    places.append(n)
                else:
                    unserved += 1
                    continue
                chosen.add(d)
            if not places:
                continue
            if self.dependencies.intersection(t["events"]):
                unserved += len(places)
                continue
            image = image or flatten(frame)
            problem = self.problem(live,t,image)
            scope = min(g.scope() for g,v in problem)
            source = self.models.get(scope,self.root)
            reads.update(t["events"])
            calls.extend(read(t,source,problem,places,seq,plan["before"]))
        return dict(source=self.root["id"] if self.root else None,eligible=eligible,skipped=skipped,
                    unserved=unserved,reads=sorted(reads),probes=probes,calls=calls)

    def teach(self,live,plan,frame,after,answers,event):
        for q in plan["fibre"]["probes"]:
            t = live.active[q["id"]]
            n = q["member"]
            role = q["purpose"]
            value = ink(after,n) if role=="terminal" else answers.get((role,q["rows"][0][0],n))
            old = t["failure"]
            if value not in (t["target"][-1],old["expected"]):
                continue
            first,before,at = self.verified[q["id"],n]
            if event in t["events"] or event==first:
                continue
            roots = sorted(set(t["events"]) | set(t["groups"]) | set(t["dependencies"]) | set(t["teaching"])
                           | {before,first,plan["before"],event})
            x = normalized(t)
            row = dict(role=role,roots=roots,origins=x,verified=first,test=event,verified_at=at,
                       through=plan["sequence"],created=t["at"],old=old,probe=q["probe"],actual=value,
                       raw=[live.library.delayed.history[e][1].hex() for e in t["events"]],visible=flatten(frame).hex())
            latest = lesson(row)
            for prior in self.pool:
                if prior["role"]==role or set(prior["roots"]).intersection(roots):
                    continue
                examples = [lesson(prior),latest]
                term = solve([x for s in examples for x in facts(s["probe"],s["actual"])])
                if all(invoke(term,s["probe"])[0]==s["actual"] for s in examples):
                    return self.install([prior,row],plan["sequence"])
            if not any(w["test"]==event and w["role"]==role for w in self.pool):
                self.pool.append(row)

    def settle(self,live,plan,frame,after,answers,event,group,valid):
        p = plan["fibre"]
        eligible = valid and event==group
        publication = self.teach(live,plan,frame,after,answers,event) if eligible and p["probes"] else None
        revisions,uses = [],[]
        changed = set()
        problems = {}
        for c in p["calls"]:
            t = live.active[c["id"]]
            key = c["purpose"],c["head"],c["member"]
            issued = c["answer"]
            valid = eligible and event not in t["events"] and group not in t["groups"]
            value = answers.get(key) if valid and issued is not None else None
            status = ("open" if issued is None else "unknown" if value is None
                      else "supported" if value==issued else "refuted")
            uses.append(dict(call=c["call"],source=c["source"],generation=c["generation"],member=c["member"],
                             answer=issued,actual=value,status=status))
            self.grants[tuple(c["scope"])].add(c["grant"])
            if value is None:
                continue
            scope = tuple(c["scope"])
            if t["id"] not in problems:
                problems[t["id"]] = self.problem(live,t,flatten(frame))
            self.samples.setdefault(scope,self.seed.copy()).extend(facts(problems[t["id"]],value))
            obs = "observed/"+digest(dict(call=c["call"],actual=value,event=event))
            self.support[scope].update([event,plan["before"],obs,*t["events"]])
            if value!=issued:
                changed.add(scope)
        for scope in sorted(changed):
            parent = self.models.get(scope,self.root)
            proofs = []
            new = solve(self.samples[scope],parent["term"],certificates=proofs)
            require(new!=parent["term"],"failed instruction repeated")
            child = publisher(new,self.support[scope],plan["sequence"]*2+1,parent,scope)
            self.terms[child["id"]] = self.models[scope] = child
            for proof in proofs:
                self.certificates.append(dict(proof,source=child["id"],event=event))
            revisions.append(dict(child,parent=parent["id"],scope=list(scope),retired=sorted(self.grants[scope])))
            self.grants[scope].clear()
        return dict(uses=uses,revisions=revisions,publication=publication)
