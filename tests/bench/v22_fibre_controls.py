"""Prospective comparisons on every signed missing computation. No action policy."""
from collections import Counter,defaultdict

from scripts.v22_fibre_invention import invoke, facts, pattern, solve
from scripts.v22_fibre_runtime import checksum, clauses, flatten, normalized
from scripts.v22_generated_methods import observed_row
from scripts.v22_method_clients import clients
from scripts.v22_operational import require, digest
from tests.bench.v22_branch_cost import compiled,direct
from tests.bench.v22_branch_outcomes import outcome as compare
from tests.bench.v22_branch_search import Binding,attach,closure,Work


def changed(term,prior):
    return clauses(term)!=clauses(prior)


def obstruction(proof,examples):
    rows = list({(g.frames,s):(g,s) for g,s in examples}.values())
    a,yes = rows[proof["positive"]]
    b,no = rows[proof["negative"]]
    mark = proof["choice"]
    require(yes and not no and a.shapes(1)==b.shapes(1)==set(proof["fixed"]) and
            ((mark in a.shapes(2))!=(mark in b.shapes(2))),"not a necessary higher rank")
    def support(g):
        return dict(frames=list(map(checksum,g.frames)),hit=mark in g.shapes(2),sites=g.values[2].get(mark,[]))
    return dict(path=proof["path"],choice=mark,fixed=proof["fixed"],positive=support(a),negative=support(b))


def marginal_work(term,g):
    moving = Counter(pattern(u) for u in g.words if len(set(u))>1)
    n = moving.total()
    full = n*(n-1)//2
    used = 0
    for clause in clauses(term):
        if clause["arity"]!=2:
            continue
        code = clause["code"]
        a,b = code[:4],pattern(code[4:])
        used += moving[a]*moving[b] if a!=b else moving[a]*(moving[a]-1)//2
    return used,full


def baseline(t,raw,row,image):
    x = normalized(t)
    meter = Work()
    old = attach(x["rows"],x["labels"],x["old"],raw,meter=meter)
    early = None
    if old:
        early,_ = direct(compiled(old),row,image)
    b = old or Binding(tuple(map(tuple,x["rows"])),tuple(x["labels"]),tuple(raw),tuple(x["old"]))
    full = closure(b,row,image)
    local = closure(b,row)
    def single(proof):
        return proof["answers"][0] if len(proof["answers"])==1 else None
    return (dict(two=early,all_columns=single(full),local=single(local),
                 cached=1,latest=x["labels"][-1],mode=int(sum(x["labels"])>=2),
                 visible=int(row[0]==row[-1])),full,meter.tried)


def role_signature(problem):
    # Unordered palette-independent diagrams. A different pixel, event
    # identifier or colour name alone cannot manufacture a fresh request.
    return digest(sorted(tuple(sorted(g.shapes(1))) for g,_ in problem))


def evaluate(model,p):
    return invoke(model,p)[0]


class Controls:
    def __init__(self,known):
        self.known = set(known)
        self.history = set()
        self.diagrams = set()
        self.issue_count = 0
        self.counts = Counter()
        self.comparisons = defaultdict(Counter)
        self.parent = {}
        self.children = {}
        self.scopes = {}
        self.shallow = {}
        self.own = {}
        self.own_rows = {}
        self.uses = Counter()
        self.pending = None
        self.obstructions = []
        self.first = {}
        self.groups = set()
        self.delivered = set()
        self.samples = set()
        self.visited = set()

    def offer(self,machine,issue):
        require(self.pending is None,"unsettled comparison")
        m = machine.live
        learner = m.fibre
        plan = issue["plan"]
        p = plan["fibre"]
        cmd = plan["command"]
        frame = machine.prior["frame"][-1]
        image = flatten(frame)
        context = digest((frame,cmd))
        req,profile = clients(issue["ticket"],plan["before"],cmd,frame,bounded=True)
        obligations = sum(len(ns) for (purpose,v),ns in req.items() if purpose in ("reuse","protection"))
        seen = context in self.known or context in self.history
        rows = []
        frozen = {}
        cached = {}
        self.counts.update(commands=1,obligations=obligations,retained=len(p["calls"]),
                           eligible=p["eligible"],skipped=p["skipped"],unserved=p["unserved"],
                           probes=len(p["probes"]),unseen_inputs=int(not seen))
        diagram = set()
        for c in p["calls"]:
            t = m.active[c["id"]]
            source = c["source"]
            if t["id"] not in frozen:
                scope = tuple(c["scope"])
                current = learner.terms[source]
                prior = learner.terms[self.parent.get(source,source)]
                raw = [m.library.delayed.history[e][1] for e in t["events"]]
                problem = learner.problem(m,t,image)
                signature = role_signature(problem)
                same = self.shallow.get(scope,learner.root["term"])
                own = self.own.get(scope,learner.root["term"])
                unbound,visits = invoke(current["term"],problem)
                controls = dict(fixed=evaluate(learner.root["term"],problem),
                                parent=evaluate(prior["term"],problem),same_rows=evaluate(same,problem),
                                unary_own=evaluate(own,problem),unbound=unbound)
                marginal = sum(marginal_work(current["term"],g)[1] for g,_ in problem)
                required = sum(marginal_work(current["term"],g)[1] for (g,_),path in zip(problem,visits)
                               if any(s[0]==2 for s in path))
                self.counts.update(bindings=1,full_pairs=marginal,unbound_pairs=required,
                                   unbound_steps=sum(map(len,visits)),full_sites=len(image)*4)
                frozen[t["id"]] = (raw,problem,signature,controls)
            raw,problem,signature,controls = frozen[t["id"]]
            require(controls["unbound"]==c["answer"],"compiled and direct graphs diverge")
            row = observed_row(frame,c["member"],cmd,m.previous["command"],dict(t,sensors=()),profile)
            key = (t["id"],row)
            if key not in cached:
                cached[key] = baseline(t,raw,row,image)
            original,full,tried = cached[key]
            work = c["tested"]
            if t["id"] not in diagram:
                self.counts.update(compiled_steps=sum(map(len,c["checks"])),direct_columns=tried)
                diagram.add(t["id"])
            self.counts.update(unary_equalities=work[0],binary_equalities=work[1])
            pair = any(s[0]==2 for path in c["checks"] for s in path)
            rows.append(dict(call=c["call"],input=signature,novel_shape=signature not in self.diagrams,
                             original=original,compare=controls,full=full["answers"],row=row,
                             pair=pair,compiled=c["programs"]!=[learner.terms[source]["term"]]*2))
        self.pending = (plan,frozen,rows,context,seen)
        return dict(context=context,unseen=not seen,rows=rows)

    def settle(self,machine,closed):
        plan,frozen,rows,context,seen = self.pending
        self.pending = None
        result = closed["paid"]
        paid = result["fibre"]
        seq = plan["sequence"]
        event = result["event"]
        charge = closed["boundary"]=="continuous" and result["group"]==event
        target = flatten(machine.prior["frame"][-1])
        live = machine.live.fibre
        updates = set()
        votes = []
        for c,v,old in zip(plan["fibre"]["calls"],paid["uses"],rows,strict=True):
            require(c["call"]==v["call"]==old["call"] and c["purpose"]=="reuse","different comparator")
            scope = tuple(c["scope"])
            predicted = c["answer"]
            truth = int(target[c["member"]-1]==c["head"]) if charge else None
            require(v["actual"]==(truth if predicted is not None else None),"unissued result credited")
            if predicted is not None:
                self.uses[c["source"]] += 1
            name = v["status"]
            self.counts[name] += 1
            controls = old["original"]|old["compare"]
            for k,x in controls.items():
                self.comparisons[k][compare(x,predicted,truth)] += 1
            if truth is None:
                continue
            if controls["unary_own"] is not None:
                data = self.own_rows.setdefault(scope,live.seed.copy())
                data.extend(facts(frozen[c["id"]][1],truth))
                if controls["unary_own"]!=truth:
                    updates.add(scope)
            if predicted is None:
                continue
            self.groups.add(event)
            self.delivered.add(c["source"])
            previous = controls["parent"]
            difference = previous!=predicted and c["generation"]>1
            source = c["source"]
            categories = dict(pair=old["pair"],new_shape=old["novel_shape"],new_input=not seen,
                              new_request=(c["id"],c["member"]) not in self.visited,
                              changed=difference,beyond_unary=controls["same_rows"] is None,
                              compiled=old["compiled"],no_column=not old["full"],opposite=predicted==0,
                              post_failure=c["generation"]>1,
                              necessary=old["pair"] and controls["same_rows"] is None and difference)
            entry = dict(sequence=seq,event=event,source=source,call=c["call"],generation=c["generation"],
                         member=c["member"],expected=predicted,actual=truth,controls=controls,
                         head=c["head"],status=name,sites=c["checks"],id=c["id"],categories=categories)
            votes.append(entry)
            for k,h in categories.items():
                if h:
                    label = k+"_"+name
                    self.counts[label] += 1
                    self.first.setdefault(label,entry)
            if source in self.children:
                child = self.children[source]
                child["counts"][name]+=1
                child.setdefault("first",entry)
                if difference:
                    child.setdefault("difference",entry)
                if categories["necessary"]:
                    child.setdefault("needed",entry)
            self.visited.add((c["id"],c["member"]))
        for scope in updates:
            self.own[scope] = solve(self.own_rows[scope],self.own.get(scope,live.root["term"]),limit=1)
        self.history.add(context)
        self.diagrams.update(r["input"] for r in rows)
        for r in paid["revisions"]:
            scope = tuple(r["scope"])
            sid = r["id"]
            self.parent[sid] = r["parent"]
            parent = live.terms[r["parent"]]["term"]
            structural = changed(r["term"],parent)
            self.shallow[scope] = solve(live.samples[scope],self.shallow.get(scope,live.root["term"]),limit=1)
            examples = live.samples[scope]
            evidence = [obstruction(p,examples) for p in live.certificates if p["source"]==sid]
            self.counts.update(revisions=1,structural=int(structural),binary_revisions=bool(evidence),
                               necessary_clauses=len(evidence),retirements=len(r["retired"]))
            causes = [entry for entry in votes if entry["source"]==r["parent"] and entry["status"]=="refuted"
                      and any(c["call"]==entry["call"] and tuple(c["scope"])==scope for c in plan["fibre"]["calls"])]
            require(causes,"no paid cause")
            self.children[sid] = dict(sequence=seq,event=event,scope=scope,parent=r["parent"],generation=r["generation"],
                                      created=r["changes"]["added"],cause=causes[0],causes=len(causes),
                                      structural=structural,counts=Counter(),proofs=evidence)
        return votes

    def report(self):
        counts = self.counts
        counts.update(independent=len(self.groups),paid_sources=len(self.delivered),
                      silent=sum(k not in self.uses for k in self.children),
                      unrepaid=sum(k not in self.delivered for k in self.children))
        require(counts["retained"]==sum(counts[k] for k in ("supported","refuted","unknown","open"))
                and counts["eligible"]==sum(counts[k] for k in ("retained","skipped","unserved","probes"))
                and all(c.total()==counts["retained"] for c in self.comparisons.values()),"missing denominator")
        return dict(counts=counts,comparisons=self.comparisons,first=self.first,children=self.children)
