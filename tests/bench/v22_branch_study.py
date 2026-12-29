"""A method-only experiment. Keep the original caller, public commands and budgets identical."""
from collections import Counter, defaultdict

from scripts.v22_generated_methods import MethodReview, observed_row
from scripts.v22_method_clients import clients, measured
from scripts.v22_operational import digest, require
from tests.bench.v22_binding_controls import Unrestricted
from tests.bench.v22_branch_search import Work, evaluate, forecast, instantiate, recover, remaining
from tests.bench.v22_branch_transfer import normalized, prepare, proposal, visibility
from tests.bench.v22_cold_method import index
from tests.bench.v22_method_ancestry import demand
from tests.bench.v22_method_chains import Direct
from tests.bench.v22_ordered_panel import encode


def unseen_input(b,row,screen):
    """Include any selected screen column in the equality of the actual interface."""
    sensors = [-p-1 for p in b.fields if p<0]
    return not any(row==r and all(screen[j]==f[j] for j in sensors)
                   for r,f in zip(b.rows,b.raw,strict=True))


def select(rows):
    """Do not average different estimates for the same obligation."""
    candidates = [r for r in rows if r["answer"] is not None]
    if len({r["answer"] for r in candidates})>1:
        return None
    return next(iter(candidates), rows[0])


def account(counts, row, actual):
    name = "unknown" if actual is None else "supported" if actual==row["answer"] else "refuted"
    counts[name] += 1
    if actual is None:
        return name
    p = row["proof"]
    labels = dict(original=True,local_gap=not p["local"]["answers"],full_gap=not p["full"]["answers"],
                  anchored_gap=not p["anchored"]["answers"],full_ambiguous=len(p["full"]["answers"])>1,
                  beyond_controls=all(v is None for v in row["controls"].values()),
                  new_context=row["new_context"],confirmed=row["prior_paid"],
                  new_argument=row["new_argument"],first_reader=row["first_reader"],
                  corrected=row["generation"]>1,changed=row["answer"]!=p["new"])
    for label,keep in labels.items():
        if keep:
            counts[label+"_"+name] += 1
    alternatives = dict(joined=p["joined"],original_method=p["new"],old_first=p["old_first"],
                        conditional_direct=p["direct"],cached=1,constant_zero=0,
                        visible=int(row["row"][0]==row["row"][-1]),majority=row["majority"],
                        **row["controls"])
    for label in ("full","anchored","local"):
        answers = p[label]["answers"]
        alternatives[label+"_unique"] = answers[0] if len(answers)==1 else None
    for i,answer in enumerate(p["transports"],1):
        alternatives["transport_"+str(i)] = answer
        alternatives["transport_first_"+str(i)] = p["new"] if answer is None else answer
    for key,y in alternatives.items():
        if y is None:
            counts[key+"_missing_"+name] += 1
        elif y == row["answer"]:
            counts[key+"_ties"] += 1
        else:
            counts[key+("_gain" if actual==row["answer"] else "_loss")] += 1
    return name


class Study:
    def __init__(self, trial, submit, method):
        self.trial,self.submit = trial,submit
        self.method = method
        self.rule = method["body"]["rule"]
        self.counts = Counter()
        self.history = {}
        self.cases = {}
        self.readers = {}
        self.confirmed = set()
        self.paid = []
        self.unknown = []
        self.examples = []
        self.distinct = set()
        self.groups = set()
        self.current = None
        self.controls = dict(concrete=Unrestricted(7),delayed=MethodReview(7))
        self.controls["delayed"].library = Direct(7)
        self.first = {}
        self.repaired = {}

    def basis(self,t):
        if t["id"] not in self.cases:
            task = normalized(t)
            b = prepare(task,self.history)
            self.cases[t["id"]] = (task,b)
        return self.cases[t["id"]]

    def offer(self,cmd):
        require(self.current is None,"unpaid issue")
        m = self.trial
        live = m.state.live
        seq,before = m.sequence+1,m.previous
        issue = m.issue(seq,cmd)
        plan,ticket = issue["plan"],issue["ticket"]
        image = m.prior["frame"][-1]
        screen = visibility(image)
        req,profile = clients(ticket,before,cmd,image,bounded=True)
        args = seq,before,cmd,image,req,profile
        self.forecasts = {k:agent.forecast(*args) for k,agent in self.controls.items()}
        alternatives = {k:index(self.forecasts[k],a) for k,a in self.controls.items()}
        original = index(plan,live)
        c = self.counts
        c["commands"] += 1
        obligations = {(p,None,v,n) for (p,v),ns in req.items() if p=="reuse" for n in ns}
        c["obligations"] += len(obligations)
        c["occupied"] += len(obligations.intersection(original))
        c["baseline_missing"] += len(obligations.difference(original))
        if obligations:
            self.first.setdefault("obligation",seq)
        context = digest((image,cmd))
        fresh = context not in m.state.known and context not in self.distinct
        self.distinct.add(context)
        c["fresh_commands"] += int(fresh)
        bucket = defaultdict(list)
        rejected = Counter()
        for t in live.active.values():
            if t["purpose"]!="reuse" or not t["failure"]:
                continue
            self.first.setdefault("counterexample",t["failure"]["issued"]//2)
            for n in t["members"]:
                d = demand(t,n)
                if d not in obligations or d in original:
                    continue
                c["open_readers"] += 1
                if len(t["failure"]["ports"])!=1 or t["failure"]["ports"][0]>=8:
                    rejected["prior_width"] += 1
                    continue
                task,b = self.basis(t)
                if not b or any(not remaining(b,(p,)) for p in b.fields):
                    rejected["unbound_or_single_suffices"] += 1
                    continue
                x = observed_row(image,n,cmd,live.previous["command"],dict(t,sensors=()),profile)
                require(len(x)==len(b.rows[0])==8 and live.previous["event"]==before
                        and t["at"]<2*seq and all(m.state.events[e]<seq for e in t["events"]),
                        "posterior or malformed task")
                if evaluate(b,x,(-1,2),screen) is not None:
                    rejected["joined_suffices"] += 1
                    continue
                key = digest((t["id"],n))
                if key in self.readers and self.readers[key]["rule"] is None:
                    rejected["retired"] += 1
                    continue
                state = self.readers.get(key,dict(rule=self.rule,generation=1,observations=[],proofs=[],
                                                    source=self.method["id"]))
                refined = instantiate(b,state["rule"]["shape"])
                work = Work()
                y,path = forecast(refined,x,screen,state["rule"],meter=work)
                bucket[d].append(dict(t=t,n=n,task=task,b=b,instance=key,row=x,state=state,refined=refined,
                                      answer=y,path=path,work=vars(work)))
        calls,added,rows,discarded = [],{},[],[]
        for d,options in bucket.items():
            z = select(options)
            if z is None:
                rejected["disagree"] += len(options)
            else:
                rejected["same_question"] += len(options)-1
            for q in options:
                if q is not z:
                    discarded.append(dict(instance=q["instance"],row=q["row"],member=q["n"],answer=q["answer"]))
            if z is None:
                continue
            t,n,b,key,x,s = (z[k] for k in ("t","n","b","instance","row","state"))
            c["selected"] += 1
            if key not in self.readers:
                self.readers[key] = s
            if "sent" not in z["task"]:
                added[t["id"]] = dict(name=t["id"],basis=dict(z["task"]))
                z["task"]["sent"] = True
            call = dict(name=t["id"],instance=key,row=x,member=n)
            calls.append(call)
            proof = proposal(b,x,screen,self.rule["program"])
            require(proof["joined"] is None and unseen_input(b,x,screen), "unpaid role was already covered")
            if z["answer"] is not None:
                self.first.setdefault("prediction",seq)
                c["attempted"] += 1
            c["columns"] += z["work"]["reads"]
            rows.append(dict(call,answer=z["answer"],path=z["path"],work=z["work"],source=s["source"],generation=s["generation"],
                             proof=proof,first_reader=not s["proofs"],fields=z["refined"].fields,
                             controls={k:v.get(d) for k,v in alternatives.items()},rule=s["rule"],
                             new_context=fresh,prior_paid=(t["id"],n) in self.confirmed,
                             new_argument=not any(a==x for a,_,_ in s["observations"]),
                             majority=int(2*sum(b.labels)>=len(b.labels)),created=t["at"],failure=t["failure"],
                             predecessor=t["method"],events=t["events"],scope=t["scope"]))
        c.update(rejected)
        native = self.submit(dict(op="offer",before=before,sequence=seq,visible=screen.hex(),
                                  tasks=list(added.values()),calls=calls))
        require(len(native["answers"])==len(rows) and len(native["fresh"])==len(added),
                "unissued native call")
        for k,f in zip(added,native["fresh"],strict=True):
            require(f["name"]==k and tuple(f["fields"])==self.cases[k][1].fields,"different discovered field")
        for row,a in zip(rows,native["answers"],strict=True):
            require(a["key"]==row["instance"] and a["seq"]==seq and a["n"]==row["member"]
                    and tuple(a["x"])==row["row"] and a["value"]==row["answer"] and a["read"]==row["path"]
                    and a["source"]==row["source"] and a["generation"]==row["generation"],
                    "different native branch result or order")
            row.update(call_id=a["call"],grant=a["grant"])
        self.current = (args,issue,screen,rows)
        return dict(issue=issue,native=native,introduced=list(added.values()),rejected=rejected,discarded=discarded,
                    controls={k:p["seal"] for k,p in self.forecasts.items()},rows=rows)

    def pay(self,event,group,after):
        args,issue,screen,rows = self.current
        seq,before,cmd,image,req,profile = args
        closed = self.trial.pay(event,group,after)
        continuous = closed["boundary"]=="continuous"
        result = visibility(after["frame"][-1])
        observed = measured(req,after["frame"],event,cmd,closed["check"],profile) if continuous else {}
        answer = self.submit(dict(op="settle",sequence=seq,event=event,group=group,
                                  continuous=continuous,result=result.hex()))
        self.history[event] = screen
        for v in closed["paid"]["uses"]:
            if v["status"]=="supported":
                self.confirmed.update((v["id"],n) for n in v["members"])
        baseline = {}
        for k,agent in self.controls.items():
            forecast,settled = agent.simulate(seq,before,event,group,cmd,image,after["frame"],
                                              continuous,issue["ticket"],closed["check"])
            require(forecast==self.forecasts[k] and not agent.library.methods and not settled["publications"],
                    "altered direct comparison")
            baseline[k] = digest(settled)
        for row,item in zip(rows,answer["outcomes"],strict=True):
            key = row["instance"]
            s = self.readers[key]
            actual = None
            if row["answer"] is not None and continuous and group==event:
                actual = observed["reuse",row["row"][0],row["member"]]
                require(event not in row["events"] and event not in s["proofs"],"overlapping receipt")
            require(item["key"]==key and item["actual"]==actual, "substituted cache payment")
            if row["answer"] is None:
                self.counts["unreadable"] += 1
                require(item["amendment"] is None, "repaired an unissued obligation")
                continue
            status = account(self.counts,row,actual)
            audit = dict(sequence=seq,event=event,group=group,instance=key,reader=row["name"],
                         generation=row["generation"],member=row["member"],expected=row["answer"],
                         actual=actual,status=status,call=row["call_id"],amendment=item["amendment"])
            if actual is not None:
                self.paid.append(audit)
                self.groups.add(event)
                s["observations"].append((row["row"],screen,actual))
                s["proofs"].append(event)
                self.first.setdefault("paid",seq)
                if row["source"] in self.repaired:
                    self.repaired[row["source"]].setdefault("later",audit)
            else:
                self.unknown.append(audit)
            change = item["amendment"]
            if status!="refuted":
                require(change is None,"unjustified revision")
                continue
            rule = recover(self.cases[row["name"]][1],s["observations"],parent=self.rule["program"])
            require(change and change["closed"]==row["grant"] and encode(change["rule"])==encode(rule),
                    "inconsistent native correction")
            if rule:
                require(change["source"] and change["source"]!=s["source"] and encode(rule)!=encode(s["rule"]),
                        "unchanged or unauthorized child")
                self.counts["corrected_programs"] += 1
                self.counts["changed_arity"] += int(len(rule["program"])!=len(s["rule"]["program"]))
                self.counts["transport_rules"] += int("transport" in rule)
                self.repaired[change["source"]] = dict(prior=s["source"],initial=audit,
                                                       previous=s["rule"],rule=rule)
            else:
                self.counts["withdrawn"] += 1
            s.update(rule=rule,generation=s["generation"]+1,source=change["source"])
        self.current = None
        return dict(closed=closed,controls=baseline,calls=answer)

    def close(self,alternate):
        require(self.current is None, "outstanding obligations")
        stop = self.submit(dict(op="close",alternate=alternate))
        require(stop["retired"]==self.method["id"]!=stop["renewed"] and
                bool(stop["rebuilt"])==bool(self.counts["attempted"]), "incomplete restoration")
        c = self.counts
        c["independent"] = len(self.groups)
        c["instances"] = len(self.readers)
        c["tasks"] = sum("sent" in r for r,b in self.cases.values())
        c["returned"] = sum("later" in r for r in self.repaired.values())
        c["never_returned"] = len(self.repaired)-c["returned"]
        require(c["selected"]==c["attempted"]+c["unreadable"] and
                c["attempted"]==len(self.paid)+len(self.unknown) and
                c["supported"]+c["refuted"]==len(self.paid) and
                c["refuted"]==c["withdrawn"]+len(self.repaired), "payments do not balance")
        return dict(counts=c,first=self.first,teardown=stop,paid=self.paid,unknown=self.unknown,
                    revised=self.repaired,baseline=self.trial.close())
