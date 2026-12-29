"""Reconstruct each conditional claim including rejected known-input ties.

This audit compares against an enlarged language on all screen inputs and
independently tests whether any apparent correction changed an actual answer.
It has no authority to access an environment, choose actions or issue grants.
"""
from collections import Counter, defaultdict
import gzip
from itertools import permutations
import json
from pathlib import Path

from scripts.v21_capture_identity import file_digest
from scripts.v22_operational import digest, require
from tests.bench.v22_branch_audit import (
    IDENTITY, RECORD, certificate, compare_witness, fingerprints, fixed_read, role_matrix, root_identity,
)
from tests.bench.v22_ordered_query import bind, origin


RECOVERY = "9dad9cee3605d46cdf47d75c0e4f27d15d1a6c101ff4f053b1fcf6281559fbd9"


def rolls(items):
    number = stamp = 0
    while True:
        offer = next(items,None)
        if offer is None:
            return
        raw,settled = next(items,None),next(items,None)
        for kind,entry in zip(("dispatch","receipt","settlement"),(offer,raw,settled)):
            require(entry and entry["kind"]==kind and entry["number"]==number and entry["time_ns"]>stamp,
                    "unmatched or late record")
            stamp = entry["time_ns"]
        yield number,offer["value"],raw["value"],settled["value"]
        number += 1


def classify(values):
    return values[0] if values and len(set(values))==1 else None


def partition(values):
    items = []
    for x in values:
        if x not in items:
            items.append(x)
    return [items.index(x) for x in values]


def check_transfer(matrix,y,axis):
    """Exhaust actual permutations of the observed two-colour truth alphabet."""
    require(axis in (1,2) and len(set(y))<=3, "outside registered finite alphabet")
    targets = sorted(set(y))
    xa,xb = matrix[-1][axis],matrix[-1][3-axis]
    seen = {(r[axis],r[3-axis]):label for r,label in zip(matrix[:-1],y,strict=True)}
    if (xa,xb) in seen or -1 in (xa,xb):
        return
    answers = []
    for (u,v),a in seen.items():
        if v!=xb:
            continue
        equalities = [(label,seen[xa,z]) for (x,z),label in seen.items() if x==u and (xa,z) in seen]
        if not equalities:
            continue
        for order in permutations(targets):
            mapping = dict(zip(targets,order))
            if all(mapping[t]==b for t,b in equalities):
                answers.append(mapping[a])
    return classify(answers)


def outcome(before,after,actual):
    if actual is None:
        return "unknown"
    if after is None:
        return "no_answer" if before is None else "dropped_correct" if before==actual else "dropped_wrong"
    if before is None:
        return "added_correct" if after==actual else "added_wrong"
    if before==after:
        return "same_correct" if actual==after else "same_wrong"
    return "gain" if actual==after else "loss"


def grid(frame):
    return bytes(c for line in frame[-1] for c in line)


def row_of(image,n,claim,cmd,prior):
    def token(c):
        return (c[0]*65+c[1]+1)*65+c[2]+1 if c else -1
    y,x = divmod(n-1,64)
    near = [image[64*j+i] if 0<=j<64 and 0<=i<64 else -1
            for j,i in ((y-1,x),(y,x-1),(y+1,x),(y,x+1))]
    return [claim,token(cmd),*near,token(prior),image[n-1]]


def expand(x,frames,q,screen):
    rows,y = x["rows"],x["labels"]
    p, = x["old"]
    # All licensed columns have to distinguish every violated pair in the retained fibre.
    pairs = [(i,j) for i,r in enumerate(rows) for j,s in enumerate(rows[:i]) if
             y[i]!=y[j] and (r[0],r[p])==(s[0],s[p])]
    require(pairs and all(i==len(rows)-1 for i,j in pairs),"unpaid or pre-existing key collision")
    fields = list(range(1,len(q)))+list(range(-1,-len(screen)-1,-1))
    for a in fields:
        v = [r[a] for r in rows] if a>0 else [f[-a-1] for f in frames]
        if -1 not in v and all(v[i]!=v[j] for i,j in pairs):
            return [p,a]
    raise ValueError("no independent repair")


def raw_uses(issue):
    return {(row["value"],n) for row in (issue["ticket"].get("generated_reads") or {}).get("rows",[])
            if row["status"]=="known" and row["causes"] for n in row["sites"]}


def check_task(t,history,member):
    y = t["labels"]
    rows = t["rows"]
    require(len(rows)==len(y)==len(t["events"]) and all(v in (0,1) for v in y),"unbound outcomes")
    claim = rows[0][0]
    for event,line,truth in zip(t["events"],rows,y,strict=True):
        s = history[event]
        require((claim,member) in s["reuse"] and s["group"] and
                row_of(s["screen"],member,claim,s["command"],s["previous"])==line and
                int(s["received"][member-1]==claim)==truth,"mismatched original row or observed value")
    require(len({history[e]["group"] for e in t["events"]})==len(y),"repeated source group")
    old = history[t["events"][-1]]
    require((claim,member) in old["disproved"],"not an actual failed caller")


def profiles(task,frames,q,screen,answer):
    rows,y = task["rows"],task["labels"]
    local = certificate(rows,y,[b""]*len(y),q,b"")
    full = certificate(rows,y,frames,q,screen)
    compare_witness(answer["local"],local)
    compare_witness(answer["full"],full)
    fields = expand(task,frames,q,screen)
    matrix = role_matrix(rows,frames,q,screen,fields)
    original = [fixed_read(matrix,y,p) for p in ((1,2),(2,1),(-1,2),(-2,1))]
    require(original[0]==answer["old_first"] and original[2]==original[3]==answer["joined"] is None and
            classify([v for v in original if v is not None])==answer["direct"] and
            set(v for v in original if v is not None)<=set(full["prefix_values"]),
            "different direct conditional answer")
    require([check_transfer(matrix,y,k) for k in (1,2)]==answer["transports"],
            "different finite permutation closure")
    mask = {i for i,r in enumerate(rows) if all(r[j]==q[j] for j in task["old"])}
    anchored = sorted({r["label"] for r in full["support"] if r["row"] in mask and r["matched"]})
    require(anchored==answer["anchored"]["answers"],"changed retained projection class")
    return fields,matrix,local,full


def summarize(groups):
    def aggregate(selected):
        counters = Counter()
        for k in selected:
            counters.update(groups[k]["counts"])
        return dict(games=list(selected),counts=counters)
    games = list(groups)
    first,*rest = games
    omit = max(sorted(games),key=lambda g: groups[g]["counts"]["supported"])
    return dict(total=aggregate(games),first=aggregate(games[:4]),preserved=aggregate([first]),
                resumed=aggregate(rest),late=aggregate(games[4:]),omitted=omit,
                other=aggregate([g for g in games if g!=omit]))


def check(game,path,spec,slot,*,events_out=None):
    traces,history,cases,child = {},{},{},{}
    payment = defaultdict(list)
    affected = defaultdict(list)
    counts = Counter()
    gaps = []
    changes = []
    first = {}
    distinct = set()
    groups = set()
    origin_tasks = set()
    known = {w["signature"] for w in root_identity()[:2]}
    cached = {}
    previous = prior = group = event = None
    seal = IDENTITY if slot==0 else RECOVERY
    wire = path/(game+".jsonl.gz")
    result = json.loads((path/(game+".json")).read_bytes())
    require(result["wire"]==file_digest(wire),"different physical capture")
    declarations = spec["method"]["body"]["rule"]["program"]
    with gzip.open(wire) as stream:
        for step,dispatch,response,paid in rolls(map(json.loads,stream)):
            cmd = dispatch["command"]
            packet = dispatch["packet"]
            if not step:
                require(packet==dict(seal=seal,slot=slot,method=spec["method"]["id"]) and
                        cmd==[0,-1,-1] and paid["rule"]["program"]==declarations and
                        paid["event"]=="opening/"+digest((packet,response)),"different enrollment")
                event = paid["event"]
                prior,previous = response,cmd
                continue
            counts["commands"] += 1
            seq = 64+step
            image = grid(prior["frame"])
            menu = sorted(set(prior["available_actions"]).intersection(range(1,6))-{previous[0]})
            require(cmd==min(([v,-1,-1] for v in menu),key=lambda x:digest([spec["method"]["id"],game,step,x])),
                    "not the fixed command")
            ticket = packet["issue"]["plan"]
            require(ticket["before"]==event and ticket["sequence"]==seq and ticket["command"]==cmd,
                    "crossed pre-action commitment")
            requests = raw_uses(packet["issue"])
            counts["obligations"] += len(requests)
            for r in packet["introduced"]:
                require(r["name"] not in cases and all(e in history for e in r["basis"]["events"]),
                        "task material includes an unobserved outcome")
                cases[r["name"]] = r["basis"]
            before = event
            event = "measurement/"+digest([event,step,digest(packet),response])
            group = origin(prior,response,cmd,previous,group,event)
            closed = paid["closed"]
            original = closed["paid"]
            require(original["event"]==event and original["group"]==group,"changed original confirmation group")
            received = grid(response["frame"])
            failed = {(c["expected"],n) for c in original["uses"] if c["purpose"]=="reuse" and
                      c["status"]=="refuted" for n in c["members"]}
            disproved = {(value,n) for value,n in requests
                         if (1-int(received[n-1]==value),n) in failed}
            p = set()
            for r,native,reply in zip(packet["rows"],packet["native"]["answers"],paid["calls"]["outcomes"],strict=True):
                key,n,q = r["instance"],r["member"],r["row"]
                d = (q[0],n)
                require(d not in p and d in requests and r["name"] in cases and
                        q==row_of(image,n,q[0],cmd,previous) and all(
                            n not in c["members"] or c["purpose"]!="reuse" or c["inputs"][0]!=q[0]
                            for c in ticket["calls"]),"overlapping or unrequested answer")
                p.add(d)
                t = cases[r["name"]]
                if key not in traces:
                    check_task(t,history,n)
                    traces[key] = (t,n)
                require(traces[key]==(t,n) and key==digest((r["name"],n)) and
                        r["events"]==t["events"] and r["created"]<2*seq,"future or aliased task")
                frames = [history[e]["screen"] for e in t["events"]]
                marker = r["name"],step,tuple(q)
                if marker not in cached:
                    cached[marker] = profiles(t,frames,q,image,r["proof"])
                fields,matrix,local,full = cached[marker]
                y = t["labels"]
                fixed = fixed_read(matrix,y,declarations)
                require(fixed==r["proof"]["new"] and list(r["fields"][:2])==fields,"different source application")
                g = r["generation"]
                rule = r["rule"]
                if g==1:
                    require(rule==spec["method"]["body"]["rule"] and key not in child,"unlicensed first generation")
                else:
                    old = child[key]
                    require(old and old["source"]==r["source"] and old["rule"]==rule and
                            old["when"]<step and old["next"]==g,"unissued or backdated recursive repair")
                if len(r["fields"])>2:
                    observed = role_matrix(t["rows"],frames,q,image,r["fields"])
                    require(partition([v[-1] for v in observed[:-1]])==
                            [i-1 for i in rule["shape"]],"failed to instantiate structural relation")
                else:
                    observed = matrix
                expected = fixed_read(observed,y,rule["program"])
                if "transport" in rule:
                    change = check_transfer(matrix,y,rule["transport"])
                    if change is not None:
                        expected = change
                require(expected==r["answer"]==native["value"] and native["key"]==key==reply["key"],
                        "wrong issued result")
                actual = None
                if expected is not None and closed["boundary"]=="continuous" and group==event:
                    actual = int(received[n-1]==q[0])
                require(reply["actual"]==actual,"altered independent payment")
                status = "unreadable" if expected is None else "unknown" if actual is None else (
                    "supported" if expected==actual else "refuted")
                counts[status] += 1
                counts["selected"] += 1
                signature = fingerprints(matrix[:-1],y,matrix[-1])
                feedback = reply["amendment"]
                if status=="refuted":
                    require(feedback and feedback["closed"]==r["grant"],"unretired counterexample")
                    child[key] = None
                    if feedback["rule"]:
                        require(feedback["rule"]!=rule and feedback["source"]!=r["source"],"unchanged repair")
                        child[key] = dict(when=step,next=g+1,**feedback)
                        counts["correction"] += 1
                        affected[feedback["source"]]
                else:
                    require(feedback is None,"unsourced corrective program")
                if events_out is not None:
                    events_out(dict(game=game,step=step,events=t["events"],y=y,old=t["old"],rows=t["rows"],
                                    frames=[f.hex() for f in frames],query=q,visible=image.hex(),rule=rule,
                                    fields=r["fields"],key=key,reader=r["name"],actual=actual,answer=expected,
                                    feedback=feedback,proof=r["proof"]))
                if actual is None:
                    continue
                groups.add(event)
                origin_tasks.add(r["name"])
                first.setdefault("paid",step)
                vote = outcome(fixed,expected,actual)
                controls = dict(declaration=fixed,baseline=1,immediate=r["controls"]["concrete"],
                                delayed=r["controls"]["delayed"],prior=r["proof"]["old_first"],
                                direct=r["proof"]["direct"],full=classify(full["global_values"]),
                                all_prefix=classify(full["prefix_values"]))
                for k,v in controls.items():
                    counts[k+"_"+outcome(v,expected,actual)] += 1
                previous_rows = payment[key]
                metrics = dict(local_gap=not local["global_values"],full_gap=not full["global_values"],
                               full_excludes=actual not in full["global_values"],
                               prefix_ambiguous=len(full["prefix_values"])>1,
                               fresh_structure=signature not in known,fresh_context=r["new_context"],
                               same_local=q in t["rows"],prior_paid=r["prior_paid"],corrected=g>1,
                               first_instance=not previous_rows,first_pattern=signature not in distinct,
                               same_observation=any(row["q"]==q for row in previous_rows),
                               beyond_both=r["controls"]["concrete"] is None and r["controls"]["delayed"] is None)
                for k,flag in metrics.items():
                    if flag:
                        counts[k+"_"+status] += 1
                fact = dict(step=step,event=event,reader=r["name"],key=key,source=r["source"],member=n,
                            generation=g,prior=fixed,predicted=expected,actual=actual,rule=rule,vote=vote,
                            signature=signature,status=status,**metrics)
                if metrics["full_gap"] or metrics["full_excludes"] and status=="supported":
                    gaps.append(dict(fact,rows=matrix[:-1],q=matrix[-1],labels=y,certificate=full))
                if g>1:
                    affected[r["source"]].append(fact)
                    changes.append(fact)
                    counts["revision_"+vote] += 1
                payment[key].append(dict(fact,q=q))
                distinct.add(signature)
            history[event] = dict(screen=image,previous=previous if step>1 else None,command=cmd,received=received,
                                  reuse=requests,group=group,disproved=disproved,before=before)
            prior,previous = response,cmd
    counts.update(dict(groups=len(groups),readers=len(origin_tasks),instances=len(payment),patterns=len(distinct)))
    for usages in affected.values():
        counts["later_"+(usages[0]["status"] if usages else "absent")] += 1
    for name in ("commands","selected","unknown","supported","refuted","unreadable","obligations"):
        require(counts[name]==result["counts"].get(name,0),"different independent denominator: "+name)
    require(counts["correction"]==len(affected)==len(result["revised"]) and
            len(groups)==result["counts"].get("independent",0),"missing corrected program or payment group")
    return dict(counts=counts,first=first,gaps=gaps,changes=changes)


def run(path,output):
    identity = json.loads(RECORD.read_bytes())
    report = json.loads((path/"report.json").read_bytes())
    require(report["identity"]==IDENTITY and file_digest(path/"continuation.json")==report["continuation"]==RECOVERY
            and set(report["games"])==set(identity["cohort"]) and not report["authority"],
            "wrong enrollment")
    groups = {}
    for slot,game in enumerate(identity["cohort"]):
        require(file_digest(path/(game+".json"))==report["games"][game],"wrong game report")
        groups[game] = check(game,path,identity,slot)
        print(game,groups[game]["counts"]["selected"],len(groups[game]["changes"]),flush=True)
    audit = dict(games=groups,report=file_digest(path/"report.json"),declarations=root_identity(),**summarize(groups))
    print("independent",bind(output,audit,not output.exists()))


if __name__=="__main__":
    import argparse
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("path",type=Path)
    p.add_argument("output",type=Path)
    run(**vars(p.parse_args()))
