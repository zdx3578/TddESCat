"""Fixed path language, induced tests on the actual use of equalities.

Isolated actor. The only inputs are endpoint images, a fully bound command,
the fact of continuity, and checks of finite tables. No scoring code.
"""
from collections import defaultdict
from hashlib import sha256
from itertools import combinations, product
import json
import sys


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def ident(x):
    return sha256(json.dumps(x, sort_keys=True, separators=(",",":")).encode()).hexdigest()


def supports(shape, data):
    h, w = shape
    check(len(data) == h*w and h*w > 0, "wrong endpoint size")
    result = defaultdict(list)
    for i, label in enumerate(data):
        check(type(label) is int and label >= 0, "invalid observation")
        result[label].append((i%w, i//w))
    return {label: (tuple((x-a, y-b) for x,y in points), (a,b))
            for label, points in result.items() for a,b in [points[0]]}


class Book:
    def __init__(self):
        self.examples = {}
        self.outside = None

    def add(self, src, dst, event):
        if dst is None:
            self.outside = event
        else:
            self.examples.setdefault((src,dst),event)

    def arrows(self):
        if not self.outside and len(self.examples) >= 2:
            table = dict(self.examples.keys())
            if len(table) == len(self.examples):
                return table
        return None


def words():
    rows = [w for n in range(3) for w in product(range(2),repeat=n)]
    for p,q in combinations(rows,2):
        if len(set(p+q)) == 2 and not (p and q and (p[0]==q[0] or p[-1]==q[-1])):
            yield p,q


def run(maps, word, start, side, tape=None):
    v = start
    for j, k in enumerate(word):
        dest = maps[k].get(v)
        if dest is None:
            return None
        if tape is not None:
            tape.append((start,side,j,k,v,dest))
        v = dest
    return v


def equations(f,g):
    maps = f,g
    starts = sorted(f.keys() | g.keys())
    for pair in words():
        records = []
        for origin in starts:
            tape = []
            a,b = (run(maps, w, origin, j, tape) for j,w in enumerate(pair))
            if a is not None and b is not None:
                if a != b:
                    break
                records.append((origin,tape))
        else:
            if len(records) >= 2:
                yield pair, records


# Only the new source can change a previously defined trajectory. Explore
# the inverse image of that source under the unmodified partial maps.
def allowed(f, g, origin, choices, pair):
    affected = {origin}
    for word in pair:
        if len(word)>1 and word[-1]==0:
            affected.update(x for x,y in (f,g)[word[0]].items() if y==origin)
    h = dict(f)
    maps = h,g
    admissible, first = [], {}
    for j,x in enumerate(choices):
        h[origin] = x
        for v in sorted(affected):
            a,b = (run(maps,w,v,i) for i,w in enumerate(pair))
            if a is not None and b is not None and a != b:
                first[j] = (v,a,b)
                break
        else:
            admissible.append(j)
    return tuple(admissible),first


def diagram(book, competitors, src):
    f = book.arrows()
    if not f or src in f:
        return None
    points = set(f)|set(f.values())|{src}
    peers, tasks = [], []
    for cmd, other in competitors:
        g = other.arrows()
        if not g:
            continue
        rules = list(equations(f,g))
        if not rules:
            continue
        points.update(g)
        points.update(g.values())
        peers.append(dict(command=cmd,edges=sorted(other.examples.items())))
        tasks.extend((len(peers)-1,g,pair,rows) for pair,rows in rules)
    # A single fresh symbol represents the entire unobserved complement.
    choices = (*sorted(points), "outside")
    tests = []
    for peer,g,pair,rows in tasks:
        feasible,first = allowed(f,g,src,choices,pair)
        tests.append(dict(peer=peer,paths=pair,runs=rows,feasible=feasible,rejected=first))
    return dict(source=src,edges=sorted(book.examples.items()),peers=peers,choices=choices,laws=tests)


def extend(plan, keep):
    indices = set(range(len(plan["choices"])))
    for i in keep:
        indices.intersection_update(plan["laws"][i]["feasible"])
    answer = plan["choices"][min(indices)] if len(indices) == 1 else None
    return dict(remaining=sorted(indices),answer=None if answer == "outside" else answer)


def diagnose(plan, actual):
    if actual is None:
        return dict(status="different_support")
    i = plan["choices"].index(actual) if actual in plan["choices"] else len(plan["choices"])-1
    # Necessity is local to the conjunction and this extension. Each blocker
    # alone rejects the observed answer. Removing all is uniquely minimal.
    bad = [k for k,q in enumerate(plan["laws"]) if i not in q["feasible"]]
    kept = [k for k in range(len(plan["laws"])) if k not in bad]
    restored = extend(plan,kept)
    check(i in restored["remaining"], "unsound removal")
    status = ("unrepresented" if i == len(plan["choices"])-1 else "eliminated" if bad else
              "ambiguous" if len(restored["remaining"])>1 else "determined")
    return dict(status=status,index=i,blockers=bad,first=bad[0] if bad else None,reopened=restored)


# Typed field comparisons and quantification over an arbitrary column.
# The vocabulary has no named predicate, target command, or designated
# field pair. All rows of every successful derivation are available.
TYPES = ("point","side","ordinal","symbol","point","point")


def predicates():
    for a,b in combinations(range(len(TYPES)),2):
        if TYPES[a] == TYPES[b]:
            for neg in (False,True):
                for inner in ("exists","forall"):
                    yield a,b,neg,inner,None,None
                    for index in range(len(TYPES)):
                        for outer in ("exists","forall"):
                            yield a,b,neg,inner,index,outer


def test(prog, law):
    a,b,neg,inner,index,outer = prog
    q = {"exists":any,"forall":all}
    table = defaultdict(list)
    for _,rows in law["runs"]:
        for row in rows:
            group = row[index] if index is not None else None
            table[group].append((row[a]==row[b]) != neg)
    check(table, "empty comparison")
    values = [q[inner](items) for items in table.values()]
    return values[0] if outer is None else q[outer](values)


def direction(condition, outcome, side):
    if outcome is None:
        return "unmeasured"
    trigger,result = (outcome,condition) if side=="necessary" else (condition,outcome)
    if not trigger:
        return "not_triggered"
    return "support" if result else "refuted"


def infer(rows, verify):
    # Wait for a real exclusion. Nothing in the actor supplies a truth
    # label other than whether the observed result survived this equation.
    if {y for _,y,_ in rows} != {False,True}:
        return {}
    rules = {}
    for prog in predicates():
        relation = {(test(prog,law),y) for law,y,_ in rows}
        if (True,True) not in relation:
            continue
        for side,bad in (("necessary",(False,True)),("sufficient",(True,False))):
            # Inclusion via factorization through the source truth. Project
            # only the antecedent subobject. It must be inhabited and all true.
            domain = sorted(pair for pair in relation if pair[side=="necessary"])
            image = tuple(1 if pair[side=="sufficient"] else 2 for pair in domain)
            factor = verify((1,)*len(image),image)
            check(image and 1 in image and (factor is None)==(bad in relation), "bad containment")
            if bad in relation:
                continue
            check(factor == image, "missing factor")
            rules[prog,side] = dict(relation=sorted(relation),rows=len(rows))
    return rules


def method(a,b):
    # Erase distinct local diagram identities and preserve the complete
    # typed test. Schemes disagreeing in their bodies remain competitors.
    check(a["site"] != b["site"] and a["program"] == b["program"] and a["side"] == b["side"] and
          set(a["groups"]).isdisjoint(b["groups"]), "non-independent witnesses")
    return dict(program=a["program"],side=a["side"],parents=sorted((a["id"],b["id"])),
                sources=sorted((a["site"],b["site"])),groups=sorted(set(a["groups"])|set(b["groups"])))


class Hypotheses:
    def __init__(self, verify, transfer):
        self.verify = verify
        self.transfer = transfer
        self.methods = {}
        self.demonstrations = defaultdict(dict)
        self.stopped = set()
        self.changed = []
        self.receipts = set()

    def site(self, k):
        self.origin = k
        self.samples = []
        self.rules = {}
        self.retired = set()
        self.confirmed = set()
        self.inputs = set()

    def options(self):
        routes = defaultdict(list)
        for prog,side in self.rules:
            routes[prog,side].append("local")
        for key,m in self.methods.items():
            pair = m["program"],m["side"]
            if self.origin not in m["sources"] and pair not in self.retired and key not in self.stopped:
                routes[pair].append(key)
        return dict(routes)

    def freeze(self, plan):
        routes = self.options()
        ballots,drop = [],[]
        for i,law in enumerate(plan["laws"]):
            votes = []
            for (prog,side),paths in sorted(routes.items(),key=lambda z:ident(z[0])):
                condition = test(prog,law)
                votes.append(dict(program=prog,side=side,paths=paths,condition=condition))
            yes = any(v["condition"] and v["side"]=="sufficient" for v in votes)
            no = any(not v["condition"] and v["side"]=="necessary" for v in votes)
            if no and not yes:
                drop.append(i)
            ballots.append(dict(index=i,votes=votes,disputed=no and yes))
        unchanged = extend(plan,range(len(plan["laws"])))
        result = extend(plan,[i for i in range(len(plan["laws"])) if i not in drop])
        return dict(unguarded=unchanged,guarded=result,dropped=drop,ballots=ballots)

    def revoke(self, prog, side, paths, event):
        self.retired.add((prog,side))
        self.confirmed.discard((prog,side))
        self.demonstrations[prog,side].pop(self.origin,None)
        self.rules.pop((prog,side),None)
        for mid,m in self.methods.items():
            if self.origin in m["sources"] and (m["program"],m["side"]) == (prog,side):
                self.stopped.add(mid)
        self.stopped.update(k for k in paths if k!="local")
        self.changed.append(dict(kind="deny",event=event,program=prog,side=side,paths=paths))

    def teach(self, prog, side, event):
        groups = sorted(self.inputs)
        proof = dict(site=self.origin,program=prog,side=side,event=event,groups=groups)
        proof["id"] = ident(proof)
        self.changed.append(dict(kind="confirmed",example=proof))
        self.confirmed.add((prog,side))
        if self.transfer:
            for other in self.demonstrations[prog,side].values():
                if set(other["groups"]).isdisjoint(groups):
                    m = method(proof,other)
                    mid = ident(m)
                    self.methods[mid] = m
                    self.changed.append(dict(kind="generated",event=event,id=mid,method=m))
            self.demonstrations[prog,side][self.origin] = proof


    def settle(self, event, group, work):
        observations, confirmations, judgments = [], set(), []
        self.changed = []
        fresh = group not in self.receipts
        self.receipts.add(group)
        for label,plan,decision,diagnosis in work:
            comparable = diagnosis["status"] not in ("unrepresented","different_support")
            for ballot in decision["ballots"]:
                i = ballot["index"]
                law = plan["laws"][i]
                outcome = (i not in diagnosis["blockers"]) if comparable else None
                if comparable and fresh:
                    observations.append((law,outcome,(event,label,i)))
                for vote in ballot["votes"]:
                    prog,side = vote["program"],vote["side"]
                    verdict = direction(vote["condition"],outcome,side)
                    judgments.append((label,i,prog,side,verdict))
                    if verdict == "refuted":
                        self.revoke(prog,side,vote["paths"],event)
                    elif (fresh and verdict=="support" and "local" in vote["paths"]
                          and len(law["feasible"]) < len(plan["choices"])):
                        confirmations.add((prog,side))
        if observations:
            self.inputs.add(group)
            self.samples.extend(observations)
            # Confirmation is directional. All denials from this occurrence
            # must have been applied before teaching a parent.
            for prog,side in sorted(confirmations-self.confirmed,key=ident):
                if (prog,side) in self.rules:
                    self.teach(prog,side,event)
            # A newly inhabited test may appear after the first failure.
            found = infer(self.samples, self.verify)
            available = {k:v for k,v in found.items() if k not in self.retired}
            added = [dict(program=p,side=s,**v) for (p,s),v in available.items() if (p,s) not in self.rules]
            self.rules = available
            if added:
                self.changed.append(dict(kind="inferred",event=event,
                    origins=[r[2] for r in self.samples],rules=added))
        return dict(fresh=fresh,judgments=judgments,changes=self.changed)


class Trial:
    def __init__(self, check_factor, transfer):
        self.certificates = {}
        def verify(xs,ys):
            key = xs,ys
            if key not in self.certificates:
                result = check_factor(xs,ys)
                self.certificates[key] = result
                self.new.append((xs,ys,result))
            return self.certificates[key]
        self.learner = Hypotheses(verify,transfer)
        self.active = self.pending = None
        self.event = self.origin = 0

    def start(self, shape, data, new):
        check(type(new) is bool and self.active is None and self.pending is None,"live start")
        if new:
            self.origin += 1
            self.learner.site(self.origin)
        check(self.origin,"no source")
        self.memory = {}
        self.shape = tuple(shape)
        self.active = supports(shape,data)
        self.seal = ident((shape,data))
        return dict(origin=self.origin)

    def issue(self, command):
        cmd = tuple(command)
        check(self.active is not None and self.pending is None and cmd and
              all(type(i) is int for i in cmd),"unexpected dispatch")
        plans = {}
        self.event += 1
        for k,(form,src) in self.active.items():
            table = self.memory.get((k,form),{})
            if cmd not in table:
                continue
            plan = diagram(table[cmd],((c,table[c]) for c in sorted(table) if c!=cmd),src)
            if plan:
                plan["form"] = ident(form)
                plans[k] = (plan,self.learner.freeze(plan))
        self.pending = cmd,plans
        return dict(event=self.event,cmd=cmd,before=self.seal,plans=plans)

    def pay(self, event, command, data, continuous):
        check(self.pending is not None and type(continuous) is bool and event==self.event and
              self.pending[0]==tuple(command),"unbound payment")
        cmd,plans = self.pending
        work = []
        results = {}
        self.new = []
        settled = None
        if continuous:
            following = supports(self.shape,data)
            for k,(form,src) in self.active.items():
                actual = following.get(k)
                dst = actual[1] if actual and actual[0]==form else None
                if k in plans:
                    plan,decision = plans[k]
                    diag = diagnose(plan,dst)
                    results[k] = dict(actual=dst,diagnosis=diag)
                    work.append((k,plan,decision,diag))
                table = self.memory.setdefault((k,form),{})
                table.setdefault(cmd,Book()).add(src,dst,event)
            group = ident((self.seal,cmd))
            settled = self.learner.settle(event,group,work)
            self.active = following
            self.seal = ident((self.shape,data))
        else:
            self.active = None
        self.pending = None
        return dict(event=self.event,measured=results,learning=settled,native=self.new)


def send(data):
    print(json.dumps(data,separators=(",",":"),allow_nan=False),flush=True)


def request(x,y):
    send(dict(factor=[x,y]))
    r = json.loads(sys.stdin.readline())
    check(set(r)=={"result"}, "non-native reply")
    return None if r["result"] is None else tuple(r["result"])


if __name__ == "__main__":
    check(sys.argv[1:] in (["learn"],["cut"]), "wrong group")
    actor = Trial(request,sys.argv[1]=="learn")
    send({"ready":True})
    for line in sys.stdin:
        row = json.loads(line)
        op = row.pop("op")
        if op == "finish":
            check(not row and actor.pending is None and actor.active is not None, "open or missing episode")
            actor.active = None
            send(dict(closed=actor.event))
            continue
        if op == "end":
            check(not row and actor.pending is None,"open issue")
            send(dict(closed=actor.event))
            break
        send({"start":actor.start,"issue":actor.issue,"pay":actor.pay}[op](**row))
    else:
        raise ValueError("missing close")
